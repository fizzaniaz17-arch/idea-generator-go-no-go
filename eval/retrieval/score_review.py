import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

from eval.retrieval.validate_review import load_review_rows, validate_review_rows
from eval.retrieval.review_status import is_human_reviewed


def _macro_retrieval_metrics(
    query_groups: dict[str, list[dict[str, str]]],
    *,
    k: int,
) -> tuple[float | None, float | None, int]:
    if not query_groups:
        return None, None, 0
    precision_scores: list[float] = []
    ndcg_scores: list[float] = []
    no_positive_queries = 0
    for query_rows in query_groups.values():
        ranked_rows = sorted(
            query_rows,
            key=lambda row: int(row["retrieval_rank"]),
        )[:k]
        grades = [int(row["relevance_label"]) for row in ranked_rows]
        precision_scores.append(sum(grade > 0 for grade in grades) / k)
        dcg = sum(
            (2**grade - 1) / math.log2(rank + 1)
            for rank, grade in enumerate(grades, 1)
        )
        ideal_grades = sorted(
            (int(row["relevance_label"]) for row in query_rows),
            reverse=True,
        )[:k]
        ideal_dcg = sum(
            (2**grade - 1) / math.log2(rank + 1)
            for rank, grade in enumerate(ideal_grades, 1)
        )
        if ideal_dcg == 0:
            no_positive_queries += 1
            ndcg_scores.append(0.0)
        else:
            ndcg_scores.append(dcg / ideal_dcg)
    return (
        round(sum(precision_scores) / len(precision_scores), 4),
        round(sum(ndcg_scores) / len(ndcg_scores), 4),
        no_positive_queries,
    )


def score_review(
    rows: list[dict[str, str]],
    *,
    k: int = 5,
) -> dict[str, float | int | None | str]:
    if k < 1:
        raise ValueError("k must be positive")
    validation = validate_review_rows(rows)
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["query_id"].strip()].append(row)

    precision_at_k, ndcg_at_k, no_positive_queries = _macro_retrieval_metrics(
        grouped,
        k=k,
    )
    human_grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if is_human_reviewed(row):
            human_grouped[row["query_id"].strip()].append(row)
    complete_human_groups = {
        query_id: query_rows
        for query_id, query_rows in human_grouped.items()
        if {
            int(row["retrieval_rank"])
            for row in query_rows
            if int(row["retrieval_rank"]) <= k
        } == set(range(1, k + 1))
    }
    human_precision_at_k, human_ndcg_at_k, human_no_positive_queries = (
        _macro_retrieval_metrics(complete_human_groups, k=k)
    )

    return {
        "query_count": validation["query_count"],
        "candidate_count": validation["candidate_count"],
        "k": k,
        "precision_at_k_macro": precision_at_k,
        "ndcg_at_k_macro": ndcg_at_k,
        "queries_without_relevant_retrieved_candidate": no_positive_queries,
        "explicitly_reviewed_candidate_count": sum(
            len(query_rows) for query_rows in human_grouped.values()
        ),
        "fully_human_reviewed_query_count": len(complete_human_groups),
        "human_precision_at_k_macro": human_precision_at_k,
        "human_ndcg_at_k_macro": human_ndcg_at_k,
        "human_queries_without_relevant_retrieved_candidate": (
            human_no_positive_queries if complete_human_groups else None
        ),
        "human_metrics_scope": (
            f"Only queries with explicit human decisions at every rank 1..{k}; "
            "not a representative retrieval benchmark."
        ),
        "recall_at_k": None,
        "recall_note": (
            "Not computed: the review set covers retrieved candidates only and "
            "does not establish exhaustive relevant-source ground truth."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Score fully reviewed retrieval candidates with Precision@K and nDCG@K."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path(__file__).resolve().parent / "real-corpus-review.csv",
    )
    parser.add_argument("--k", type=int, default=5)
    arguments = parser.parse_args()
    try:
        rows = load_review_rows(arguments.csv)
        report = score_review(rows, k=arguments.k)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
