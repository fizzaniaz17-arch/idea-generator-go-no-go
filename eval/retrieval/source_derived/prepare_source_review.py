import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from eval.retrieval.review_paths import resolve_review_input, resolve_review_output
from eval.retrieval.validate_review import validate_review_rows
from services.kb.src.main import (
    CHUNK_OVERLAP,
    CHUNK_WORDS,
    EMBEDDING_DIMENSIONS,
    CardRecord,
    SearchError,
    load_cards,
    search,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
EVALUATION_DIR = Path(__file__).resolve().parent
DEFAULT_CARDS_PATH = REPOSITORY_ROOT / "eval" / "cards.snapshot.json"
DEFAULT_QUERIES_PATH = EVALUATION_DIR / "source-queries.jsonl"
DEFAULT_DECISIONS_PATH = EVALUATION_DIR / "source-query-decisions.jsonl"
DEFAULT_OUTPUT_PATH = EVALUATION_DIR / "source-derived-review.csv"
QUERY_IDS = tuple(f"source-q{index:03d}" for index in range(1, 20))
EXPECTED_QUERY_COUNT = len(QUERY_IDS)
REVIEW_FIELDS = (
    "query_id",
    "query_text",
    "seed_card_id",
    "card_id",
    "source_id",
    "source_type",
    "source_name",
    "source_summary",
    "source_url",
    "retrieval_rank",
    "retrieval_score",
    "keyword_score",
    "embedding_score",
    "rerank_score",
    "retrieved_at",
    "fetched_at",
    "retrieval_evidence_id",
    "retrieval_quote",
    "evidence_quote",
    "relevance_label",
    "reviewer",
    "review_date",
    "rationale",
)


class SourceQuery(TypedDict):
    query_id: str
    query: str
    source_card_id: str


class SourceDecision(TypedDict):
    query_id: str
    status: str
    decision: str
    query: str
    source_card_id: str
    rationale: str


def _read_jsonl(path: Path, record_name: str) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Invalid {record_name} JSON on line {line_number}"
            ) from error
        if not isinstance(record, dict):
            raise ValueError(f"{record_name} on line {line_number} must be an object")
        records.append(record)
    return records


def load_source_queries(
    path: str | Path = DEFAULT_QUERIES_PATH,
    *,
    repository_root: str | Path | None = None,
) -> list[SourceQuery]:
    safe_path = resolve_review_input(path, repository_root=repository_root)
    records = _read_jsonl(safe_path, "query")
    queries: list[SourceQuery] = []
    seen_ids: set[str] = set()
    for line_number, record in enumerate(records, 1):
        query_id = record.get("query_id")
        query = record.get("query")
        seed_id = record.get("source_card_id")
        if not all(isinstance(value, str) and value.strip() for value in (query_id, query, seed_id)):
            raise ValueError(
                f"Query on line {line_number} must have nonblank query_id, query, "
                "and source_card_id"
            )
        if query_id in seen_ids:
            raise ValueError(f"Duplicate query ID {query_id!r}")
        seen_ids.add(query_id)
        queries.append(
            {
                "query_id": query_id,
                "query": query,
                "source_card_id": seed_id,
            }
        )

    if len(queries) != EXPECTED_QUERY_COUNT:
        raise ValueError(
            f"Expected exactly {EXPECTED_QUERY_COUNT} approved source queries; "
            f"found {len(queries)}"
        )
    if tuple(query["query_id"] for query in queries) != QUERY_IDS:
        raise ValueError("Approved source query IDs must be source-q001 through source-q019 in order")
    return queries


def load_source_decisions(
    path: str | Path = DEFAULT_DECISIONS_PATH,
    *,
    queries: list[SourceQuery],
    repository_root: str | Path | None = None,
) -> list[SourceDecision]:
    safe_path = resolve_review_input(path, repository_root=repository_root)
    records = _read_jsonl(safe_path, "decision")
    if len(records) != 20:
        raise ValueError(f"Expected 20 source query decisions; found {len(records)}")
    decisions: list[SourceDecision] = []
    seen_ids: set[str] = set()
    for line_number, record in enumerate(records, 1):
        fields = (
            record.get("query_id"),
            record.get("status"),
            record.get("decision"),
            record.get("query"),
            record.get("source_card_id"),
            record.get("rationale"),
        )
        if not all(isinstance(value, str) and value.strip() for value in fields):
            raise ValueError(
                f"Decision on line {line_number} must include nonblank "
                "query_id, status, decision, query, source_card_id, and rationale"
            )
        query_id, status, decision, query, seed_id, rationale = fields
        if query_id in seen_ids:
            raise ValueError(f"Duplicate decision ID {query_id!r}")
        seen_ids.add(query_id)
        if query_id != f"source-q{line_number:03d}":
            raise ValueError("Decision IDs must be source-q001 through source-q020 in order")
        if line_number == 20:
            if status != "rejected":
                raise ValueError("source-q020 must remain rejected")
        elif status != "approved":
            raise ValueError(f"{query_id} must be approved")
        decisions.append(
            {
                "query_id": query_id,
                "status": status,
                "decision": decision,
                "query": query,
                "source_card_id": seed_id,
                "rationale": rationale,
            }
        )

    for query, decision in zip(queries, decisions[:19], strict=True):
        if (
            query["query_id"] != decision["query_id"]
            or query["query"] != decision["query"]
            or query["source_card_id"] != decision["source_card_id"]
        ):
            raise ValueError(
                f"Approved query {query['query_id']} does not match its decision record"
            )
    return decisions


