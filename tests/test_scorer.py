import json

import httpx
from fastapi.testclient import TestClient

from services.scorer.src import main as scorer
from services.scorer.src import model_backend


def _evidence(count: int, platforms: tuple[str, ...] = ("hackernews", "github")):
    return [
        {
            "evidence_id": f"card_{index}#c0",
            "card_id": f"card_{index}",
            "source": platforms[index % len(platforms)],
        }
        for index in range(count)
    ]


def test_demand_score_counts_independent_cards_not_chunks():
    payload = scorer.ScoringContext.model_validate(
        {
            "idea": {},
            "evidence": [
                {"evidence_id": "card_a#c0", "card_id": "card_a", "source": "hackernews"},
                {"evidence_id": "card_a#c1", "card_id": "card_a", "source": "hackernews"},
            ],
        }
    )

    result = scorer.score_dimension(payload, "demand_pain")

    assert result.score == 1
    assert result.features.independent_card_count == 1
    assert result.features.evidence_count == 2
    assert result.evidence_ids == ["card_a#c0", "card_a#c1"]


def test_demand_score_uses_five_cards_and_multiple_platforms():
    payload = scorer.ScoringContext.model_validate(
        {"idea": {}, "evidence": _evidence(5)}
    )

    result = scorer.score_dimension(payload, "demand_pain")

    assert result.score == 5
    assert result.features.independent_card_count == 5
    assert result.features.platform_count == 2


def test_unknown_competition_data_gets_neutral_low_confidence_score():
    payload = scorer.ScoringContext(idea={})

    result = scorer.score_dimension(payload, "competition")

    assert result.score == 2.5
    assert result.confidence == 0.15
    assert "not supplied" in result.reason


def test_missing_competitor_count_stays_neutral_even_if_not_marked_saturated():
    payload = scorer.ScoringContext(
        idea={"market_saturated": False}
    )

    result = scorer.score_dimension(payload, "competition")

    assert result.score == 2.5
    assert result.confidence == 0.15


def test_competition_scoring_uses_explicit_market_features():
    payload = scorer.ScoringContext(
        idea={
            "direct_competitor_count": 3,
            "underserved_segment": True,
        }
    )

    assert scorer.score_dimension(payload, "competition").score == 3


def test_differentiation_requires_documented_segment_and_gap_for_five():
    payload = scorer.ScoringContext(
        idea={
            "differentiators": ["offline mode", "private sync"],
            "target_segment": "rural students",
            "unaddressed_gap": True,
        }
    )

    result = scorer.score_dimension(payload, "differentiation")

    assert result.score == 5
    assert result.features.differentiator_count == 2
    assert result.features.has_target_segment is True


def test_feasibility_uses_team_capacity_and_build_estimate():
    payload = scorer.ScoringContext(
        idea={"estimated_hours": 160},
        profile={
            "hours_per_week": 10,
            "weeks_available": 8,
            "team_size": 3,
        },
    )

    result = scorer.score_dimension(payload, "feasibility")

    assert result.score == 5
    assert result.features.available_hours == 240
    assert result.features.capacity_ratio == 1.5


def test_risk_blocker_forces_zero_and_unknown_risk_is_not_overstated():
    blocker = scorer.score_dimension(
        scorer.ScoringContext(idea={"risk_blocker": True}),
        "risk",
    )
    unknown = scorer.score_dimension(scorer.ScoringContext(idea={}), "risk")

    assert blocker.score == 0
    assert blocker.confidence == 0.9
    assert unknown.score == 2.5
    assert unknown.confidence == 0.15


def test_learning_score_compares_declared_target_skills_and_priorities():
    payload = scorer.ScoringContext(
        idea={"skills_to_learn": ["python", "testing", "deployment"]},
        profile={"learning_priorities": ["python", "testing", "deployment"]},
    )

    result = scorer.score_dimension(payload, "learning")

    assert result.score == 5
    assert result.features.matched_priority_count == 3
    assert result.features.priority_coverage == 1


def test_score_all_returns_six_typed_dimension_results_in_parallel():
    payload = {
        "idea": {
            "estimated_hours": 100,
            "direct_competitor_count": 1,
            "differentiators": ["offline mode"],
            "target_segment": "students",
            "risk_blocker": False,
            "risk_flags": [],
            "skills_to_learn": ["python"],
        },
        "evidence": _evidence(5),
        "profile": {
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "learning_priorities": ["python"],
        },
    }

    with TestClient(scorer.app) as client:
        response = client.post("/score-all", json=payload)

    assert response.status_code == 200
    result = response.json()
    assert result["parallel"] is True
    assert [item["dimension"] for item in result["scores"]] == list(scorer.DIMENSIONS)
    assert all(item["rubric_version"].endswith("@v3") for item in result["scores"])
    assert all(item["model"] == scorer.MODEL_NAME for item in result["scores"])


