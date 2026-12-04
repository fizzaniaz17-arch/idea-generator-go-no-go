import json
from pathlib import Path
from typing import TypedDict

from services.kb.src.main import CardRecord, load_cards, search

EVALUATION_DIR = Path(__file__).resolve().parent
CARDS_PATH = EVALUATION_DIR / "cards.json"
QUERIES_PATH = EVALUATION_DIR / "queries.jsonl"
DEFAULT_K = 5
MINIMUM_RECALL_AT_5 = 0.85


class RetrievalQuery(TypedDict):
    query: str
    relevant_card_ids: list[str]


def load_queries(path: str | Path = QUERIES_PATH) -> list[RetrievalQuery]:
    queries: list[RetrievalQuery] = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid retrieval query JSON on line {line_number}") from error
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("query"), str)
            or not isinstance(payload.get("relevant_card_ids"), list)
            or not payload["relevant_card_ids"]
            or not all(isinstance(card_id, str) for card_id in payload["relevant_card_ids"])
        ):
            raise ValueError(f"Invalid retrieval query schema on line {line_number}")
        queries.append(
            {
                "query": payload["query"],
                "relevant_card_ids": payload["relevant_card_ids"],
            }
        )
    return queries


def evaluate_retrieval(
    cards: list[CardRecord],
    queries: list[RetrievalQuery],
    *,
    k: int = DEFAULT_K,
) -> dict[str, float | int]:
    if k < 1:
        raise ValueError("k must be positive")
    if not queries:
        raise ValueError("at least one retrieval query is required")

    recall_total = 0.0
    reciprocal_rank_total = 0.0
    for case in queries:
        results = search(
            {"query": case["query"], "limit": k},
            cards=cards,
        )["items"]
        retrieved_ids = [item["card_id"] for item in results]
        relevant = set(case["relevant_card_ids"])
        recall_total += len(relevant.intersection(retrieved_ids)) / len(relevant)
        for rank, card_id in enumerate(retrieved_ids, 1):
            if card_id in relevant:
                reciprocal_rank_total += 1 / rank
                break

    return {
        "query_count": len(queries),
        "recall_at_5": round(recall_total / len(queries), 4),
        "mean_reciprocal_rank_at_5": round(reciprocal_rank_total / len(queries), 4),
    }


def run_evaluation() -> dict[str, float | int]:
    cards = load_cards(CARDS_PATH)
    queries = load_queries()
    return evaluate_retrieval(cards, queries)


if __name__ == "__main__":
    report = run_evaluation()
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["query_count"] < 20:
        raise SystemExit("Retrieval quality gate requires at least 20 queries")
    if report["recall_at_5"] < MINIMUM_RECALL_AT_5:
        raise SystemExit(
            f"Recall@5 {report['recall_at_5']:.4f} is below "
            f"the required {MINIMUM_RECALL_AT_5:.2f}"
        )
