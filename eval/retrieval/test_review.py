from datetime import datetime, timezone

import pytest

from eval.retrieval.prepare_review import (
    build_review_rows,
    load_review_queries,
)
from eval.retrieval.review_paths import resolve_review_output
from eval.retrieval.score_review import score_review
from eval.retrieval.validate_review import load_review_rows, validate_review_rows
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

    assert load_review_queries(path, repository_root=tmp_path) == [
        {"query_id": "fixture-q001", "query_text": "existing query"}
    ]


def _outside_review_path(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.csv"
    outside.write_text("query_id\n", encoding="utf-8")
    return root, outside


def test_query_loader_rejects_input_outside_repository(tmp_path):
    root, outside = _outside_review_path(tmp_path)
    with pytest.raises(ValueError, match="inside the repository root"):
        load_review_queries(outside, repository_root=root)


def test_csv_loader_rejects_input_outside_repository(tmp_path):
    root, outside = _outside_review_path(tmp_path)
    with pytest.raises(ValueError, match="inside the repository root"):
        load_review_rows(outside, repository_root=root)


def test_review_output_rejects_path_outside_repository(tmp_path):
    root, outside = _outside_review_path(tmp_path)
    with pytest.raises(ValueError, match="inside the repository root"):
        resolve_review_output(outside, repository_root=root)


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


def test_pending_labels_are_reported_when_allowed():
    row = _row()
    assert validate_review_rows([row], allow_pending=True)["pending_labels"] == 1


def test_pending_labels_are_rejected_in_strict_mode():
    row = _row()
    with pytest.raises(ValueError, match="1 relevance label.*missing"):
        validate_review_rows([row])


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


def test_review_validation_rejects_duplicate_sources():
    duplicate_source_rows = [_row(), _row()]
    with pytest.raises(ValueError, match="duplicate query/source record"):
        validate_review_rows(duplicate_source_rows, allow_pending=True)


def test_review_validation_rejects_duplicate_ranks():
    first = _row()
    second = _row(card_id="card_beta", source_id="beta")
    rows = [first, second]
    with pytest.raises(ValueError, match="duplicate rank"):
        validate_review_rows(rows, allow_pending=True)


def test_review_validation_normalizes_duplicate_rank_integers():
    first = _row()
    second = _row(card_id="card_beta", source_id="beta", retrieval_rank="01")
    rows = [first, second]
    with pytest.raises(ValueError, match="duplicate rank"):
        validate_review_rows(rows, allow_pending=True)


def test_rank_parser_rejects_non_integer_values():
    first = _row()
    second = _row(
        card_id="card_beta",
        source_id="beta",
        retrieval_rank="not-a-number",
    )
    with pytest.raises(ValueError, match="retrieval_rank must be an integer"):
        validate_review_rows([first, second], allow_pending=True)


def test_rank_parser_rejects_non_positive_values():
    with pytest.raises(ValueError, match="retrieval_rank must be positive"):
        validate_review_rows([_row(retrieval_rank="0")], allow_pending=True)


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
    assert report["annotation_count"] == 2
    assert report["validation_status"] == "strict_validation_passed"
    assert report["pending_labels"] == 0
    assert report["recall_at_k"] is None


def test_score_refuses_to_calculate_metrics_for_pending_annotations():
    with pytest.raises(ValueError, match="1 relevance label.*missing"):
        score_review([_row()], k=1)
