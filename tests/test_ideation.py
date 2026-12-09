from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from services.ideation.src import main as ideation_main
from services.kb.src.main import CardRecord
from services.niche.src import main as niche_main


def _card(
    card_id: str,
    source: str,
    text: str,
    *,
    stage: str = "prototype",
    problem: str = "Affordable campus meal planning",
) -> CardRecord:
    return CardRecord(
        id=card_id,
        source_id=card_id,
        name=f"Campus meal project {card_id}",
        summary=text,
        problem=problem,
        customer="University students",
        niche_tags=["education"],
        stage=stage,
        source=source,
        url=f"https://example.test/{card_id}",
        text=text,
        fetched_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )


@pytest.fixture
def cards():
    return [
        _card("alpha", "hackernews", "Students need affordable campus meal planning."),
        _card("beta", "github", "A campus meal planning project for students."),
    ]


def test_generate_returns_idea_with_evidence_and_three_role_debate(cards):
    result = ideation_main.generate(
        {"niches": ["education"], "max_rounds": 3},
        cards=cards,
    )

    assert result["cards_analyzed"] == 2
    assert result["agent_implementation"] == "deterministic_baseline"
    assert result["ideas"]
    idea = result["ideas"][0]
    assert idea["niche"] == "education"
    assert idea["gap_analysis"]["supporting_card_count"] >= 2
    assert {item["card_id"] for item in idea["evidence"]} == {"alpha", "beta"}
    assert all(item["evidence_id"].endswith("#c0") for item in idea["evidence"])
    assert {turn["agent"] for turn in idea["debate"]} == {
        "ideator",
        "gap_analyst",
        "skeptic",
    }
    assert max(turn["round"] for turn in idea["debate"]) == 3
    assert len(idea["debate"]) == 9


def test_generate_respects_shorter_debate_bound(cards):
    result = ideation_main.generate({"max_rounds": 1}, cards=cards)

    assert len(result["ideas"][0]["debate"]) == 3
    assert {turn["round"] for turn in result["ideas"][0]["debate"]} == {1}


def test_generate_does_not_invent_ideas_without_repeated_evidence():
    result = ideation_main.generate(
        {},
        cards=[_card("single", "hackernews", "A single report about campus meals.")],
    )

    assert result["ideas"] == []
    assert result["reason"] == (
        "No recurring problem signals met the minimum evidence threshold."
    )


def test_generate_rejects_more_than_three_debate_rounds(cards):
    with pytest.raises(ValueError, match="max_rounds"):
        ideation_main.generate({"max_rounds": 4}, cards=cards)


def test_generate_api_validates_payload_and_propagates_empty_snapshot(monkeypatch, cards):
    monkeypatch.setattr(ideation_main, "load_cards", lambda: cards)
    monkeypatch.setattr(niche_main, "load_cards", lambda: cards)

    with TestClient(ideation_main.app) as client:
        invalid = client.post("/generate", json={"max_rounds": 4})
        valid = client.post("/generate", json={"niches": ["education"]})
        readiness = client.get("/ready")

    assert invalid.status_code == 422
    assert valid.status_code == 200
    assert valid.json()["ideas"]
    assert readiness.json() == {"status": "ready", "cards": 2}


def test_generate_reports_snapshot_errors_as_service_unavailable(monkeypatch):
    def fail_load():
        raise ideation_main.SearchError("snapshot is invalid")

    monkeypatch.setattr(ideation_main, "load_cards", fail_load)

    with TestClient(ideation_main.app) as client:
        response = client.post("/generate", json={})

    assert response.status_code == 503
    assert "Unable to generate ideas" in response.json()["detail"]