def verify_seed_cards(
    cards: list[CardRecord],
    queries: list[SourceQuery],
) -> list[str]:
    card_ids = {card.id for card in cards}
    missing = [
        f"{query['query_id']}={query['source_card_id']}"
        for query in queries
        if query["source_card_id"] not in card_ids
    ]
    if missing:
        raise ValueError("Missing query seed card(s): " + ", ".join(missing))
    return []


def _result_text(result: dict[str, object], key: str) -> str:
    value = result.get(key)
    if not isinstance(value, str):
        raise SearchError(f"KB search result is missing string field {key!r}")
    return value


def _result_score(result: dict[str, object], key: str) -> str:
    value = result.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SearchError(f"KB search result is missing numeric field {key!r}")
    if not math.isfinite(value):
        raise SearchError(f"KB search result field {key!r} must be finite")
    return str(value)


def build_review_rows(
    cards: list[CardRecord],
    queries: list[SourceQuery],
    *,
    limit: int = 5,
    retrieved_at: datetime | None = None,
) -> list[dict[str, str]]:
    if limit < 1:
        raise ValueError("retrieval limit must be positive")
    verify_seed_cards(cards, queries)
    cards_by_id = {card.id: card for card in cards}
    if len(cards_by_id) != len(cards):
        raise ValueError("Corpus contains duplicate card IDs")
    timestamp = retrieved_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("retrieved_at must include a timezone")

    rows: list[dict[str, str]] = []
    for query in queries:
        response = search(
            {"query": query["query"], "limit": limit},
            cards=cards,
            retrieved_at=timestamp,
        )
        results = response.get("items")
        if not isinstance(results, list):
            raise SearchError("KB search response items must be a list")
        for rank, item in enumerate(results, 1):
            if not isinstance(item, dict):
                raise SearchError("KB search response item must be an object")
            card_id = _result_text(item, "card_id")
            card = cards_by_id.get(card_id)
            if card is None:
                raise SearchError(
                    f"Retrieved card {card_id!r} is absent from the corpus"
                )
            rows.append(
                {
                    "query_id": query["query_id"],
                    "query_text": query["query"],
                    "seed_card_id": query["source_card_id"],
                    "card_id": card.id,
                    "source_id": card.source_id,
                    "source_type": card.source,
                    "source_name": card.name,
                    "source_summary": card.summary,
                    "source_url": card.url,
                    "retrieval_rank": str(rank),
                    "retrieval_score": _result_score(item, "score"),
                    "keyword_score": _result_score(item, "keyword_score"),
                    "embedding_score": _result_score(item, "embedding_score"),
                    "rerank_score": _result_score(item, "rerank_score"),
                    "retrieved_at": _result_text(item, "retrieved_at"),
                    "fetched_at": _result_text(item, "fetched_at"),
                    "retrieval_evidence_id": _result_text(item, "evidence_id"),
                    "retrieval_quote": _result_text(item, "quote"),
                    "evidence_quote": "",
                    "relevance_label": "",
                    "reviewer": "",
                    "review_date": "",
                    "rationale": "",
                }
            )
    return rows


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _display_path(path: Path, repository_root: Path) -> str:
    return path.resolve().relative_to(repository_root.resolve()).as_posix()


