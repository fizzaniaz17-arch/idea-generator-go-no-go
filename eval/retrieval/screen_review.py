import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from eval.retrieval.review_paths import resolve_review_input, resolve_review_output
from eval.retrieval.review_status import is_human_reviewed

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
REVIEW_PATH = Path(__file__).resolve().parent / "real-corpus-review.csv"
QUERIES_PATH = Path(__file__).resolve().parent / "queries.jsonl"
CARDS_PATH = REPOSITORY_ROOT / "eval" / "cards.snapshot.json"
ASSESSMENTS_PATH = Path(__file__).resolve().parent / "batch-screening-assessments.jsonl"
CATEGORY_BY_SCORE = {
    0: "obvious_mismatch",
    1: "ambiguous",
    2: "promising_match",
}
ASSESSMENT_FIELDS = {
    "query_id",
    "retrieval_rank",
    "provisional_score",
    "evidence_match",
    "evidence_gaps",
    "rationale",
}
PROVISIONAL_FIELDS = (
    "query_id",
    "query_text",
    "card_id",
    "source_id",
    "source_name",
    "source_summary",
    "source_url",
    "retrieval_rank",
    "provisional_score",
    "category",
    "evidence_match",
    "evidence_gaps",
    "rationale",
    "captured_evidence",
)
SUMMARY_FIELDS = (
    "query_id",
    "query_text",
    "category",
    "provisional_score",
    "candidate_count",
)
SHORTLIST_FIELDS = (
    "priority_rank",
    "query_id",
    "query_text",
    "product_name",
    "retrieval_rank",
    "provisional_score",
    "category",
    "evidence",
    "gaps",
    "recommendation",
    "source_url",
)
DEFAULT_OUTPUTS = {
    "provisional": Path(__file__).resolve().parent / "batch-screening-provisional.csv",
    "summary": Path(__file__).resolve().parent / "batch-screening-summary.csv",
    "shortlist": Path(__file__).resolve().parent / "batch-screening-shortlist.csv",
}


def _read_queries(path: Path) -> dict[str, str]:
    queries: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        payload = json.loads(line)
        if not isinstance(payload, dict) or not isinstance(payload.get("query"), str):
            raise ValueError(f"Invalid query record on line {line_number}")
        query_id = payload.get("query_id") or f"fixture-q{line_number:03d}"
        if query_id in queries:
            raise ValueError(f"Duplicate query ID {query_id!r}")
        queries[query_id] = payload["query"].strip()
    return queries


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError(f"CSV has no header: {path}")
        return list(reader)


def _read_assessments(path: Path) -> dict[tuple[str, str], dict[str, object]]:
    assessments: dict[tuple[str, str], dict[str, object]] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        assessment = json.loads(line)
        if not isinstance(assessment, dict) or set(assessment) != ASSESSMENT_FIELDS:
            raise ValueError(
                f"Assessment line {line_number} must contain exactly "
                f"{', '.join(sorted(ASSESSMENT_FIELDS))}"
            )
        key = (str(assessment["query_id"]), str(assessment["retrieval_rank"]))
        if key in assessments:
            raise ValueError(f"Duplicate assessment for {key!r}")
        if assessment["provisional_score"] not in CATEGORY_BY_SCORE:
            raise ValueError(f"Invalid provisional score on line {line_number}")
        for field in ("evidence_match", "evidence_gaps", "rationale"):
            if not isinstance(assessment[field], str) or not assessment[field].strip():
                raise ValueError(f"{field} is required on assessment line {line_number}")
        assessments[key] = assessment
    return assessments


