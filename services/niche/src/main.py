import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator

from services.kb.src.main import CardRecord, SearchError, load_cards

SUPPORTED_SOURCES = ("hackernews", "github", "reddit", "producthunt")
TOKEN_PATTERN = re.compile(r"[a-z0-9]+", re.IGNORECASE)
NGRAM_STOP_WORDS = {
    "about",
    "after",
    "also",
    "and",
    "are",
    "because",
    "been",
    "being",
    "between",
    "could",
    "from",
    "have",
    "into",
    "more",
    "most",
    "need",
    "needs",
    "not",
    "people",
    "should",
    "that",
    "their",
    "there",
    "these",
    "they",
    "this",
    "those",
    "through",
    "users",
    "using",
    "very",
    "want",
    "wants",
    "with",
    "would",
}
KEYWORD_NICHES: dict[str, tuple[str, ...]] = {
    "developer-tools": (
        "developer",
        "devtools",
        "software",
        "programming",
        "code",
        "repository",
        "api",
        "open source",
    ),
    "education": (
        "education",
        "student",
        "students",
        "school",
        "schools",
        "university",
        "universities",
        "course",
        "courses",
        "learning",
        "study",
        "studies",
        "classroom",
        "homework",
    ),
    "ecommerce": (
        "ecommerce",
        "e-commerce",
        "online store",
        "shopping",
        "marketplace",
        "retail",
        "seller",
    ),
    "finance": (
        "finance",
        "financial",
        "payment",
        "bank",
        "budget",
        "invoice",
        "accounting",
        "fintech",
    ),
    "healthcare": (
        "health",
        "medical",
        "clinic",
        "patient",
        "wellness",
        "mental health",
    ),
    "productivity": (
        "productivity",
        "task",
        "workflow",
        "calendar",
        "planning",
        "project management",
        "organize",
        "automation",
    ),
    "sustainability": (
        "sustainability",
        "climate",
        "carbon",
        "energy",
        "recycling",
        "food waste",
        "renewable",
    ),
}
NICHE_ALIASES = {
    "dev tools": "developer-tools",
    "devtools": "developer-tools",
    "developer tools": "developer-tools",
    "edu": "education",
    "e-commerce": "ecommerce",
    "health": "healthcare",
}


class AnalysisRequest(BaseModel):
    niches: list[str] = Field(default_factory=list, max_length=20)
    window_days: int = Field(default=30, ge=7, le=365)
    min_support: int = Field(default=2, ge=2, le=100)

    @model_validator(mode="after")
    def validate_niches(self) -> "AnalysisRequest":
        if any(not niche.strip() for niche in self.niches):
            raise ValueError("niche filters must not be blank")
        normalized = [_normalize_niche(niche) for niche in self.niches]
        if len(normalized) != len(set(normalized)):
            raise ValueError("niche filters must not contain duplicates")
        return self


class NicheAnalysisError(RuntimeError):
    pass


app = FastAPI(title="Niche and Trend Analysis")


def _normalize_niche(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    return NICHE_ALIASES.get(normalized, normalized.replace(" ", "-"))


def _infer_niches(card: CardRecord) -> list[str]:
    explicit = sorted({_normalize_niche(tag) for tag in card.niche_tags if tag.strip()})
    if explicit:
        return explicit

    content = f"{card.name} {card.summary} {card.problem} {card.customer} {card.text}".casefold()
    inferred: list[str] = []
    for niche, keywords in KEYWORD_NICHES.items():
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", content)
            for keyword in keywords
        ):
            inferred.append(niche)
    return inferred or ["unclassified"]


def _card_ngrams(card: CardRecord) -> set[str]:
    content = card.problem or card.summary or card.text
    tokens = [
        token.casefold()
        for token in TOKEN_PATTERN.findall(content)
        if len(token) > 2 and token.casefold() not in NGRAM_STOP_WORDS
    ]
    return {
        f"{left} {right}"
        for left, right in pairwise(tokens)
        if left != right
    }


