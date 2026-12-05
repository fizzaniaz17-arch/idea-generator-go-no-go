from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from services.kb.src.main import CardRecord
from services.niche.src import main as niche_main


def _card(
    card_id: str,
    source: str,
    fetched_at: str,
    *,
    niche_tags: list[str] | None = None,
    problem: str = "Affordable campus meal planning",
    name: str = "Campus meal planner",
    summary: str = "Helps students plan affordable campus meals.",
    customer: str = "University students",
) -> CardRecord:
    return CardRecord(
        id=card_id,
        source_id=card_id,
        name=name,
        summary=summary,
        problem=problem,
        customer=customer,
        niche_tags=niche_tags or [],
        stage="prototype",
        source=source,
        url=f"https://example.test/{card_id}",
        text=f"{name}. {summary}",
        fetched_at=datetime.fromisoformat(fetched_at).replace(tzinfo=timezone.utc),
    )


def test_analyze_aggregates_niches_trends_gaps_and_source_coverage():
    cards = [
        _card("old", "hackernews", "2026-01-30T00:00:00"),
        _card("new-a", "github", "2026-03-01T00:00:00"),
        _card("new-b", "hackernews", "2026-03-05T00:00:00"),
        _card(
            "developer",
            "github",
            "2026-03-06T00:00:00",
            name="Open source developer API",
            summary="Programming tools for repository workflows.",
            problem="",
            customer="Software developers",
        ),
    ]

    report = niche_main.analyze(
        {"window_days": 30, "min_support": 2},
        cards=cards,
    )

    education = next(item for item in report["niches"] if item["niche"] == "education")
    education_trend = next(item for item in report["trends"] if item["niche"] == "education")
    recurring_phrase = next(
        item
        for item in report["gap_candidates"]
        if item["niche"] == "education" and item["phrase"] == "campus meal"
    )
    assert education["card_count"] == 3
    assert education["source_counts"] == {
        "hackernews": 2,
        "github": 1,
        "reddit": 0,
        "producthunt": 0,
    }
    assert education_trend["direction"] == "rising"
    assert education_trend["current_count"] == 2
    assert education_trend["previous_count"] == 1
    assert recurring_phrase["card_count"] == 3
    assert len(recurring_phrase["evidence"]) == 3
    assert report["coverage"]["missing_sources"] == ["reddit", "producthunt"]
    assert "not market demand" in report["trend_basis"]


def test_explicit_tags_take_precedence_and_filter_is_case_insensitive():
    cards = [
        _card(
            "manual",
            "hackernews",
            "2026-03-01T00:00:00",
            niche_tags=["Dev Tools"],
            name="Campus study project",
        )
    ]

    report = niche_main.analyze({"niches": ["developer-tools"]}, cards=cards)

    assert [item["niche"] for item in report["niches"]] == ["developer-tools"]
    assert report["coverage"]["classified_cards"] == 1
    assert report["coverage"]["unclassified_cards"] == 0


def test_single_window_does_not_claim_a_trend():
    report = niche_main.analyze(
        {},
        cards=[
            _card(
                "recent",
                "github",
                "2026-03-01T00:00:00",
                niche_tags=["education"],
            )
        ],
    )

    assert report["trends"][0]["direction"] == "insufficient_history"
    assert report["trends"][0]["change_ratio"] is None


def test_empty_snapshot_returns_explicit_empty_coverage(tmp_path):
    report = niche_main.analyze({}, snapshot_path=str(tmp_path / "missing.json"))

    assert report["coverage"]["total_cards"] == 0
    assert report["coverage"]["missing_sources"] == [
        "hackernews",
        "github",
        "reddit",
        "producthunt",
    ]
    assert report["niches"] == []
    assert report["trends"] == []


def test_invalid_snapshot_is_reported_as_service_error(tmp_path):
    snapshot = tmp_path / "cards.json"
    snapshot.write_text("{", encoding="utf-8")

    with pytest.raises(niche_main.NicheAnalysisError, match="Unable to load valid"):
        niche_main.analyze({}, snapshot_path=str(snapshot))


def test_api_validates_requests_and_reports_analysis(monkeypatch):
    cards = [_card("api", "github", "2026-03-01T00:00:00")]
    monkeypatch.setattr(niche_main, "load_cards", lambda snapshot_path=None: cards)

    with TestClient(niche_main.app) as client:
        invalid = client.post("/analyze", json={"window_days": 1})
        valid = client.post("/analyze", json={"niches": ["education"]})
        readiness = client.get("/ready")

    assert invalid.status_code == 422
    assert valid.status_code == 200
    assert valid.json()["coverage"]["total_cards"] == 1
    assert readiness.json() == {"status": "ready", "cards": 1}
