from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import (
    generate_prediction,
    hash_directory_contents,
    parse_prediction,
)

DEFAULT_MODEL = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"


class ModelOutputError(ValueError):
    pass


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
        with self._inference_lock:
            raw_output, _ = generate_prediction(
                self.model,
                self.tokenizer,
                self.device,
                example,
                max_input_tokens=768,
                max_new_tokens=128,
            )
        prediction = parse_prediction(raw_output)
        if prediction is None:
            raise ModelOutputError("Fine-tuned scorer returned invalid output")

        available_ids = {item["evidence_id"] for item in evidence}
        if not set(prediction["evidence_ids"]).issubset(available_ids):
            raise ModelOutputError("Fine-tuned scorer cited unknown evidence IDs")
        prediction["evidence_ids"] = list(dict.fromkeys(prediction["evidence_ids"]))
        return prediction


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

    try:
        from jobs.finetune.modeling import load_model_and_tokenizer

        model, tokenizer, device = load_model_and_tokenizer(
            DEFAULT_MODEL,
            adapter_path=adapter_path,
            device=os.getenv("SCORER_MODEL_DEVICE", "auto"),
            revision=revision,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise RuntimeError("Unable to load the configured fine-tuned scorer") from error
    return QLoRAScorer(
        model,
        tokenizer,
        device,
        revision=revision,
        rubric_versions=tuple(sorted(set(rubric_versions))),
    )
