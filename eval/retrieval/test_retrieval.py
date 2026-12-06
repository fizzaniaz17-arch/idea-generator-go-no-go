import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from eval.retrieval.evaluate import (
    CARDS_PATH,
    MINIMUM_RECALL_AT_5,
    evaluate_retrieval,
    load_queries,
    run_evaluation,
)
from services.kb.src.main import (
    CardRecord,
    SearchError,
    app,
    chunk_card,
    search,
)


@pytest.fixture
def cards():
    return [
        CardRecord(
            id="card_alpha",
            source_id="alpha",
            name="Campus meal exchange",
            summary="Redistributes campus food surplus to students.",
            problem="Affordable meals and food waste.",
            customer="University students",
            niche_tags=["education", "sustainability"],
            stage="prototype",
            source="hackernews",
            url="https://example.test/alpha",
            text="Campus meal donations and surplus pickup.",
            fetched_at=datetime(2026, 1, 10, tzinfo=timezone.utc),
        ),
        CardRecord(
            id="card_beta",
            source_id="beta",
            name="Encrypted notes for students",
            summary="Private markdown notes stored locally.",
            problem="Students want private study notes.",
            customer="Privacy-conscious learners",
            niche_tags=["privacy", "education"],
            stage="launched",
            source="github",
            url="https://example.test/beta",
            text="Offline encrypted markdown notebook.",
            fetched_at=datetime(2026, 2, 10, tzinfo=timezone.utc),
        ),
        CardRecord(
            id="card_gamma",
            source_id="gamma",
            name="Campus course planner",
            summary="Organizes assignment deadlines.",
            problem="Students need course planning.",
            customer="University students",
            niche_tags=["education", "productivity"],
            stage="prototype",
            source="reddit",
            url="https://example.test/gamma",
            text="Study schedules and assignment reminders.",
            fetched_at=datetime(2025, 12, 10, tzinfo=timezone.utc),
        ),
    ]


def test_search_returns_ranked_card_linked_evidence(cards):
    result = search(
        {"query": "campus food surplus", "limit": 2},
        cards=cards,
        retrieved_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )

    assert result["total"] == 2
    assert result["items"][0]["card_id"] == "card_alpha"
    assert result["items"][0]["evidence_id"].startswith("card_alpha#c")
    assert result["items"][0]["url"] == "https://example.test/alpha"
    assert result["items"][0]["retrieved_at"] == "2026-03-01T00:00:00+00:00"
    assert result["items"][0]["score"] >= result["items"][1]["score"]


def test_search_applies_source_niche_and_date_filters(cards):
    result = search(
        {
            "query": "student notes",
            "sources": ["github"],
            "niches": ["PRIVACY"],
            "date_from": "2026-02-01",
            "date_to": "2026-02-28",
        },
        cards=cards,
    )

    assert [item["card_id"] for item in result["items"]] == ["card_beta"]


def test_search_with_no_match_returns_empty_results_not_unrelated_cards(cards):
    result = search({"query": "underwater asteroid drilling"}, cards=cards)

    assert result == {"items": [], "total": 0}


def test_search_returns_empty_when_snapshot_is_missing(tmp_path):
    assert search(
        {"query": "anything"},
        snapshot_path=tmp_path / "missing.json",
    ) == {"items": [], "total": 0}


def test_search_rejects_bad_snapshot_instead_of_silently_returning_results(tmp_path):
    snapshot = tmp_path / "cards.json"
    snapshot.write_text("{", encoding="utf-8")

    with pytest.raises(SearchError, match="Unable to load knowledge base cards"):
        search({"query": "anything"}, snapshot_path=snapshot)


def test_chunking_preserves_card_id_and_overlaps_words(cards):
    chunks = chunk_card(cards[0], chunk_words=8, overlap=2)

    assert len(chunks) > 1
    assert all(chunk.card_id == cards[0].id for chunk in chunks)
    assert chunks[0].evidence_id == "card_alpha#c0"
    assert chunks[1].evidence_id == "card_alpha#c1"
    first_words = chunks[0].text.split()
    second_words = chunks[1].text.split()
    assert first_words[-2:] == second_words[:2]


def test_chunking_rejects_invalid_size(cards):
    with pytest.raises(ValueError, match="chunk_words must be positive"):
        chunk_card(cards[0], chunk_words=4, overlap=4)


def test_search_returns_only_best_chunk_per_card(cards):
    long_card = cards[0].model_copy(
        update={"text": " ".join(["campus meal surplus"] * 300)}
    )

    result = search(
        {"query": "campus meal surplus", "limit": 10},
        cards=[long_card],
    )

    assert result["total"] == 1
    assert len(result["items"]) == 1


def test_search_rejects_blank_query_and_reversed_date_range():
    with pytest.raises(ValueError, match="query must not be blank"):
        search({"query": "   "}, cards=[])
    with pytest.raises(ValueError, match="date_from must be on or before date_to"):
        search(
            {
                "query": "topic",
                "date_from": "2026-02-01",
                "date_to": "2026-01-01",
            },
            cards=[],
        )


def test_search_api_validates_payload_and_reports_health(cards, monkeypatch):
    from services.kb.src import main as kb_main

    monkeypatch.setattr(kb_main, "load_cards", lambda snapshot_path=kb_main.SNAPSHOT_PATH: cards)
    with TestClient(app) as client:
        invalid = client.post("/search", json={"query": ""})
        valid = client.post(
            "/search",
            json={"query": "campus food", "sources": ["hackernews"]},
        )
        readiness = client.get("/ready")

    assert invalid.status_code == 422
    assert valid.status_code == 200
    assert valid.json()["items"][0]["card_id"] == "card_alpha"
    assert readiness.json() == {"status": "ready", "cards": 3}


def test_retrieval_evaluation_uses_at_least_twenty_written_queries():
    cards = [
        CardRecord.model_validate(item)
        for item in json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    ]
    queries = load_queries()

    report = evaluate_retrieval(cards, queries, k=5)

    assert report["query_count"] >= 20
    assert report["recall_at_5"] >= MINIMUM_RECALL_AT_5


def test_retrieval_evaluation_rejects_relevance_ids_missing_from_corpus(cards):
    with pytest.raises(
        ValueError,
        match="card IDs absent from the evaluation corpus: card_not_in_snapshot",
    ):
        evaluate_retrieval(
            cards,
            [
                {
                    "query": "campus food surplus",
                    "relevant_card_ids": ["card_not_in_snapshot"],
                }
            ],
        )


def test_retrieval_evaluation_accepts_explicit_corpus_and_query_files(tmp_path, cards):
    cards_path = tmp_path / "cards.json"
    cards_path.write_text(
        json.dumps([card.model_dump(mode="json") for card in cards]),
        encoding="utf-8",
    )
    queries_path = tmp_path / "queries.jsonl"
    queries_path.write_text(
        json.dumps(
            {
                "query": "campus food surplus",
                "relevant_card_ids": ["card_alpha"],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = run_evaluation(cards_path, queries_path)

    assert report["query_count"] == 1
    assert report["recall_at_5"] == 1