def test_skeptic_rejects_defeated_idea_with_saturation_or_failure_evidence():
    cards = [
        _card(
            "alpha",
            "hackernews",
            "Students need campus meal planning.",
            problem="Campus meal",
        ),
        _card(
            "beta",
            "github",
            "Campus meal market is already saturated and previous apps shut down.",
            stage="sunset",
            problem="Campus meal",
        ),
    ]

    result = ideation_main.generate(
        {"niches": ["education"], "max_rounds": 3},
        cards=cards,
    )

    assert result["ideas"] == []
    assert len(result["rejected_ideas"]) == 1
    rejected = result["rejected_ideas"][0]
    assert rejected["status"] == "rejected"
    assert rejected["rejected_by"] == "skeptic"
    assert rejected["defeating_evidence_ids"] == ["beta#c0"]
    assert "beta" in rejected["rejection_reason"]
    assert max(turn["round"] for turn in rejected["debate"]) <= 3
    skeptic_turn = next(
        turn for turn in rejected["debate"] if turn["agent"] == "skeptic"
    )
    assert skeptic_turn["evidence_ids"] == ["beta#c0"]
    assert "defeating evidence" in result["reason"]


def test_strict_skeptic_rejects_single_source_candidate():
    cards = [
        _card(
            "alpha",
            "hackernews",
            "Students want campus meal tools.",
            problem="Campus meal",
        ),
        _card(
            "beta",
            "hackernews",
            "Another campus meal request.",
            problem="Campus meal",
        ),
    ]

    result = ideation_main.generate(
        {"niches": ["education"], "max_rounds": 2, "strict_skeptic": True},
        cards=cards,
    )

    assert result["ideas"] == []
    assert len(result["rejected_ideas"]) == 1
    rejected = result["rejected_ideas"][0]
    assert rejected["status"] == "rejected"
    assert rejected["rejected_by"] == "skeptic"
    assert set(rejected["defeating_evidence_ids"]) == {"alpha#c0", "beta#c0"}


def test_single_source_survivable_idea_is_revised_when_max_rounds_at_least_two():
    cards = [
        _card(
            "alpha",
            "hackernews",
            "Students want campus meal tools.",
            problem="Campus meal",
        ),
        _card(
            "beta",
            "hackernews",
            "Another campus meal request.",
            problem="Campus meal",
        ),
    ]

    revised_result = ideation_main.generate(
        {"niches": ["education"], "max_rounds": 2},
        cards=cards,
    )

    assert revised_result["rejected_ideas"] == []
    assert len(revised_result["ideas"]) == 1
    idea = revised_result["ideas"][0]
    assert idea["status"] == "revised"
    assert "hackernews" in idea["revision_reason"]
    assert "cross-source corroboration" in idea["revision_reason"]
    assert max(turn["round"] for turn in idea["debate"]) == 2


def test_unsupported_skeptic_objection_cannot_reject_idea(cards):
    idea = {
        "title": "Education Campus Meal Helper",
        "status": "retained",
        "evidence": [{"evidence_id": "alpha#c0"}, {"evidence_id": "beta#c0"}],
    }
    missing_ids_eval = ideation_main.evaluate_skeptic_objection(
        idea,
        {"action": "reject", "reason": "No market"},
        cards,
    )
    fabricated_ids_eval = ideation_main.evaluate_skeptic_objection(
        idea,
        {"action": "reject", "reason": "Crowded", "evidence_ids": ["fabricated#c0"]},
        cards,
    )

    assert missing_ids_eval["accepted"] is False
    assert missing_ids_eval["ignored"] is True
    assert missing_ids_eval["resulting_status"] == "retained"
    assert fabricated_ids_eval["accepted"] is False
    assert fabricated_ids_eval["ignored"] is True
    assert fabricated_ids_eval["resulting_status"] == "retained"

    candidate = {
        "niche": "education",
        "phrase": "campus meal",
        "card_count": 2,
        "evidence": [
            {"card_id": "alpha", "source": "hackernews", "url": "https://example.test/alpha"},
            {"card_id": "beta", "source": "github", "url": "https://example.test/beta"},
        ],
        "basis": "recurring adjacent terms across distinct cards",
    }
    built = ideation_main._idea_from_gap(
        candidate,
        {card.id: card for card in cards},
        max_rounds=2,
        extra_objections=[
            {"action": "reject", "reason": "Unsupported claim", "evidence_ids": ["ghost#c0"]},
        ],
    )
    assert built["status"] == "retained"
    assert len(built["ignored_unsupported_objections"]) == 1
    assert built["ignored_unsupported_objections"][0]["evidence_ids"] == ["ghost#c0"]