def build_manifest(
    *,
    cards_path: str | Path,
    queries_path: str | Path,
    decisions_path: str | Path,
    cards: list[CardRecord],
    queries: list[SourceQuery],
    decisions: list[SourceDecision],
    rows: list[dict[str, str]],
    limit: int,
    retrieved_at: datetime,
    repository_root: str | Path | None = None,
) -> dict[str, object]:
    root = Path(repository_root or REPOSITORY_ROOT).resolve()
    safe_cards = resolve_review_input(cards_path, repository_root=root)
    safe_queries = resolve_review_input(queries_path, repository_root=root)
    safe_decisions = resolve_review_input(decisions_path, repository_root=root)
    validation = validate_review_rows(rows, allow_pending=True)
    hits_by_query = Counter(row["query_id"] for row in rows)
    source_counts = Counter(row["source_type"] for row in rows)
    return {
        "format_version": 1,
        "corpus_path": _display_path(safe_cards, root),
        "corpus_sha256": _sha256_file(safe_cards),
        "corpus_card_count": len(cards),
        "query_path": _display_path(safe_queries, root),
        "query_sha256": _sha256_file(safe_queries),
        "query_count": len(queries),
        "query_set_status": "approved_and_frozen",
        "decision_log_path": _display_path(safe_decisions, root),
        "decision_log_sha256": _sha256_file(safe_decisions),
        "approved_query_count": sum(
            decision["status"] == "approved" for decision in decisions
        ),
        "rejected_query_count": sum(
            decision["status"] == "rejected" for decision in decisions
        ),
        "seed_count": len(queries),
        "verified_seed_count": len(queries),
        "missing_seed_ids": [],
        "retrieval_method": (
            "services.kb.src.main.search; hybrid BM25, hashed-token embedding "
            "cosine similarity, and reranking; one best chunk per card"
        ),
        "retrieval_settings": {
            "limit_per_query": limit,
            "sources": [],
            "niches": [],
            "date_from": None,
            "date_to": None,
            "embedding_dimensions": EMBEDDING_DIMENSIONS,
            "chunk_words": CHUNK_WORDS,
            "chunk_overlap": CHUNK_OVERLAP,
            "score_weights": {
                "keyword": 0.55,
                "embedding": 0.25,
                "rerank": 0.20,
            },
            "tie_break": ["score_desc", "card_id_asc", "chunk_index_asc"],
        },
        "retrieved_at": retrieved_at.isoformat(),
        "candidate_count": len(rows),
        "candidate_source_counts": dict(sorted(source_counts.items())),
        "preparation_status": "complete",
        "preparation_validation": {
            "status": "passed_allow_pending",
            "query_count": validation["query_count"],
            "candidate_count": validation["candidate_count"],
            "completed_labels": validation["completed_labels"],
            "pending_labels": validation["pending_labels"],
        },
        "human_review_status": "not_started",
        "human_annotation_count": 0,
        "strict_annotation_validation_status": "not_run",
        "final_evaluation_status": "not_run_pending_human_review",
        "metrics_status": "not_calculated",
        "metrics": {
            "precision_at_5": None,
            "ndcg_at_5": None,
        },
        "queries_without_results": [
            query["query_id"]
            for query in queries
            if hits_by_query[query["query_id"]] == 0
        ],
        "review_status": "pending_manual_annotation",
        "relevance_labels_assigned": validation["completed_labels"],
    }


def write_review_files(
    *,
    output_path: str | Path,
    manifest_path: str | Path,
    rows: list[dict[str, str]],
    manifest: dict[str, object],
    repository_root: str | Path | None = None,
) -> None:
    safe_output = resolve_review_output(
        output_path,
        repository_root=repository_root,
    )
    safe_manifest = resolve_review_output(
        manifest_path,
        repository_root=repository_root,
    )
    existing = [path for path in (safe_output, safe_manifest) if path.exists()]
    if existing:
        raise FileExistsError(
            "Refusing to overwrite existing source-derived review file(s): "
            + ", ".join(str(path) for path in existing)
        )
    safe_output.parent.mkdir(parents=True, exist_ok=True)
    with safe_output.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    try:
        with safe_manifest.open("x", encoding="utf-8") as file:
            file.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    except OSError:
        safe_output.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate an unlabeled review packet for approved source-derived queries."
    )
    parser.add_argument("--cards", type=Path, default=DEFAULT_CARDS_PATH)
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES_PATH)
    parser.add_argument("--decisions", type=Path, default=DEFAULT_DECISIONS_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--limit", type=int, default=5)
    arguments = parser.parse_args()
    try:
        cards_path = resolve_review_input(arguments.cards)
        queries_path = resolve_review_input(arguments.queries)
        decisions_path = resolve_review_input(arguments.decisions)
        output_path = resolve_review_output(arguments.output)
        manifest_path = resolve_review_output(
            output_path.with_suffix(".manifest.json")
        )
        cards = load_cards(cards_path)
        queries = load_source_queries(queries_path)
        decisions = load_source_decisions(decisions_path, queries=queries)
        verify_seed_cards(cards, queries)
        retrieved_at = datetime.now(timezone.utc)
        rows = build_review_rows(
            cards,
            queries,
            limit=arguments.limit,
            retrieved_at=retrieved_at,
        )
        manifest = build_manifest(
            cards_path=cards_path,
            queries_path=queries_path,
            decisions_path=decisions_path,
            cards=cards,
            queries=queries,
            decisions=decisions,
            rows=rows,
            limit=arguments.limit,
            retrieved_at=retrieved_at,
        )
        write_review_files(
            output_path=output_path,
            manifest_path=manifest_path,
            rows=rows,
            manifest=manifest,
        )
    except (OSError, SearchError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