TREND_LABEL_BASIS = (
    "Deterministic classification from UTC monthly_series: "
    "'insufficient_history' if fewer than 2 months or prior month count == 0; "
    "'saturated' if niche share >= 0.35, niche card_count >= 5, and latest-month growth <= 0.10; "
    "'rising' if latest-month growth > 0.20; otherwise 'flat'."
)


def _utc_month(timestamp: datetime) -> str:
    """Return the UTC YYYY-MM month key for a card timestamp."""
    utc_dt = (
        timestamp.astimezone(timezone.utc)
        if timestamp.tzinfo is not None
        else timestamp.replace(tzinfo=timezone.utc)
    )
    return utc_dt.strftime("%Y-%m")


def _monthly_series(niche_cards: Iterable[CardRecord]) -> list[dict[str, str | int]]:
    """Aggregate niche cards by UTC month sorted ascending."""
    counts = Counter(_utc_month(card.fetched_at) for card in niche_cards)
    return [
        {"month": month, "card_count": counts[month]}
        for month in sorted(counts)
    ]


def _classify_trend_label(
    monthly_series: list[dict[str, str | int]],
    niche_share: float,
    niche_card_count: int,
) -> str:
    """Classify a niche's monthly series into rising, flat, saturated, or insufficient_history."""
    if len(monthly_series) < 2:
        return "insufficient_history"
    previous_month_count = int(monthly_series[-2]["card_count"])
    latest_month_count = int(monthly_series[-1]["card_count"])
    if previous_month_count == 0:
        return "insufficient_history"
    latest_growth = (latest_month_count - previous_month_count) / previous_month_count
    if niche_share >= 0.35 and niche_card_count >= 5 and latest_growth <= 0.10:
        return "saturated"
    if latest_growth > 0.20:
        return "rising"
    return "flat"


def _trend_direction(current: int, previous: int) -> str:
    if not current or not previous:
        return "insufficient_history"
    change = (current - previous) / previous
    if change > 0.2:
        return "rising"
    if change < -0.2:
        return "falling"
    return "stable"


