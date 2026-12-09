import json

import httpx
import pytest

from jobs.finetune.evaluate import (
    _find_non_improvement_examples,
    _hosted_model_config_from_environment,
    _hosted_prediction,
)


def _example() -> dict:
    return {
        "dimension": "demand_pain",
        "idea": {"problem": "A test problem"},
        "profile": {},
        "evidence": [{"evidence_id": "test#scenario", "text": "Test evidence"}],
    }


def test_hosted_model_configuration_requires_all_values(monkeypatch):
    monkeypatch.setenv("HOSTED_MODEL_API_BASE_URL", "https://api.example.test/v1")
    monkeypatch.setenv("HOSTED_MODEL_API_KEY", "test-secret")
    monkeypatch.delenv("HOSTED_MODEL_NAME", raising=False)

    with pytest.raises(ValueError, match="HOSTED_MODEL_NAME"):
        _hosted_model_config_from_environment()


def test_hosted_model_configuration_rejects_plain_http_remote_endpoint(monkeypatch):
    monkeypatch.setenv("HOSTED_MODEL_API_BASE_URL", "http://api.example.test/v1")
    monkeypatch.setenv("HOSTED_MODEL_API_KEY", "test-secret")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "test-model")

    with pytest.raises(ValueError, match="must use HTTPS"):
        _hosted_model_config_from_environment()


def test_hosted_model_configuration_allows_loopback_http(monkeypatch):
    monkeypatch.setenv("HOSTED_MODEL_API_BASE_URL", "http://127.0.0.1:11434/v1/")
    monkeypatch.setenv("HOSTED_MODEL_API_KEY", "ollama-local")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "qwen2.5:7b")

    config = _hosted_model_config_from_environment()
    assert config == {
        "base_url": "http://127.0.0.1:11434/v1",
        "api_key": "ollama-local",
        "model": "qwen2.5:7b",
    }


def test_hosted_prediction_uses_deterministic_chat_completion_request():
    expected_content = json.dumps(
        {
            "score": 3,
            "reason": "Evidence supports this score.",
            "evidence_ids": ["test#scenario"],
        }
    )
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": expected_content}}]},
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        raw, _ = _hosted_prediction(
            client,
            _example(),
            base_url="https://api.example.test/v1",
            api_key="test-secret",
            model="test-model",
            max_new_tokens=64,
        )

    request = requests[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.example.test/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-secret"
    assert body["model"] == "test-model"
    assert body["temperature"] == 0
    assert body["max_tokens"] == 64
    assert body["messages"][0]["content"].startswith("demand_pain v3.")
    assert raw == expected_content


def test_find_non_improvement_examples_captures_invalid_and_regressed_cases():
    base_results = {
        "per_example_predictions": [
            {
                "example_id": "ex-1",
                "idea_id": "idea-1",
                "dimension": "risk",
                "reference_score": 3,
                "valid_json": True,
                "predicted_score": 3.0,
                "absolute_error": 0.0,
                "raw_output": '{"score": 3}',
            },
            {
                "example_id": "ex-2",
                "idea_id": "idea-2",
                "dimension": "feasibility",
                "reference_score": 4,
                "valid_json": True,
                "predicted_score": 3.0,
                "absolute_error": 1.0,
                "raw_output": '{"score": 3}',
            },
        ]
    }
    finetuned_results = {
        "per_example_predictions": [
            {
                "example_id": "ex-1",
                "idea_id": "idea-1",
                "dimension": "risk",
                "reference_score": 3,
                "valid_json": False,
                "predicted_score": None,
                "absolute_error": None,
                "raw_output": "not json",
            },
            {
                "example_id": "ex-2",
                "idea_id": "idea-2",
                "dimension": "feasibility",
                "reference_score": 4,
                "valid_json": True,
                "predicted_score": 1.0,
                "absolute_error": 3.0,
                "raw_output": '{"score": 1}',
            },
        ]
    }

    cases = _find_non_improvement_examples(base_results, finetuned_results)
    assert len(cases) == 2
    assert cases[0]["example_id"] == "ex-1"
    assert "invalid JSON" in cases[0]["failure_reason"]
    assert cases[1]["example_id"] == "ex-2"
    assert "exceeded base" in cases[1]["failure_reason"]
