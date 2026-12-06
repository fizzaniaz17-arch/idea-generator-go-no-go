from datetime import datetime, timezone

import pytest

from eval.retrieval.prepare_review import (
    build_review_rows,
    load_review_queries,
)
from eval.retrieval.score_review import score_review
from eval.retrieval.validate_review import validate_review_rows
from services.kb.src.main import CardRecord


def _card() -> CardRecord:
    return CardRecord(
        id="card_alpha",
        source_id="alpha",
        name="Volunteer shift matcher",
        summary="Matches volunteer availability to open shifts.",
        problem="Coordinators need help scheduling volunteers.",
        customer="Small nonprofits",
        stage="prototype",
        source="github",
        url="https://example.test/alpha",
        text="Volunteer availability and shift scheduling.",
        fetched_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


def _row(**overrides: str) -> dict[str, str]:
    row = {
        "query_id": "q1",
        "query_text": "volunteer shift matching",
        "card_id": "card_alpha",
        "source_id": "alpha",
        "source_name": "Volunteer shift matcher",
        "source_summary": "Matches volunteer availability to open shifts.",
        "source_url": "https://example.test/alpha",
        "retrieval_rank": "1",
        "relevance_label": "",
        "reviewer": "",
        "review_date": "",
        "rationale": "",
    }
    row.update(overrides)
    return row


def test_query_loader_ignores_fixture_relevance_labels(tmp_path):
    path = tmp_path / "queries.jsonl"
    path.write_text(
        '{"query":"existing query","relevant_card_ids":["synthetic-id"]}\n',
        encoding="utf-8",
    )

    assert load_review_queries(path) == [
        {"query_id": "fixture-q001", "query_text": "existing query"}
    ]


def test_candidate_builder_preserves_actual_source_fields_and_leaves_reviews_blank():
    rows = build_review_rows(
        [_card()],
        [{"query_id": "q1", "query_text": "volunteer shift scheduling"}],
        limit=5,
    )

    assert len(rows) == 1
    assert rows[0]["card_id"] == "card_alpha"
    assert rows[0]["source_id"] == "alpha"
    assert rows[0]["source_url"] == "https://example.test/alpha"
    assert rows[0]["retrieval_rank"] == "1"
    assert rows[0]["relevance_label"] == ""
    assert rows[0]["reviewer"] == ""
    assert rows[0]["review_date"] == ""
    assert rows[0]["rationale"] == ""


def test_pending_labels_are_reported_but_rejected_in_strict_mode():
    assert validate_review_rows([_row()], allow_pending=True)["pending_labels"] == 1

    with pytest.raises(ValueError, match="1 relevance label.*missing"):
        validate_review_rows([_row()])


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"relevance_label": "3"}, "must be 0, 1, or 2"),
        ({"source_url": ""}, "source_url is required"),
        ({"source_url": "file:///tmp/source"}, "public HTTP"),
        ({"retrieval_rank": "0"}, "must be positive"),
        ({"relevance_label": "1"}, "reviewer is required"),
        ({"review_date": "2026-99-99"}, "review_date must use YYYY-MM-DD"),
    ],
)
def test_review_validation_rejects_invalid_or_incomplete_rows(overrides, message):
    with pytest.raises(ValueError, match=message):
        validate_review_rows([_row(**overrides)], allow_pending=True)


def test_review_validation_rejects_duplicate_candidates_and_ranks():
    with pytest.raises(ValueError, match="duplicate query/source record"):
        validate_review_rows([_row(), _row()], allow_pending=True)

    second = _row(card_id="card_beta", source_id="beta")
    with pytest.raises(ValueError, match="duplicate rank"):
        validate_review_rows([_row(), second], allow_pending=True)

    second["retrieval_rank"] = "01"
    with pytest.raises(ValueError, match="duplicate rank"):
        validate_review_rows([_row(), second], allow_pending=True)


def test_score_reports_precision_and_ndcg_but_not_recall():
    rows = [
        _row(
            relevance_label="2",
            reviewer="reviewer-a",
            review_date="2026-12-06",
            rationale="Directly addresses the query.",
        ),
        _row(
            card_id="card_beta",
            source_id="beta",
            source_name="Volunteer directory",
            source_url="https://example.test/beta",
            retrieval_rank="2",
            relevance_label="0",
            reviewer="reviewer-a",
            review_date="2026-12-06",
            rationale="No scheduling functionality.",
        ),
    ]

    report = score_review(rows, k=2)

    assert report["precision_at_k_macro"] == 0.5
    assert report["ndcg_at_k_macro"] == 1.0
    assert report["recall_at_k"] is None
