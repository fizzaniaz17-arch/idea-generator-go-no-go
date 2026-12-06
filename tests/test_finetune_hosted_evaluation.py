import json

import httpx
import pytest

from jobs.finetune.evaluate import (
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


def test_hosted_prediction_uses_deterministic_chat_completion_request():
    expected_content = json.dumps(
        {"score": 3, "reason": "Evidence supports this score.", "evidence_ids": ["test#scenario"]}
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
