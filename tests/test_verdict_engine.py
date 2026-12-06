import pytest

from services.verdict.src.engine import DIMENSIONS, VerdictEngine


def worked_example():
    return {
        "idea_id": "idea_1",
        "version": 1,
        "profile_goal": "portfolio",
        "source_count": 5,
        "platform_count": 3,
        "estimated_hours": 100,
        "available_hours": 120,
        "scores": [
            {"dimension": "demand_pain", "score": 3.5, "confidence": 0.8, "evidence_ids": ["a"]},
            {"dimension": "competition", "score": 2.0, "confidence": 0.7, "evidence_ids": ["b"]},
            {"dimension": "differentiation", "score": 3.0, "confidence": 0.8, "evidence_ids": ["c"]},
            {"dimension": "feasibility", "score": 4.0, "confidence": 0.9, "evidence_ids": ["d"]},
            {"dimension": "risk", "score": 3.5, "confidence": 0.8, "evidence_ids": ["e"]},
            {"dimension": "learning", "score": 4.5, "confidence": 0.9, "evidence_ids": ["f"]},
        ],
    }


def test_worked_example_is_go_with_expected_score():
    result = VerdictEngine().evaluate(worked_example())
    assert result["verdict"] == "GO"
    assert result["score"] == 70.5
    assert result["weights"]["feasibility"] == 25
    assert result["sensitivity"]["runs"] == 14


def test_identical_input_produces_identical_verdict():
    data = worked_example()
    engine = VerdictEngine()
    first = engine.evaluate(data)
    second = engine.evaluate(data)

    assert first == second


def test_startup_preset_matches_roadmap_weights():
    data = worked_example()
    data["profile_goal"] = "startup"
    result = VerdictEngine().evaluate(data)
    assert result["weights"]["demand_pain"] == 25
    assert result["weights"]["risk"] == 15
    assert result["weights"]["learning"] == 5


def test_unknown_goal_uses_balanced_weights():
    data = worked_example()
    data["profile_goal"] = None

    result = VerdictEngine().evaluate(data)

    assert result["weights"] == {dimension: pytest.approx(100 / 6) for dimension in DIMENSIONS}
    assert result["versions"]["profile_weights"] == "balanced@v1"


def test_unknown_capacity_returns_insufficient_evidence():
    data = worked_example()
    data["available_hours"] = None

    result = VerdictEngine().evaluate(data)

    assert result["gates"]["feasibility"] == "unknown"
    assert result["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert "Provide both a build-hour estimate" in result["gate_reasons"]["feasibility"]


def test_evidence_gate_is_insufficient_and_explains_missing_evidence():
    data = worked_example()
    data.update(source_count=2, platform_count=1)
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert result["gates"]["evidence"] == "fail"
    assert "3 independent sources" in result["gate_reasons"]["evidence"]


def test_hours_gate_is_no_go_and_reports_gap():
    data = worked_example()
    data.update(estimated_hours=140, available_hours=120)
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "NO-GO"
    assert result["gates"]["feasibility"] == "fail"
    assert "20 hours" in result["gate_reasons"]["feasibility"]


def test_risk_gate_reports_blocker():
    data = worked_example()
    data["risk_blocker"] = "Requires collecting protected health data"
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "NO-GO"
    assert result["gate_reasons"]["risk"] == data["risk_blocker"]


def test_duplicate_gate_allows_differentiation_of_three():
    data = worked_example()
    data["duplicate"] = {"name": "Existing App", "detected": True}
    data["scores"][2]["score"] = 2.9
    result = VerdictEngine().evaluate(data)
    assert result["gates"]["duplicate"] == "fail"
    assert "Existing App" in result["gate_reasons"]["duplicate"]

    data["scores"][2]["score"] = 3.0
    result = VerdictEngine().evaluate(data)
    assert result["gates"]["duplicate"] == "pass"


def test_low_confidence_returns_insufficient_evidence():
    data = worked_example()
    for score in data["scores"]:
        score["confidence"] = 0.1
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "INSUFFICIENT_EVIDENCE"


def test_score_floor_forces_pivot_when_weighted_score_is_high():
    data = worked_example()
    data["scores"][1]["score"] = 1.0
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "PIVOT"
    assert result["weakest_dimension"] == "competition"


def test_threshold_boundaries_are_inclusive():
    data = worked_example()
    data["scores"] = [
        {**score, "score": 3.5}
        for score in data["scores"]
    ]
    result = VerdictEngine().evaluate(data)
    assert result["score"] == 70
    assert result["verdict"] == "GO"

    data["scores"] = [{**score, "score": 2.5} for score in data["scores"]]
    result = VerdictEngine().evaluate(data)
    assert result["score"] == 50
    assert result["verdict"] == "PIVOT"


def test_custom_weights_are_normalized():
    data = worked_example()
    data["weights"] = {name: 1 for name in DIMENSIONS}
    result = VerdictEngine().evaluate(data)
    assert sum(result["weights"].values()) == pytest.approx(100)


def test_missing_dimension_is_rejected():
    data = worked_example()
    data["scores"].pop()
    with pytest.raises(ValueError, match="Exactly one score"):
        VerdictEngine().evaluate(data)


def test_what_if_creates_next_version_and_recomputes():
    data = worked_example()
    data["scores"][1]["score"] = 1.5
    result = VerdictEngine().what_if({**data, "dimension": "competition", "score": 3.0})
    assert result["version"] == 2
    assert result["scores"][1]["score"] == 3.0
    assert result["verdict"] in {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}
