import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import TypedDict

from eval.retrieval.review_paths import resolve_review_input, resolve_review_output
from services.kb.src.main import CardRecord, SearchError, load_cards, search

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CARDS_PATH = REPOSITORY_ROOT / "eval" / "cards.snapshot.json"
DEFAULT_QUERIES_PATH = Path(__file__).resolve().parent / "queries.jsonl"
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "real-corpus-review.csv"
REVIEW_FIELDS = (
    "query_id",
    "query_text",
    "card_id",
    "source_id",
    "source_name",
    "source_summary",
    "source_url",
    "retrieval_rank",
    "relevance_label",
    "reviewer",
    "review_date",
    "rationale",
)


class ReviewQuery(TypedDict):
    query_id: str
    query_text: str


def sha256_file(path: str | Path) -> str:
    safe_path = resolve_review_input(path)
    digest = hashlib.sha256()
    with safe_path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return str(path)


def _parse_query_line(line: str, line_number: int) -> ReviewQuery:
    try:
        payload = json.loads(line)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid query JSON on line {line_number}") from error
    if not isinstance(payload, dict):
        raise ValueError(f"Query on line {line_number} must be a JSON object")
    query_text = payload.get("query")
    if not isinstance(query_text, str) or not query_text.strip():
        raise ValueError(f"Query on line {line_number} must have nonblank text")
    query_id = payload.get("query_id") or f"fixture-q{line_number:03d}"
    if not isinstance(query_id, str) or not query_id.strip():
        raise ValueError(f"Query ID on line {line_number} must be nonblank")
    return {"query_id": query_id.strip(), "query_text": query_text.strip()}


def load_review_queries(
    path: str | Path,
    *,
    repository_root: str | Path | None = None,
) -> list[ReviewQuery]:
    safe_path = resolve_review_input(path, repository_root=repository_root)
    queries: list[ReviewQuery] = []
    query_ids: set[str] = set()
    for line_number, line in enumerate(
        safe_path.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        query = _parse_query_line(line, line_number)
        if query["query_id"] in query_ids:
            raise ValueError(f"Duplicate query ID {query['query_id']!r}")
        query_ids.add(query["query_id"])
        queries.append(query)
    if not queries:
        raise ValueError("At least one query is required")
    return queries


def build_review_rows(
    cards: list[CardRecord],
    queries: list[ReviewQuery],
    *,
    limit: int = 5,
) -> list[dict[str, str]]:
    if limit < 1:
        raise ValueError("retrieval limit must be positive")
    cards_by_id = {card.id: card for card in cards}
    if len(cards_by_id) != len(cards):
        raise ValueError("Corpus contains duplicate card IDs")

    rows: list[dict[str, str]] = []
    for query in queries:
        results = search(
            {"query": query["query_text"], "limit": limit},
            cards=cards,
        )["items"]
        for rank, result in enumerate(results, 1):
            card = cards_by_id.get(result["card_id"])
            if card is None:
                raise SearchError(
                    f"Retrieved card {result['card_id']!r} is absent from the corpus"
                )
            rows.append(
                {
                    "query_id": query["query_id"],
                    "query_text": query["query_text"],
                    "card_id": card.id,
                    "source_id": card.source_id,
                    "source_name": card.name,
                    "source_summary": card.summary,
                    "source_url": card.url,
                    "retrieval_rank": str(rank),
                    "relevance_label": "",
                    "reviewer": "",
                    "review_date": "",
                    "rationale": "",
                }
            )
    return rows


def build_manifest(
    *,
    cards_path: Path,
    queries_path: Path,
    cards: list[CardRecord],
    queries: list[ReviewQuery],
    rows: list[dict[str, str]],
    limit: int,
) -> dict[str, object]:
    cards_path = resolve_review_input(cards_path)
    queries_path = resolve_review_input(queries_path)
    candidate_sources = Counter(
        next(card.source for card in cards if card.id == row["card_id"])
        for row in rows
    )
    source_counts = Counter(card.source for card in cards)
    hits_by_query = Counter(row["query_id"] for row in rows)
    is_fixture_query_file = queries_path.resolve() == DEFAULT_QUERIES_PATH.resolve()
    return {
        "format_version": 1,
        "corpus_path": display_path(cards_path),
        "corpus_sha256": sha256_file(cards_path),
        "corpus_card_count": len(cards),
        "corpus_source_counts": dict(sorted(source_counts.items())),
        "query_path": display_path(queries_path),
        "query_sha256": sha256_file(queries_path),
        "query_count": len(queries),
        "query_provenance_note": (
            "Verbatim existing synthetic fixture queries; their relevant_card_ids "
            "were ignored. These are not source-derived or user-log queries."
            if is_fixture_query_file
            else "Query text was read from the supplied JSONL; verify its provenance."
        ),
        "retrieval_limit": limit,
        "candidate_count": len(rows),
        "candidate_source_counts": dict(sorted(candidate_sources.items())),
        "queries_without_results": [
            query["query_id"]
            for query in queries
            if hits_by_query[query["query_id"]] == 0
        ],
        "relevance_labels_assigned": 0,
    }


def write_review_files(
    *,
    output_path: Path,
    manifest_path: Path,
    rows: list[dict[str, str]],
    manifest: dict[str, object],
    force: bool = False,
    repository_root: str | Path | None = None,
) -> None:
    output_path = resolve_review_output(
        output_path,
        repository_root=repository_root,
    )
    manifest_path = resolve_review_output(
        manifest_path,
        repository_root=repository_root,
    )
    existing = [path for path in (output_path, manifest_path) if path.exists()]
    if existing and not force:
        paths = ", ".join(str(path) for path in existing)
        raise FileExistsError(
            f"Refusing to overwrite existing review file(s): {paths}; "
            "choose a new path or pass --force before any human review"
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare an unlabeled retrieval relevance review CSV."
    )
    parser.add_argument("--cards", type=Path, default=DEFAULT_CARDS_PATH)
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--force", action="store_true")
    arguments = parser.parse_args()
    try:
        cards_path = resolve_review_input(arguments.cards)
        queries_path = resolve_review_input(arguments.queries)
        output_path = resolve_review_output(arguments.output)
        manifest_path = resolve_review_output(
            output_path.with_suffix(".manifest.json")
        )
        cards = load_cards(cards_path)
        queries = load_review_queries(queries_path)
        rows = build_review_rows(cards, queries, limit=arguments.limit)
        manifest = build_manifest(
            cards_path=cards_path,
            queries_path=queries_path,
            cards=cards,
            queries=queries,
            rows=rows,
            limit=arguments.limit,
        )
        write_review_files(
            output_path=output_path,
            manifest_path=manifest_path,
            rows=rows,
            manifest=manifest,
            force=arguments.force,
            repository_root=REPOSITORY_ROOT,
        )
    except (OSError, SearchError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