def test_score_all_isolates_failed_dimension_with_explicit_neutral_fallback(
    monkeypatch,
):
    def fail_dimension(_payload):
        raise ValueError("private scorer detail")

    monkeypatch.setitem(scorer.SCORERS, "competition", fail_dimension)
    with TestClient(scorer.app) as client:
        response = client.post(
            "/score-all",
            json={"idea": {}, "evidence": _evidence(2), "profile": {}},
        )

    assert response.status_code == 200
    result = response.json()
    assert [item["dimension"] for item in result["scores"]] == list(scorer.DIMENSIONS)
    assert all(
        item["model"] == scorer.MODEL_NAME
        for item in result["scores"]
        if item["dimension"] != "competition"
    )
    fallback = next(
        item for item in result["scores"] if item["dimension"] == "competition"
    )
    assert fallback["score"] == 2.5
    assert fallback["confidence"] == 0.0
    assert fallback["evidence_ids"] == []
    assert fallback["model"] == f"{scorer.MODEL_NAME}:fallback"
    assert "neutral fallback" in fallback["reason"]
    assert result["failures"] == [
        {
            "dimension": "competition",
            "error_type": "ValueError",
            "fallback": "neutral",
            "message": "Scoring failed; a low-confidence neutral fallback was returned.",
        }
    ]
    assert "private scorer detail" not in response.text


def test_score_endpoint_validates_dimension_and_exposes_health():
    with TestClient(scorer.app) as client:
        valid = client.post(
            "/score",
            json={
                "rubric": {"dimension": "feasibility", "version": 3},
                "idea": {"estimated_hours": 100},
                "profile": {
                    "hours_per_week": 10,
                    "weeks_available": 10,
                    "team_size": 2,
                },
                "evidence": [],
            },
        )
        invalid = client.post(
            "/score",
            json={"rubric": {"dimension": "novelty"}, "idea": {}, "evidence": []},
        )
        readiness = client.get("/ready")

    assert valid.status_code == 200
    assert valid.json()["score"] == 5
    assert valid.json()["dimension"] == "feasibility"
    assert invalid.status_code == 422
    assert readiness.json() == {"status": "ready", "model": scorer.MODEL_NAME}


def test_score_endpoint_accepts_legacy_evidence_ids_without_card_metadata():
    with TestClient(scorer.app) as client:
        response = client.post(
            "/score",
            json={
                "rubric": {"dimension": "demand_pain", "version": 3},
                "idea": {},
                "evidence": [{"evidence_id": "card_legacy#c0"}],
            },
        )

    assert response.status_code == 200
    assert response.json()["score"] == 1
    assert response.json()["evidence_ids"] == ["card_legacy#c0"]
    assert response.json()["features"]["independent_card_count"] == 1


def test_score_endpoint_rejects_v4_without_a_matching_model():
    with TestClient(scorer.app) as client:
        response = client.post(
            "/score",
            json={
                "rubric": {"dimension": "demand_pain", "version": 4},
                "idea": {"problem": "A specific problem."},
                "evidence": [],
            },
        )

    assert response.status_code == 422
    assert "officially trained QLoRA adapter" in response.json()["detail"]


def test_qlora_retry_once_recovers_from_single_malformed_output(monkeypatch):
    attempts = {"demand_pain": 0}

    class RetryOnceRuntime:
        model_name = "tinyllama-qlora@abcdef123456"
        rubric_versions = (3,)

        def score(self, _payload, dimension, *, rubric_version):
            assert rubric_version == 3
            if dimension == "demand_pain":
                attempts["demand_pain"] += 1
                if attempts["demand_pain"] == 1:
                    raise model_backend.ModelOutputError("malformed JSON on first attempt")
            return {
                "score": 4.0,
                "reason": "Grounded in evidence.",
                "evidence_ids": ["card_0#c0"],
            }

    monkeypatch.setattr(scorer, "_model_runtime", RetryOnceRuntime())
    monkeypatch.setattr(scorer, "_fallback_runtime", None)
    payload = scorer.ScoringContext.model_validate(
        {"idea": {}, "evidence": _evidence(2), "profile": {}}
    )

    batch = scorer.score_all(payload)

    assert attempts["demand_pain"] == 2
    assert batch.fallback_used is False
    assert batch.failures == []
    assert all(item.model == RetryOnceRuntime.model_name for item in batch.scores)