def build_screening_outputs(
    review_rows: list[dict[str, str]],
    queries: dict[str, str],
    cards: list[dict[str, object]],
    assessments: dict[tuple[str, str], dict[str, object]],
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    rows_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for row in review_rows:
        key = (row["query_id"].strip(), row["retrieval_rank"].strip())
        if key in rows_by_key:
            raise ValueError(f"Duplicate review candidate {key!r}")
        rows_by_key[key] = row

    manually_reviewed_keys = {
        key
        for key, row in rows_by_key.items()
        if is_human_reviewed(row)
    }

    card_index = {str(card["id"]): card for card in cards}
    if len(card_index) != len(cards):
        raise ValueError("Captured snapshot contains duplicate card IDs")
    expected_assessments = set(rows_by_key) - manually_reviewed_keys
    missing = sorted(expected_assessments - set(assessments))
    unknown = sorted(set(assessments) - set(rows_by_key))
    if missing or unknown:
        raise ValueError(
            f"Assessment coverage mismatch; missing={missing}, unknown={unknown}"
        )

    provisional_rows: list[dict[str, str]] = []
    for key in sorted(expected_assessments):
        row = rows_by_key[key]
        query_id = row["query_id"].strip()
        query_text = row["query_text"].strip()
        if queries.get(query_id) != query_text:
            raise ValueError(f"Query text does not match queries.jsonl for {query_id}")
        card = card_index.get(row["card_id"].strip())
        if card is None:
            raise ValueError(f"Captured evidence is missing for {row['card_id']!r}")
        for field, card_field in (
            ("source_id", "source_id"),
            ("source_name", "name"),
            ("source_summary", "summary"),
        ):
            if row[field].strip() != str(card.get(card_field, "")).strip():
                raise ValueError(f"{field} does not match snapshot for {row['card_id']!r}")
        assessment = assessments[key]
        score = int(assessment["provisional_score"])
        provisional_rows.append(
            {
                "query_id": query_id,
                "query_text": query_text,
                "card_id": row["card_id"],
                "source_id": row["source_id"],
                "source_name": row["source_name"],
                "source_summary": row["source_summary"],
                "source_url": row["source_url"],
                "retrieval_rank": row["retrieval_rank"],
                "provisional_score": str(score),
                "category": CATEGORY_BY_SCORE[score],
                "evidence_match": str(assessment["evidence_match"]).strip(),
                "evidence_gaps": str(assessment["evidence_gaps"]).strip(),
                "rationale": str(assessment["rationale"]).strip(),
                "captured_evidence": str(card.get("text") or "").strip(),
            }
        )

    counts = Counter(
        (row["query_id"], row["query_text"], row["category"], row["provisional_score"])
        for row in provisional_rows
    )
    summary_rows = [
        {
            "query_id": query_id,
            "query_text": query_text,
            "category": category,
            "provisional_score": score,
            "candidate_count": str(count),
        }
        for (query_id, query_text, category, score), count in sorted(counts.items())
    ]

    priority_order = {"promising_match": 0, "ambiguous": 1}
    shortlist_candidates = sorted(
        (
            row
            for row in provisional_rows
            if row["category"] in priority_order
        ),
        key=lambda row: (
            priority_order[row["category"]],
            row["query_id"],
            int(row["retrieval_rank"]),
        ),
    )
    shortlist_rows = [
        {
            "priority_rank": str(index),
            "query_id": row["query_id"],
            "query_text": row["query_text"],
            "product_name": row["source_name"],
            "retrieval_rank": row["retrieval_rank"],
            "provisional_score": row["provisional_score"],
            "category": row["category"],
            "evidence": row["captured_evidence"],
            "gaps": row["evidence_gaps"],
            "recommendation": row["rationale"],
            "source_url": row["source_url"],
        }
        for index, row in enumerate(shortlist_candidates, 1)
    ]
    return provisional_rows, summary_rows, shortlist_rows


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build provisional retrieval-screening outputs without changing human review data."
    )
    parser.add_argument("--provisional-output", type=Path, default=DEFAULT_OUTPUTS["provisional"])
    parser.add_argument("--summary-output", type=Path, default=DEFAULT_OUTPUTS["summary"])
    parser.add_argument("--shortlist-output", type=Path, default=DEFAULT_OUTPUTS["shortlist"])
    parser.add_argument("--force", action="store_true")
    arguments = parser.parse_args()
    try:
        input_paths = [
            resolve_review_input(REVIEW_PATH),
            resolve_review_input(QUERIES_PATH),
            resolve_review_input(CARDS_PATH),
            resolve_review_input(ASSESSMENTS_PATH),
        ]
        output_paths = [
            resolve_review_output(arguments.provisional_output),
            resolve_review_output(arguments.summary_output),
            resolve_review_output(arguments.shortlist_output),
        ]
        if len(set(output_paths)) != len(output_paths):
            raise ValueError("Output paths must be distinct")
        existing = [str(path) for path in output_paths if path.exists()]
        if existing and not arguments.force:
            raise FileExistsError(
                "Refusing to overwrite screening output(s): "
                + ", ".join(existing)
                + "; choose new paths or pass --force"
            )
        review_rows = _read_csv(input_paths[0])
        queries = _read_queries(input_paths[1])
        cards = json.loads(input_paths[2].read_text(encoding="utf-8"))
        assessments = _read_assessments(input_paths[3])
        if not isinstance(cards, list):
            raise ValueError("Captured card snapshot must be a JSON list")
        provisional, summary, shortlist = build_screening_outputs(
            review_rows,
            queries,
            cards,
            assessments,
        )
        for path, fields, rows in zip(
            output_paths,
            (PROVISIONAL_FIELDS, SUMMARY_FIELDS, SHORTLIST_FIELDS),
            (provisional, summary, shortlist),
        ):
            _write_csv(path, fields, rows)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    totals = Counter(row["category"] for row in provisional)
    print(
        json.dumps(
            {
                "screened_candidates": len(provisional),
                "categories": dict(sorted(totals.items())),
                "shortlist_candidates": len(shortlist),
                "outputs": {name: str(path) for name, path in zip(DEFAULT_OUTPUTS, output_paths)},
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
