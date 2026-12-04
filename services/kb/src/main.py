import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator

SNAPSHOT_PATH = Path(__file__).resolve().parents[3] / "eval" / "cards.snapshot.json"
TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9_+#.-]*", re.IGNORECASE)
EMBEDDING_DIMENSIONS = 256
CHUNK_WORDS = 120
CHUNK_OVERLAP = 20
MAX_SEARCH_LIMIT = 100


class CardRecord(BaseModel):
    id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    summary: str
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list)
    stage: str
    source: Literal["hackernews", "github", "reddit", "producthunt"]
    url: str
    text: str
    fetched_at: datetime
    metadata: dict[str, str | int | bool | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_public_url(self) -> "CardRecord":
        parsed = urlsplit(self.url)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("card URL must be a public HTTP(S) URL")
        return self


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    sources: list[Literal["hackernews", "github", "reddit", "producthunt"]] = Field(
        default_factory=list,
        max_length=4,
    )
    niches: list[str] = Field(default_factory=list, max_length=20)
    date_from: date | None = None
    date_to: date | None = None
    limit: int = Field(default=10, ge=1, le=MAX_SEARCH_LIMIT)

    @model_validator(mode="after")
    def validate_date_range(self) -> "SearchRequest":
        if not self.query.strip():
            raise ValueError("query must not be blank")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class SearchError(RuntimeError):
    pass


class CardChunk(BaseModel):
    evidence_id: str
    card_id: str
    chunk_index: int
    text: str
    source: str
    url: str
    fetched_at: datetime
    niche_tags: list[str]
    name: str


app = FastAPI(title="Knowledge Base")


def load_cards(snapshot_path: str | Path = SNAPSHOT_PATH) -> list[CardRecord]:
    path = Path(snapshot_path)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise SearchError(f"Unable to read valid card snapshot at {path}") from error
    if not isinstance(payload, list):
        raise SearchError(f"Card snapshot must contain a JSON array at {path}")

    cards: list[CardRecord] = []
    for index, item in enumerate(payload):
        try:
            cards.append(CardRecord.model_validate(item))
        except (ValidationError, TypeError) as error:
            raise SearchError(f"Invalid card at snapshot position {index}") from error
    return cards


def chunk_card(
    card: CardRecord,
    *,
    chunk_words: int = CHUNK_WORDS,
    overlap: int = CHUNK_OVERLAP,
) -> list[CardChunk]:
    if chunk_words <= 0 or overlap < 0 or overlap >= chunk_words:
        raise ValueError("chunk_words must be positive and overlap must be smaller")

    sections = [
        card.name,
        card.summary,
        card.problem,
        card.customer,
        " ".join(card.niche_tags),
        card.text,
    ]
    words = " ".join(section.strip() for section in sections if section.strip()).split()
    if not words:
        return []

    chunks: list[CardChunk] = []
    step = chunk_words - overlap
    for chunk_index, start in enumerate(range(0, len(words), step)):
        chunk_text = " ".join(words[start : start + chunk_words])
        if not chunk_text:
            continue
        chunks.append(
            CardChunk(
                evidence_id=f"{card.id}#c{chunk_index}",
                card_id=card.id,
                chunk_index=chunk_index,
                text=chunk_text,
                source=card.source,
                url=card.url,
                fetched_at=card.fetched_at,
                niche_tags=card.niche_tags,
                name=card.name,
            )
        )
        if start + chunk_words >= len(words):
            break
    return chunks


def _tokens(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_PATTERN.finditer(text)]


def _embedding(tokens: Iterable[str]) -> tuple[float, ...]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign
    magnitude = math.sqrt(sum(value * value for value in vector))
    if magnitude:
        return tuple(value / magnitude for value in vector)
    return tuple(vector)


def _cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    return max(0.0, sum(a * b for a, b in zip(left, right, strict=True)))


def _bm25(
    query_tokens: list[str],
    document_tokens: list[str],
    document_count: int,
    frequencies: Counter[str],
    average_document_length: float,
) -> float:
    if not query_tokens or not document_tokens:
        return 0.0
    counts = Counter(document_tokens)
    length = len(document_tokens)
    score = 0.0
    for token in set(query_tokens):
        term_frequency = counts[token]
        if not term_frequency:
            continue
        document_frequency = frequencies[token]
        inverse_frequency = math.log(
            1 + (document_count - document_frequency + 0.5) / (document_frequency + 0.5)
        )
        numerator = term_frequency * 2.2
        denominator = term_frequency + 1.2 * (
            0.25 + 0.75 * length / average_document_length
        )
        score += inverse_frequency * numerator / denominator
    return score


def _rerank_score(query_tokens: list[str], chunk: CardChunk) -> float:
    query_terms = set(query_tokens)
    if not query_terms:
        return 0.0
    content_terms = set(_tokens(chunk.text))
    title_terms = set(_tokens(chunk.name))
    coverage = len(query_terms & content_terms) / len(query_terms)
    title_coverage = len(query_terms & title_terms) / len(query_terms)
    phrase_bonus = 1.0 if " ".join(query_tokens) in chunk.text.lower() else 0.0
    return min(1.0, 0.65 * coverage + 0.25 * title_coverage + 0.10 * phrase_bonus)


def _matches_filters(chunk: CardChunk, request: SearchRequest) -> bool:
    if request.sources and chunk.source not in request.sources:
        return False
    if request.niches:
        card_niches = {tag.casefold() for tag in chunk.niche_tags}
        if not card_niches.intersection(tag.casefold() for tag in request.niches):
            return False
    chunk_date = chunk.fetched_at.date()
    return not (
        (request.date_from and chunk_date < request.date_from)
        or (request.date_to and chunk_date > request.date_to)
    )


def search(
    payload: SearchRequest | dict[str, object],
    *,
    cards: Iterable[CardRecord | dict[str, object]] | None = None,
    snapshot_path: str | Path = SNAPSHOT_PATH,
    retrieved_at: datetime | None = None,
) -> dict[str, object]:
    request = payload if isinstance(payload, SearchRequest) else SearchRequest.model_validate(payload)
    try:
        card_records = (
            [item if isinstance(item, CardRecord) else CardRecord.model_validate(item) for item in cards]
            if cards is not None
            else load_cards(snapshot_path)
        )
    except (ValidationError, SearchError) as error:
        raise SearchError("Unable to load knowledge base cards") from error

    chunks = [
        chunk
        for card in card_records
        for chunk in chunk_card(card)
        if _matches_filters(chunk, request)
    ]
    if not chunks:
        return {"items": [], "total": 0}

    query_tokens = _tokens(request.query)
    tokenized_documents = [_tokens(chunk.text) for chunk in chunks]
    document_frequencies: Counter[str] = Counter()
    for tokens in tokenized_documents:
        document_frequencies.update(set(tokens))
    average_document_length = max(
        1.0,
        sum(len(tokens) for tokens in tokenized_documents) / len(tokenized_documents),
    )

    query_embedding = _embedding(query_tokens)
    raw_keyword = [
        _bm25(
            query_tokens,
            tokens,
            len(chunks),
            document_frequencies,
            average_document_length,
        )
        for tokens in tokenized_documents
    ]
    max_keyword = max(raw_keyword, default=0.0)

    ranked: list[tuple[float, CardChunk, float, float, float]] = []
    for index, chunk in enumerate(chunks):
        keyword_score = raw_keyword[index] / max_keyword if max_keyword else 0.0
        vector_score = _cosine(query_embedding, _embedding(tokenized_documents[index]))
        rerank_score = _rerank_score(query_tokens, chunk)
        if keyword_score <= 0.0 and rerank_score <= 0.0:
            continue
        combined = 0.55 * keyword_score + 0.25 * vector_score + 0.20 * rerank_score
        ranked.append((combined, chunk, keyword_score, vector_score, rerank_score))

    ranked.sort(key=lambda result: (-result[0], result[1].card_id, result[1].chunk_index))
    best_chunk_per_card: dict[str, tuple[float, CardChunk, float, float, float]] = {}
    for result in ranked:
        card_id = result[1].card_id
        best_chunk_per_card.setdefault(card_id, result)
    ranked_cards = list(best_chunk_per_card.values())
    timestamp = retrieved_at or datetime.now(timezone.utc)
    items = [
        {
            "evidence_id": chunk.evidence_id,
            "card_id": chunk.card_id,
            "quote": chunk.text,
            "source": chunk.source,
            "url": chunk.url,
            "retrieved_at": timestamp.isoformat(),
            "score": round(score, 6),
            "keyword_score": round(keyword_score, 6),
            "embedding_score": round(embedding_score, 6),
            "rerank_score": round(rerank_score, 6),
            "niche_tags": chunk.niche_tags,
            "fetched_at": chunk.fetched_at.isoformat(),
        }
        for score, chunk, keyword_score, embedding_score, rerank_score
        in ranked_cards[: request.limit]
    ]
    return {"items": items, "total": len(ranked_cards)}


@app.post(
    "/search",
    responses={503: {"description": "Knowledge-base snapshot could not be loaded."}},
)
def search_endpoint(payload: SearchRequest) -> dict[str, object]:
    try:
        return search(payload)
    except SearchError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/ready",
    responses={503: {"description": "Knowledge-base snapshot could not be loaded."}},
)
def ready() -> dict[str, object]:
    try:
        count = len(load_cards())
    except SearchError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"status": "ready", "cards": count}
