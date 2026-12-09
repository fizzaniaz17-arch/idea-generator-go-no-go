from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from jobs.finetune.modeling import (
    generate_prediction,
    hash_directory_contents,
    make_prompt,
    parse_prediction,
)

DEFAULT_MODEL = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"
DEFAULT_FALLBACK_TIMEOUT_SECONDS = 20.0
_LOCAL_HTTP_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class ModelOutputError(ValueError):
    pass


def _build_scoring_example(
    payload: Any,
    dimension: str,
    rubric_version: int,
) -> tuple[dict[str, Any], set[str]]:
    evidence = [
        {
            "evidence_id": item.evidence_id,
            "text": (item.text or "")[:240],
            "source_type": "retrieved",
        }
        for item in payload.evidence[:5]
    ]
    example = {
        "dimension": dimension,
        "rubric_version": f"{dimension}@v{rubric_version}",
        "idea_id": "runtime-idea",
        "idea": payload.idea.model_dump(exclude_none=True),
        "profile": payload.profile.model_dump(exclude_none=True),
        "evidence": evidence,
    }
    available_ids = {item["evidence_id"] for item in evidence}
    return example, available_ids


def _validate_prediction(
    raw_output: str,
    available_ids: set[str],
    *,
    source_label: str,
) -> dict[str, Any]:
    prediction = parse_prediction(raw_output)
    if prediction is None:
        raise ModelOutputError(f"{source_label} returned invalid output")
    if not set(prediction["evidence_ids"]).issubset(available_ids):
        raise ModelOutputError(f"{source_label} cited unknown evidence IDs")
    prediction["evidence_ids"] = list(dict.fromkeys(prediction["evidence_ids"]))
    return prediction


def _cuda_is_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def _resolve_adapter_quantization(config: dict[str, Any], *, device: str) -> str | None:
    quant_config = config.get("quantization")
    if quant_config is None:
        return None
    if not isinstance(quant_config, dict) or quant_config.get("type") != "bitsandbytes-nf4":
        raise RuntimeError("Adapter training config has unsupported quantization")
    if device != "cpu" and _cuda_is_available():
        return "bnb-nf4"
    return None


def validate_fallback_base_url(base_url: str) -> str:
    cleaned = base_url.strip()
    if not cleaned:
        raise ValueError("SCORER_FALLBACK_BASE_URL must not be empty")
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.casefold()
    hostname = (parsed.hostname or "").casefold()
    if not hostname:
        raise ValueError("SCORER_FALLBACK_BASE_URL must include a valid host")
    if scheme == "https":
        return cleaned.rstrip("/")
    if scheme == "http" and hostname in _LOCAL_HTTP_HOSTS:
        return cleaned.rstrip("/")
    raise ValueError(
        "SCORER_FALLBACK_BASE_URL must use HTTPS "
        "(HTTP is only permitted for localhost, 127.0.0.1, or ::1)"
    )


class QLoRAScorer:
    def __init__(
        self,
        model: Any,
        tokenizer: Any,
        device: Any,
        *,
        revision: str,
        rubric_versions: tuple[int, ...] = (3,),
    ) -> None:
        self.model = model
        self.tokenizer = tokenizer
        self.device = device
        self.revision = revision
        self.rubric_versions = rubric_versions
        self.model_name = f"tinyllama-qlora@{revision[:12]}"
        self._inference_lock = threading.Lock()

    def score(
        self,
        payload: Any,
        dimension: str,
        *,
        rubric_version: int = 3,
    ) -> dict[str, Any]:
        if rubric_version not in self.rubric_versions:
            raise ModelOutputError(
                f"Configured adapter does not support rubric version {rubric_version}"
            )
        example, available_ids = _build_scoring_example(payload, dimension, rubric_version)
        with self._inference_lock:
            raw_output, _ = generate_prediction(
                self.model,
                self.tokenizer,
                self.device,
                example,
                max_input_tokens=768,
                max_new_tokens=128,
            )
        return _validate_prediction(
            raw_output,
            available_ids,
            source_label="Fine-tuned scorer",
        )


