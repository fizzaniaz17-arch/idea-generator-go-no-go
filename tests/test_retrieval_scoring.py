from eval.retrieval.score_review import score_review


def _row(query_id: str, rank: int, score: int, *, human: bool) -> dict[str, str]:
    return {
        "query_id": query_id,
        "query_text": f"query for {query_id}",
        "card_id": f"card-{query_id}-{rank}",
        "source_id": f"source-{query_id}-{rank}",
        "source_name": f"Candidate {query_id} {rank}",
        "source_summary": "Captured source summary.",
        "source_url": f"https://example.com/{query_id}/{rank}",
        "retrieval_rank": str(rank),
        "relevance_label": str(score),
        "reviewer": "Hamza Ahmad",
        "review_date": "2026-12-07",
        "rationale": (
            "Evidence supports this human-reviewed decision."
            if human
            else "AI-assisted from captured snapshot text: candidate is unrelated."
        ),
    }


def test_human_metrics_only_include_queries_with_every_top_k_decision():
    rows = [
        _row("complete", rank, score, human=True)
        for rank, score in enumerate((2, 1, 0, 0, 0), 1)
    ]
    rows.extend(
        _row("partial", rank, 1, human=rank < 5)
        for rank in range(1, 6)
    )

    report = score_review(rows, k=5)

    assert report["explicitly_reviewed_candidate_count"] == 9
    assert report["fully_human_reviewed_query_count"] == 1
    assert report["human_precision_at_k_macro"] == 0.4
    assert report["human_ndcg_at_k_macro"] is not None
