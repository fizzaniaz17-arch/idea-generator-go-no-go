from eval.retrieval.screen_review import build_screening_outputs


def _review_row(name: str, rationale: str) -> dict[str, str]:
    return {
        "query_id": "fixture-q001",
        "query_text": "async standup remote teams",
        "card_id": name,
        "source_id": name,
        "source_name": name,
        "source_summary": f"{name} summary",
        "source_url": f"https://example.com/{name}",
        "retrieval_rank": "1" if name == "manual" else "2",
        "relevance_label": "1",
        "reviewer": "Hamza Ahmad",
        "review_date": "2026-12-07",
        "rationale": rationale,
    }


def _assessment(rank: str) -> dict[str, object]:
    return {
        "query_id": "fixture-q001",
        "retrieval_rank": rank,
        "provisional_score": 1,
        "evidence_match": "Captured text describes a video recording tool.",
        "evidence_gaps": "Async stand-up collection is not established.",
        "rationale": "The captured use is adjacent, but misses the requested workflow.",
    }


def test_screening_excludes_human_decisions_and_ignores_stale_assessments():
    rows = [
        _review_row("manual", "Explicitly approved by the reviewer."),
        _review_row(
            "automated",
            "AI-assisted from captured snapshot text: adjacent result.",
        ),
    ]
    cards = [
        {
            "id": row["card_id"],
            "source_id": row["source_id"],
            "name": row["source_name"],
            "summary": row["source_summary"],
            "text": f"{row['source_name']} captured text",
        }
        for row in rows
    ]

    provisional, summary, shortlist = build_screening_outputs(
        rows,
        {"fixture-q001": "async standup remote teams"},
        cards,
        {
            ("fixture-q001", "1"): _assessment("1"),
            ("fixture-q001", "2"): _assessment("2"),
        },
    )

    assert [row["source_name"] for row in provisional] == ["automated"]
    assert summary[0]["candidate_count"] == "1"
    assert [row["product_name"] for row in shortlist] == ["automated"]