class HostedFallbackScorer:
    """OpenAI-compatible hosted scorer fallback with strict evidence validation."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = DEFAULT_FALLBACK_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = validate_fallback_base_url(base_url)
        cleaned_model = model.strip()
        if not cleaned_model:
            raise ValueError("SCORER_FALLBACK_MODEL must not be empty")
        if timeout_seconds <= 0:
            raise ValueError("SCORER_FALLBACK_TIMEOUT_SECONDS must be positive")
        self.fallback_model = cleaned_model
        self.model_name = f"hosted-fallback:{cleaned_model}"
        self.api_key = api_key.strip() if api_key and api_key.strip() else None
        self.timeout_seconds = float(timeout_seconds)
        self.rubric_versions = (3, 4)
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=self.timeout_seconds)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _endpoint_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def score(
        self,
        payload: Any,
        dimension: str,
        *,
        rubric_version: int = 3,
    ) -> dict[str, Any]:
        if rubric_version not in self.rubric_versions:
            raise ModelOutputError(
                f"Hosted fallback does not support rubric version {rubric_version}"
            )
        example, available_ids = _build_scoring_example(payload, dimension, rubric_version)
        prompt = make_prompt(example)
        headers = {"Content-Type": "application/json"}
        if self.api_key is not None:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request_body = {
            "model": self.fallback_model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a deterministic rubric scorer. "
                        "Return only valid JSON with keys: score, reason, evidence_ids."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }
        try:
            response = self._client.post(
                self._endpoint_url(),
                json=request_body,
                headers=headers,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ModelOutputError(
                f"Hosted fallback request failed: {type(error).__name__}"
            ) from error

        try:
            raw_content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ModelOutputError("Hosted fallback returned malformed response payload") from error
        if not isinstance(raw_content, str) or not raw_content.strip():
            raise ModelOutputError("Hosted fallback returned empty completion content")

        return _validate_prediction(
            raw_content,
            available_ids,
            source_label="Hosted fallback",
        )


def load_configured_scorer() -> QLoRAScorer | None:
    backend = os.getenv("SCORER_MODEL_BACKEND", "heuristic").casefold()
    if backend == "heuristic":
        return None
    if backend != "qlora":
        raise RuntimeError("SCORER_MODEL_BACKEND must be heuristic or qlora")

    adapter_value = os.getenv("SCORER_ADAPTER_PATH")
    if not adapter_value:
        raise RuntimeError("SCORER_ADAPTER_PATH is required for the qlora backend")
    adapter_path = Path(adapter_value)
    if adapter_path.is_symlink() or not adapter_path.is_dir():
        raise RuntimeError("SCORER_ADAPTER_PATH must be an existing adapter directory")

    config_path = adapter_path.parent / "training_config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError("Adapter training_config.json is missing or invalid") from error
    if not isinstance(config, dict):
        raise RuntimeError("Adapter training_config.json must contain an object")
    if config.get("training_mode") != "official":
        raise RuntimeError("Only officially trained adapters can serve scoring requests")
    if config.get("base_model") != DEFAULT_MODEL:
        raise RuntimeError("Adapter base model does not match the supported scorer model")
    rubric_versions = config.get("rubric_versions", [3])
    if (
        not isinstance(rubric_versions, list)
        or not rubric_versions
        or any(
            isinstance(version, bool)
            or not isinstance(version, int)
            or version not in {3, 4}
            for version in rubric_versions
        )
    ):
        raise RuntimeError("Adapter training config has invalid rubric_versions")

    revision = config.get("base_model_commit")
    if not isinstance(revision, str) or len(revision) != 40:
        raise RuntimeError("Adapter training config must pin an immutable model revision")
    if hash_directory_contents(adapter_path) != config.get("adapter_sha256"):
        raise RuntimeError("Adapter files do not match their recorded SHA-256")

    device = os.getenv("SCORER_MODEL_DEVICE", "auto")
    quantization = _resolve_adapter_quantization(config, device=device)
    load_kwargs: dict[str, Any] = {
        "adapter_path": adapter_path,
        "device": device,
        "revision": revision,
    }
    if quantization is not None:
        load_kwargs["quantization"] = quantization

    try:
        from jobs.finetune.modeling import load_model_and_tokenizer

        model, tokenizer, loaded_device = load_model_and_tokenizer(
            DEFAULT_MODEL,
            **load_kwargs,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise RuntimeError("Unable to load the configured fine-tuned scorer") from error
    return QLoRAScorer(
        model,
        tokenizer,
        loaded_device,
        revision=revision,
        rubric_versions=tuple(sorted(set(rubric_versions))),
    )


def load_configured_fallback_scorer() -> HostedFallbackScorer | None:
    base_url = os.getenv("SCORER_FALLBACK_BASE_URL", "").strip()
    model = os.getenv("SCORER_FALLBACK_MODEL", "").strip()
    if not base_url and not model:
        return None
    if not base_url or not model:
        raise RuntimeError(
            "Both SCORER_FALLBACK_BASE_URL and SCORER_FALLBACK_MODEL "
            "must be set when hosted fallback is configured"
        )
    api_key = os.getenv("SCORER_FALLBACK_API_KEY", "").strip() or None
    timeout_raw = os.getenv(
        "SCORER_FALLBACK_TIMEOUT_SECONDS",
        str(DEFAULT_FALLBACK_TIMEOUT_SECONDS),
    ).strip()
    try:
        timeout_seconds = float(timeout_raw)
    except ValueError as error:
        raise RuntimeError("SCORER_FALLBACK_TIMEOUT_SECONDS must be a positive number") from error
    try:
        return HostedFallbackScorer(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
        )
    except ValueError as error:
        raise RuntimeError(str(error)) from error
