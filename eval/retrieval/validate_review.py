import argparse
import csv
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from eval.retrieval.review_paths import resolve_review_input

REQUIRED_FIELDS = {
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
}
ALLOWED_LABELS = {"0", "1", "2"}


def load_review_rows(
    path: str | Path,
    *,
    repository_root: str | Path | None = None,
) -> list[dict[str, str]]:
    safe_path = resolve_review_input(path, repository_root=repository_root)
    with safe_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError("Review CSV is empty or has no header")
        missing_fields = REQUIRED_FIELDS - set(reader.fieldnames)
        if missing_fields:
            raise ValueError(
                "Review CSV is missing required columns: "
                + ", ".join(sorted(missing_fields))
            )
        return list(reader)


@dataclass
class _ValidationState:
    errors: list[str] = field(default_factory=list)
    query_texts: dict[str, str] = field(default_factory=dict)
    seen_sources: set[tuple[object, ...]] = field(default_factory=set)
    seen_cards: set[tuple[object, ...]] = field(default_factory=set)
    seen_ranks: set[tuple[object, ...]] = field(default_factory=set)


def _value(row: dict[str, str], field_name: str) -> str:
    return (row.get(field_name) or "").strip()


def _validate_required_fields(
    row: dict[str, str],
    row_number: int,
    state: _ValidationState,
) -> None:
    fields = (
        "query_id",
        "query_text",
        "card_id",
        "source_id",
        "source_name",
        "source_url",
        "retrieval_rank",
    )
    for field_name in fields:
        if not _value(row, field_name):
            state.errors.append(f"row {row_number}: {field_name} is required")


def _validate_query_consistency(
    query_id: str,
    query_text: str,
    row_number: int,
    state: _ValidationState,
) -> None:
    if not query_id or not query_text:
        return
    previous_text = state.query_texts.setdefault(query_id, query_text)
    if previous_text != query_text:
        state.errors.append(
            f"row {row_number}: query_id {query_id!r} has inconsistent text"
        )


def _validate_unique_key(
    values: tuple[object, ...] | None,
    seen: set[tuple[object, ...]],
    description: str,
    row_number: int,
    state: _ValidationState,
) -> None:
    if not values or not all(values):
        return
    if values in seen:
        state.errors.append(
            f"row {row_number}: duplicate {description} "
            + "/".join(repr(value) for value in values)
        )
    seen.add(values)


def _validate_rank(
    query_id: str,
    rank_text: str,
    row_number: int,
    state: _ValidationState,
) -> None:
    if not rank_text:
        return
    try:
        rank = int(rank_text)
    except ValueError:
        state.errors.append(f"row {row_number}: retrieval_rank must be an integer")
        return
    if rank < 1:
        state.errors.append(f"row {row_number}: retrieval_rank must be positive")
        return
    _validate_unique_key(
        (query_id, rank) if query_id else None,
        state.seen_ranks,
        f"rank {rank!r} for query",
        row_number,
        state,
    )


def _validate_source_url(
    source_url: str,
    row_number: int,
    state: _ValidationState,
) -> None:
    if not source_url:
        return
    try:
        parsed_url = urlsplit(source_url)
    except ValueError:
        state.errors.append(f"row {row_number}: source_url must be a public HTTP(S) URL")
        return
    if (
        parsed_url.scheme.lower() not in {"http", "https"}
        or not parsed_url.hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
    ):
        state.errors.append(f"row {row_number}: source_url must be a public HTTP(S) URL")


def _validate_review_metadata(
    row: dict[str, str],
    row_number: int,
    state: _ValidationState,
) -> tuple[int, int]:
    label = _value(row, "relevance_label")
    review_date = _value(row, "review_date")
    if review_date:
        try:
            parsed_date = date.fromisoformat(review_date)
        except ValueError:
            state.errors.append(f"row {row_number}: review_date must use YYYY-MM-DD")
        else:
            if parsed_date.isoformat() != review_date:
                state.errors.append(f"row {row_number}: review_date must use YYYY-MM-DD")
    if not label:
        return 0, 1
    if label not in ALLOWED_LABELS:
        state.errors.append(f"row {row_number}: relevance_label must be 0, 1, or 2")
        return 0, 0
    for field_name in ("reviewer", "review_date", "rationale"):
        if not _value(row, field_name):
            state.errors.append(
                f"row {row_number}: {field_name} is required for a label"
            )
    return 1, 0


def validate_review_rows(
    rows: list[dict[str, str]],
    *,
    allow_pending: bool = False,
) -> dict[str, int]:
    if not rows:
        raise ValueError("Review CSV must contain at least one candidate row")

    state = _ValidationState()
    pending_labels = 0
    completed_labels = 0

    for row_number, row in enumerate(rows, 2):
        query_id = _value(row, "query_id")
        query_text = _value(row, "query_text")
        source_id = _value(row, "source_id")
        card_id = _value(row, "card_id")
        _validate_required_fields(row, row_number, state)
        _validate_query_consistency(query_id, query_text, row_number, state)
        _validate_unique_key(
            (query_id, source_id) if query_id and source_id else None,
            state.seen_sources,
            "query/source record",
            row_number,
            state,
        )
        _validate_unique_key(
            (query_id, card_id) if query_id and card_id else None,
            state.seen_cards,
            "query/card record",
            row_number,
            state,
        )
        _validate_rank(
            query_id,
            _value(row, "retrieval_rank"),
            row_number,
            state,
        )
        _validate_source_url(_value(row, "source_url"), row_number, state)
        completed, pending = _validate_review_metadata(row, row_number, state)
        completed_labels += completed
        pending_labels += pending

    if pending_labels and not allow_pending:
        state.errors.append(f"{pending_labels} relevance label(s) are still missing")
    if state.errors:
        raise ValueError("; ".join(state.errors))
    return {
        "query_count": len(state.query_texts),
        "candidate_count": len(rows),
        "completed_labels": completed_labels,
        "pending_labels": pending_labels,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate retrieval review records and reviewer annotations."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path(__file__).resolve().parent / "real-corpus-review.csv",
    )
    parser.add_argument(
        "--allow-pending",
        action="store_true",
        help="allow blank relevance labels while preparing the review set",
    )
    arguments = parser.parse_args()
    try:
        rows = load_review_rows(arguments.csv)
        report = validate_review_rows(rows, allow_pending=arguments.allow_pending)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
