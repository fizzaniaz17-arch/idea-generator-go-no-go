from services.verdict.src.engine import VerdictEngine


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
            {"dimension": "demand_pain", "score": 3.5, "confidence": 0.8},
            {"dimension": "competition", "score": 2.0, "confidence": 0.7},
            {"dimension": "differentiation", "score": 3.0, "confidence": 0.8},
            {"dimension": "feasibility", "score": 4.0, "confidence": 0.9},
            {"dimension": "risk", "score": 3.5, "confidence": 0.8},
            {"dimension": "learning", "score": 4.5, "confidence": 0.9},
        ],
    }


def test_worked_example_is_go():
    result = VerdictEngine().evaluate(worked_example())
    assert result["verdict"] == "GO"
    assert result["score"] == 70.5


def test_evidence_gate_is_insufficient():
    data = worked_example()
    data["source_count"] = 2
    data["platform_count"] = 1
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert result["gates"]["evidence"] == "fail"


def test_hours_gate_is_no_go():
    data = worked_example()
    data["estimated_hours"] = 121
    data["available_hours"] = 120
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "NO-GO"
    assert result["gates"]["feasibility"] == "fail"


def test_duplicate_gate_is_no_go_unless_differentiated():
    data = worked_example()
    data["duplicate"] = {"name": "Existing App", "differentiation": 2}
    result = VerdictEngine().evaluate(data)
    assert result["verdict"] == "NO-GO"
    assert result["gates"]["duplicate"] == "fail"
