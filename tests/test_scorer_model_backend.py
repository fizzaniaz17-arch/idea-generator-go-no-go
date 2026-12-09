import json

import httpx
import pytest

from jobs.finetune.modeling import hash_directory_contents
from services.scorer.src import main as scorer
from services.scorer.src import model_backend


REVISION = "fe8a4ea1ffedaf415f4da2f062534de366a451e6"


def test_qlora_scorer_builds_prompt_and_rejects_unknown_evidence(monkeypatch, tmp_path):
    observed = {}

    def generate(_model, _tokenizer, _device, example, **_kwargs):
        observed.update(example)
        return (
            json.dumps(
                {
                    "score": 4,
                    "reason": "The provided evidence describes this problem.",
                    "evidence_ids": ["card-1#c0"],
                }
            ),
            0.1,
        )

    monkeypatch.setattr(model_backend, "generate_prediction", generate)
    runtime = model_backend.QLoRAScorer(
        object(),
        object(),
        object(),
        revision=REVISION,
    )
    payload = scorer.ScoringContext.model_validate(
        {
            "idea": {"title": "Campus planner", "problem": "Students need planning."},
            "profile": {"learning_priorities": ["testing"]},
            "evidence": [
                {
                    "evidence_id": "card-1#c0",
                    "source": "github",
                    "text": "Students describe planning difficulties.",
                },
                {
                    "evidence_id": "card-2#c0",
                    "source": "hackernews",
                    "text": "Another planning discussion.",
                },
            ],
        }
    )

    prediction = runtime.score(payload, "demand_pain")

    assert prediction["score"] == 4
    assert prediction["evidence_ids"] == ["card-1#c0"]
    assert observed["dimension"] == "demand_pain"
    assert observed["idea"]["problem"] == "Students need planning."
    assert observed["evidence"][0]["text"] == "Students describe planning difficulties."

    def generate_unknown(*_args, **_kwargs):
        return (
            '{"score": 4, "reason": "Unsupported citation.", '
            '"evidence_ids": ["not-provided#c0"]}',
            0.1,
        )

    monkeypatch.setattr(model_backend, "generate_prediction", generate_unknown)
    with pytest.raises(model_backend.ModelOutputError, match="unknown evidence IDs"):
        runtime.score(payload, "demand_pain")


def test_qlora_scorer_uses_requested_supported_rubric_version(monkeypatch):
    observed = {}

    def generate(_model, _tokenizer, _device, example, **_kwargs):
        observed.update(example)
        return (
            json.dumps(
                {
                    "score": 4,
                    "reason": "The provided evidence describes this problem.",
                    "evidence_ids": ["card-1#c0"],
                }
            ),
            0.1,
        )

    monkeypatch.setattr(model_backend, "generate_prediction", generate)
    runtime = model_backend.QLoRAScorer(
        object(),
        object(),
        object(),
        revision=REVISION,
        rubric_versions=(4,),
    )
    payload = scorer.ScoringContext.model_validate(
        {
            "idea": {"problem": "A specific user problem."},
            "evidence": [{"evidence_id": "card-1#c0", "text": "Observed need."}],
        }
    )

    runtime.score(payload, "demand_pain", rubric_version=4)

    assert observed["rubric_version"] == "demand_pain@v4"
    with pytest.raises(model_backend.ModelOutputError, match="does not support rubric"):
        runtime.score(payload, "demand_pain", rubric_version=3)


def test_configured_backend_loads_only_hash_verified_official_adapter(
    monkeypatch,
    tmp_path,
):
    adapter_path = tmp_path / "run" / "adapter"
    adapter_path.mkdir(parents=True)
    (adapter_path / "adapter.bin").write_bytes(b"adapter")
    config_path = adapter_path.parent / "training_config.json"
    config = {
        "training_mode": "official",
        "base_model": model_backend.DEFAULT_MODEL,
        "base_model_commit": REVISION,
        "adapter_sha256": hash_directory_contents(adapter_path),
    }
    config_path.write_text(json.dumps(config), encoding="utf-8")
    loaded = []

    def load_model(model_name, **kwargs):
        loaded.append((model_name, kwargs))
        return object(), object(), object()

    monkeypatch.setattr(
        "jobs.finetune.modeling.load_model_and_tokenizer",
        load_model,
        raising=False,
    )
    monkeypatch.setenv("SCORER_MODEL_BACKEND", "qlora")
    monkeypatch.setenv("SCORER_ADAPTER_PATH", str(adapter_path))

    runtime = model_backend.load_configured_scorer()

    assert runtime is not None
    assert runtime.model_name == f"tinyllama-qlora@{REVISION[:12]}"
    assert runtime.rubric_versions == (3,)
    assert loaded[0][0] == model_backend.DEFAULT_MODEL
    assert loaded[0][1]["revision"] == REVISION

    (adapter_path / "adapter.bin").write_bytes(b"modified")
    with pytest.raises(RuntimeError, match="SHA-256"):
        model_backend.load_configured_scorer()