def test_qlora_retry_exhaustion_uses_hosted_fallback_with_validated_evidence(monkeypatch):
    class FailingDemandRuntime:
        model_name = "tinyllama-qlora@abcdef123456"
        rubric_versions = (3,)

        def score(self, _payload, dimension, *, rubric_version):
            if dimension == "demand_pain":
                raise model_backend.ModelOutputError("malformed JSON every time")
            return {
                "score": 3.5,
                "reason": "Local QLoRA scored cleanly.",
                "evidence_ids": ["card_0#c0"],
            }

    def fallback_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 4.5,
                                    "reason": "Hosted fallback confirmed multi-platform pain.",
                                    "evidence_ids": ["card_0#c0", "card_1#c0"],
                                }
                            )
                        }
                    }
                ]
            },
        )

    fallback_client = httpx.Client(transport=httpx.MockTransport(fallback_handler))
    fallback = model_backend.HostedFallbackScorer(
        base_url="https://llm.example.com/v1",
        model="gpt-4o-mini",
        api_key="test-key",
        client=fallback_client,
    )
    monkeypatch.setattr(scorer, "_model_runtime", FailingDemandRuntime())
    monkeypatch.setattr(scorer, "_fallback_runtime", fallback)
    monkeypatch.setenv("SCORER_MODEL_BACKEND", "qlora")

    payload = scorer.ScoringContext.model_validate(
        {"idea": {}, "evidence": _evidence(2), "profile": {}}
    )
    batch = scorer.score_all(payload)

    assert batch.fallback_used is True
    assert batch.failures == []
    demand = next(item for item in batch.scores if item.dimension == "demand_pain")
    assert demand.score == 4.5
    assert demand.model == "hosted-fallback:gpt-4o-mini"
    assert demand.evidence_ids == ["card_0#c0", "card_1#c0"]
    other = next(item for item in batch.scores if item.dimension == "competition")
    assert other.model == FailingDemandRuntime.model_name
    assert scorer.ready() == {
        "status": "ready",
        "model": FailingDemandRuntime.model_name,
        "fallback_configured": True,
    }


def test_hosted_fallback_fabricated_evidence_or_invalid_json_falls_back_to_neutral(
    monkeypatch,
):
    class AlwaysFailRuntime:
        model_name = "tinyllama-qlora@abcdef123456"
        rubric_versions = (3,)

        def score(self, _payload, dimension, *, rubric_version):
            if dimension in {"demand_pain", "competition"}:
                raise model_backend.ModelOutputError("bad local output")
            return {
                "score": 3.0,
                "reason": "Valid local output.",
                "evidence_ids": ["card_0#c0"],
            }

    call_count = {"n": 0}

    def bad_fallback_handler(_request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        if call_count["n"] == 1:
            content = json.dumps(
                {
                    "score": 5.0,
                    "reason": "Cites hallucinated evidence.",
                    "evidence_ids": ["fabricated#c99"],
                }
            )
        else:
            content = "{not valid json"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}]},
        )

    fallback_client = httpx.Client(transport=httpx.MockTransport(bad_fallback_handler))
    fallback = model_backend.HostedFallbackScorer(
        base_url="http://localhost:11434/v1",
        model="llama3.1",
        client=fallback_client,
    )
    monkeypatch.setattr(scorer, "_model_runtime", AlwaysFailRuntime())
    monkeypatch.setattr(scorer, "_fallback_runtime", fallback)

    payload = scorer.ScoringContext.model_validate(
        {"idea": {}, "evidence": _evidence(2), "profile": {}}
    )
    batch = scorer.score_all(payload)

    assert batch.fallback_used is True
    assert len(batch.failures) == 2
    for failed_dim in ("demand_pain", "competition"):
        score_item = next(item for item in batch.scores if item.dimension == failed_dim)
        assert score_item.score == 2.5
        assert score_item.confidence == 0.0
        assert score_item.evidence_ids == []
        assert score_item.model == f"{scorer.MODEL_NAME}:fallback"

    failure_map = {item.dimension: item for item in batch.failures}
    assert failure_map["demand_pain"].error_type == "ModelOutputError"
    assert failure_map["demand_pain"].fallback == "hosted_failed"
    assert failure_map["competition"].error_type == "ModelOutputError"
    assert failure_map["competition"].fallback == "hosted_failed"