def analyze(
    payload: AnalysisRequest | dict[str, object] | None = None,
    *,
    cards: Iterable[CardRecord | dict[str, object]] | None = None,
    snapshot_path: str | Path | None = None,
) -> dict[str, object]:
    request = payload if isinstance(payload, AnalysisRequest) else AnalysisRequest.model_validate(payload or {})
    try:
        records = (
            [
                item if isinstance(item, CardRecord) else CardRecord.model_validate(item)
                for item in cards
            ]
            if cards is not None
            else load_cards(snapshot_path) if snapshot_path is not None else load_cards()
        )
    except (TypeError, ValidationError, SearchError) as error:
        raise NicheAnalysisError("Unable to load valid knowledge base cards") from error

    cards_by_niche: dict[str, list[CardRecord]] = defaultdict(list)
    card_niches: dict[str, list[str]] = {}
    for card in records:
        niches = _infer_niches(card)
        card_niches[card.id] = niches
        for niche in niches:
            cards_by_niche[niche].append(card)

    selected_niches = {
        _normalize_niche(niche)
        for niche in request.niches
    }
    if selected_niches:
        cards_by_niche = {
            niche: niche_cards
            for niche, niche_cards in cards_by_niche.items()
            if niche in selected_niches
        }

    anchor = max((card.fetched_at.date() for card in records), default=None)
    current_start = anchor - timedelta(days=request.window_days - 1) if anchor else None
    previous_end = current_start - timedelta(days=1) if current_start else None
    previous_start = (
        previous_end - timedelta(days=request.window_days - 1)
        if previous_end
        else None
    )

    niches_report = []
    trends_report = []
    gap_candidates = []
    for niche, niche_cards in sorted(
        cards_by_niche.items(),
        key=lambda item: (-len(item[1]), item[0]),
    ):
        source_counts = Counter(card.source for card in niche_cards)
        niche_share = len(niche_cards) / len(records) if records else 0.0
        niches_report.append(
            {
                "niche": niche,
                "card_count": len(niche_cards),
                "share": round(niche_share, 4),
                "source_counts": {
                    source: source_counts.get(source, 0)
                    for source in SUPPORTED_SOURCES
                },
                "sample_card_ids": sorted(card.id for card in niche_cards)[:5],
            }
        )

        current_count = sum(
            current_start <= card.fetched_at.date() <= anchor
            for card in niche_cards
        ) if anchor and current_start else 0
        previous_count = sum(
            previous_start <= card.fetched_at.date() <= previous_end
            for card in niche_cards
        ) if previous_start and previous_end else 0
        monthly_series = _monthly_series(niche_cards)
        trend_label = _classify_trend_label(
            monthly_series,
            niche_share,
            len(niche_cards),
        )
        trends_report.append(
            {
                "niche": niche,
                "current_count": current_count,
                "previous_count": previous_count,
                "direction": _trend_direction(current_count, previous_count),
                "change_ratio": (
                    round((current_count - previous_count) / previous_count, 4)
                    if current_count and previous_count
                    else None
                ),
                "current_window": {
                    "from": current_start.isoformat() if current_start else None,
                    "to": anchor.isoformat() if anchor else None,
                },
                "previous_window": {
                    "from": previous_start.isoformat() if previous_start else None,
                    "to": previous_end.isoformat() if previous_end else None,
                },
                "monthly_series": monthly_series,
                "trend_label": trend_label,
            }
        )

        phrase_cards: dict[str, list[CardRecord]] = defaultdict(list)
        for card in niche_cards:
            for phrase in _card_ngrams(card):
                phrase_cards[phrase].append(card)
        for phrase, supporting_cards in sorted(
            phrase_cards.items(),
            key=lambda item: (-len(item[1]), item[0]),
        ):
            if len(supporting_cards) < request.min_support:
                continue
            gap_candidates.append(
                {
                    "niche": niche,
                    "phrase": phrase,
                    "card_count": len(supporting_cards),
                    "evidence": [
                        {
                            "card_id": card.id,
                            "source": card.source,
                            "url": card.url,
                        }
                        for card in sorted(supporting_cards, key=lambda item: item.id)[:5]
                    ],
                    "basis": "recurring adjacent terms across distinct cards",
                }
            )

    source_counts = Counter(card.source for card in records)
    classified_count = sum(
        1 for niches in card_niches.values() if niches != ["unclassified"]
    )
    fetched_dates = [card.fetched_at.date() for card in records]
    coverage = {
        "total_cards": len(records),
        "classified_cards": classified_count,
        "unclassified_cards": len(records) - classified_count,
        "by_source": {
            source: source_counts.get(source, 0)
            for source in SUPPORTED_SOURCES
        },
        "missing_sources": [
            source for source in SUPPORTED_SOURCES if not source_counts.get(source)
        ],
        "oldest_fetched_at": min(fetched_dates).isoformat() if fetched_dates else None,
        "newest_fetched_at": max(fetched_dates).isoformat() if fetched_dates else None,
        "date_span_days": (
            (max(fetched_dates) - min(fetched_dates)).days + 1
            if fetched_dates
            else 0
        ),
    }
    return {
        "coverage": coverage,
        "niches": niches_report,
        "trends": trends_report,
        "gap_candidates": gap_candidates,
        "trend_basis": "fetched_at collection dates; this measures snapshot activity, not market demand",
        "trend_label_basis": TREND_LABEL_BASIS,
        "classification_basis": (
            "explicit niche tags when present; otherwise fixed keyword taxonomy"
        ),
        "gap_candidate_caveat": (
            "Repeated terms are evidence-linked candidates for review, not validated market gaps."
        ),
    }


@app.post("/analyze")
def analyze_endpoint(payload: AnalysisRequest) -> dict[str, object]:
    try:
        return analyze(payload)
    except NicheAnalysisError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    try:
        return {"status": "ready", "cards": len(load_cards())}
    except SearchError as error:
        raise HTTPException(status_code=503, detail="Unable to load knowledge base cards") from error