def test_score_all_reports_serialized_model_backend(monkeypatch):
    class FakeRuntime:
        model_name = f"tinyllama-qlora@{REVISION[:12]}"
        rubric_versions = (3,)

        def score(self, _payload, _dimension, *, rubric_version):
            assert rubric_version == 3
            return {
                "score": 3.5,
                "reason": "Model output grounded in supplied context.",
                "evidence_ids": ["card-1#c0"],
            }

    monkeypatch.setattr(scorer, "_model_runtime", FakeRuntime())
    response = scorer.score_all(
        scorer.ScoringContext.model_validate(
            {"idea": {}, "evidence": [{"evidence_id": "card-1#c0"}]}
        )
    )

    assert response.parallel is False
    assert response.model == FakeRuntime.model_name
    assert all(item.model == FakeRuntime.model_name for item in response.scores)
    assert all(item.score == 3.5 for item in response.scores)
    assert all(item.rubric_version.endswith("@v3") for item in response.scores)


def test_score_all_uses_latest_supported_rubric_when_v3_is_unavailable(monkeypatch):
    class FakeRuntime:
        model_name = f"tinyllama-qlora@{REVISION[:12]}"
        rubric_versions = (4,)

        def score(self, _payload, _dimension, *, rubric_version):
            return {
                "score": 3.5,
                "reason": "Model output grounded in supplied context.",
                "evidence_ids": ["card-1#c0"],
            }

    monkeypatch.setattr(scorer, "_model_runtime", FakeRuntime())
    response = scorer.score_all(
        scorer.ScoringContext.model_validate(
            {"idea": {}, "evidence": [{"evidence_id": "card-1#c0"}]}
        )
    )

    assert all(item.rubric_version.endswith("@v4") for item in response.scores)


