import argparse
import csv
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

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


def load_review_rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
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


def validate_review_rows(
    rows: list[dict[str, str]],
    *,
    allow_pending: bool = False,
) -> dict[str, int]:
    if not rows:
        raise ValueError("Review CSV must contain at least one candidate row")

    errors: list[str] = []
    query_texts: dict[str, str] = {}
    seen_sources: set[tuple[str, str]] = set()
    seen_cards: set[tuple[str, str]] = set()
    seen_ranks: set[tuple[str, int]] = set()
    pending_labels = 0
    completed_labels = 0

    for row_number, row in enumerate(rows, 2):
        query_id = row.get("query_id", "").strip()
        query_text = row.get("query_text", "").strip()
        card_id = row.get("card_id", "").strip()
        source_id = row.get("source_id", "").strip()
        source_url = row.get("source_url", "").strip()
        rank_text = row.get("retrieval_rank", "").strip()
        label = row.get("relevance_label", "").strip()

        for field_name, value in (
            ("query_id", query_id),
            ("query_text", query_text),
            ("card_id", card_id),
            ("source_id", source_id),
            ("source_name", row.get("source_name", "").strip()),
            ("source_url", source_url),
            ("retrieval_rank", rank_text),
        ):
            if not value:
                errors.append(f"row {row_number}: {field_name} is required")

        if query_id and query_text:
            previous_text = query_texts.setdefault(query_id, query_text)
            if previous_text != query_text:
                errors.append(
                    f"row {row_number}: query_id {query_id!r} has inconsistent text"
                )

        if query_id and source_id:
            source_key = (query_id, source_id)
            if source_key in seen_sources:
                errors.append(
                    f"row {row_number}: duplicate query/source record "
                    f"{query_id!r}/{source_id!r}"
                )
            seen_sources.add(source_key)
        if query_id and card_id:
            card_key = (query_id, card_id)
            if card_key in seen_cards:
                errors.append(
                    f"row {row_number}: duplicate query/card record "
                    f"{query_id!r}/{card_id!r}"
                )
            seen_cards.add(card_key)

        if rank_text:
            try:
                rank = int(rank_text)
            except ValueError:
                errors.append(f"row {row_number}: retrieval_rank must be an integer")
            else:
                if rank < 1:
                    errors.append(f"row {row_number}: retrieval_rank must be positive")
                if query_id:
                    rank_key = (query_id, rank)
                    if rank_key in seen_ranks:
                        errors.append(
                            f"row {row_number}: duplicate rank {rank!r} "
                            f"for query {query_id!r}"
                        )
                    seen_ranks.add(rank_key)

        if source_url:
            parsed_url = urlsplit(source_url)
            if (
                parsed_url.scheme.lower() not in {"http", "https"}
                or not parsed_url.hostname
                or parsed_url.username is not None
                or parsed_url.password is not None
            ):
                errors.append(
                    f"row {row_number}: source_url must be a public HTTP(S) URL"
                )

        reviewer = row.get("reviewer", "").strip()
        review_date = row.get("review_date", "").strip()
        rationale = row.get("rationale", "").strip()
        if review_date:
            try:
                date.fromisoformat(review_date)
            except ValueError:
                errors.append(f"row {row_number}: review_date must use YYYY-MM-DD")

        if label:
            if label not in ALLOWED_LABELS:
                errors.append(
                    f"row {row_number}: relevance_label must be 0, 1, or 2"
                )
                continue
            completed_labels += 1
            if not reviewer:
                errors.append(f"row {row_number}: reviewer is required for a label")
            if not review_date:
                errors.append(f"row {row_number}: review_date is required for a label")
            if not rationale:
                errors.append(f"row {row_number}: rationale is required for a label")
        else:
            pending_labels += 1

    if pending_labels and not allow_pending:
        errors.append(f"{pending_labels} relevance label(s) are still missing")
    if errors:
        raise ValueError("; ".join(errors))
    return {
        "query_count": len(query_texts),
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