def test_configured_backend_supports_nf4_on_cuda_and_null_quantization(
    monkeypatch,
    tmp_path,
):
    adapter_path = tmp_path / "run" / "adapter"
    adapter_path.mkdir(parents=True)
    (adapter_path / "adapter.bin").write_bytes(b"adapter")
    config_path = adapter_path.parent / "training_config.json"
    base_config = {
        "training_mode": "official",
        "base_model": model_backend.DEFAULT_MODEL,
        "base_model_commit": REVISION,
        "adapter_sha256": hash_directory_contents(adapter_path),
    }

    loaded = []

    def load_model(model_name, **kwargs):
        loaded.append((model_name, kwargs))
        return object(), object(), object()

    monkeypatch.setattr(
        "jobs.finetune.modeling.load_model_and_tokenizer",
        load_model,
        raising=False,
    )
    monkeypatch.setenv("SCORER_MODEL_BACKEND", "qlora")
    monkeypatch.setenv("SCORER_ADAPTER_PATH", str(adapter_path))

    # Case 1: NF4 with CUDA available -> passes quantization="bnb-nf4"
    config_path.write_text(
        json.dumps(
            {
                **base_config,
                "quantization": {
                    "type": "bitsandbytes-nf4",
                    "double_quant": True,
                    "compute_dtype": "float16",
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(model_backend, "_cuda_is_available", lambda: True)
    model_backend.load_configured_scorer()
    assert loaded[-1][1]["quantization"] == "bnb-nf4"

    # Case 2: NF4 without CUDA -> falls back cleanly without quantization="bnb-nf4"
    monkeypatch.setattr(model_backend, "_cuda_is_available", lambda: False)
    model_backend.load_configured_scorer()
    assert "quantization" not in loaded[-1][1]

    # Case 3: explicit quantization: null -> FP16/CPU mode
    config_path.write_text(
        json.dumps({**base_config, "quantization": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(model_backend, "_cuda_is_available", lambda: True)
    model_backend.load_configured_scorer()
    assert "quantization" not in loaded[-1][1]


def test_hosted_fallback_url_validation_and_env_loader(monkeypatch):
    assert (
        model_backend.validate_fallback_base_url("https://api.example.com/v1/")
        == "https://api.example.com/v1"
    )
    assert (
        model_backend.validate_fallback_base_url("http://localhost:11434/v1")
        == "http://localhost:11434/v1"
    )
    assert (
        model_backend.validate_fallback_base_url("http://127.0.0.1:8080/v1")
        == "http://127.0.0.1:8080/v1"
    )
    assert (
        model_backend.validate_fallback_base_url("http://[::1]:8080/v1")
        == "http://[::1]:8080/v1"
    )
    with pytest.raises(ValueError, match="HTTPS"):
        model_backend.validate_fallback_base_url("http://api.example.com/v1")

    monkeypatch.delenv("SCORER_FALLBACK_BASE_URL", raising=False)
    monkeypatch.delenv("SCORER_FALLBACK_MODEL", raising=False)
    assert model_backend.load_configured_fallback_scorer() is None

    monkeypatch.setenv("SCORER_FALLBACK_BASE_URL", "https://llm.example.com/v1")
    monkeypatch.setenv("SCORER_FALLBACK_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("SCORER_FALLBACK_API_KEY", "secret-token")
    monkeypatch.setenv("SCORER_FALLBACK_TIMEOUT_SECONDS", "12.5")
    fallback = model_backend.load_configured_fallback_scorer()
    assert fallback is not None
    assert fallback.model_name == "hosted-fallback:gpt-4o-mini"
    assert fallback.timeout_seconds == 12.5
    fallback.close()


def test_hosted_fallback_scorer_validates_payload_and_rejects_bad_outputs():
    payload = scorer.ScoringContext.model_validate(
        {
            "idea": {"title": "Campus planner", "problem": "Students miss deadlines."},
            "evidence": [
                {"evidence_id": "card-1#c0", "text": "Students struggle with schedules."},
            ],
        }
    )
    captured = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 4.0,
                                    "reason": "Evidence confirms student scheduling pain.",
                                    "evidence_ids": ["card-1#c0"],
                                }
                            )
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(ok_handler))
    fallback = model_backend.HostedFallbackScorer(
        base_url="https://llm.example.com/v1",
        model="gpt-4o-mini",
        api_key="test-key",
        client=client,
    )
    prediction = fallback.score(payload, "demand_pain")
    assert prediction == {
        "score": 4.0,
        "reason": "Evidence confirms student scheduling pain.",
        "evidence_ids": ["card-1#c0"],
    }
    assert captured["url"] == "https://llm.example.com/v1/chat/completions"
    assert captured["auth"] == "Bearer test-key"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["model"] == "gpt-4o-mini"
    assert "demand_pain v3" in captured["body"]["messages"][1]["content"]

    def fabricated_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 5.0,
                                    "reason": "Fabricated.",
                                    "evidence_ids": ["fake-card#c99"],
                                }
                            )
                        }
                    }
                ]
            },
        )

    bad_client = httpx.Client(transport=httpx.MockTransport(fabricated_handler))
    bad_fallback = model_backend.HostedFallbackScorer(
        base_url="http://localhost:11434/v1",
        model="qwen2.5",
        client=bad_client,
    )
    with pytest.raises(model_backend.ModelOutputError, match="unknown evidence IDs"):
        bad_fallback.score(payload, "demand_pain")

    def invalid_json_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "not json at all"}}]},
        )

    invalid_client = httpx.Client(transport=httpx.MockTransport(invalid_json_handler))
    invalid_fallback = model_backend.HostedFallbackScorer(
        base_url="http://localhost:11434/v1",
        model="qwen2.5",
        client=invalid_client,
    )
    with pytest.raises(model_backend.ModelOutputError, match="invalid output"):
        invalid_fallback.score(payload, "demand_pain")

    def http_error_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"error": "bad gateway"})

    err_client = httpx.Client(transport=httpx.MockTransport(http_error_handler))
    err_fallback = model_backend.HostedFallbackScorer(
        base_url="http://localhost:11434/v1",
        model="qwen2.5",
        client=err_client,
    )
    with pytest.raises(model_backend.ModelOutputError, match="request failed"):
        err_fallback.score(payload, "demand_pain")
