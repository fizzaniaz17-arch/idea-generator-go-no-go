import argparse
import hashlib
import json
import math
import os
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobs.finetune.modeling import (
    DIMENSIONS,
    PROJECT_ROOT,
    generate_prediction,
    hash_directory_contents,
    load_model_and_tokenizer,
    make_prompt,
    parse_prediction,
    resolve_workspace_path,
)
from jobs.finetune.prepare_dataset import (
    MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES,
    MINIMUM_TRAIN_EXAMPLES,
    load_examples,
)


@dataclass(frozen=True)
class _VerifiedAdapterProvenance:
    config: dict[str, Any]
    training_config_sha256: str


@dataclass(frozen=True)
class _EvaluationPaths:
    test_file: Path
    adapter_path: Path | None
    training_config_path: Path | None


@dataclass(frozen=True)
class _EvaluationHashes:
    test_data_sha256: str
    training_config_sha256: str | None


def _metrics(rows: list[dict[str, Any]], predictions: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [
        prediction["score"] - row["label"]["score"]
        for row, prediction in zip(rows, predictions, strict=True)
        if prediction.get("valid")
    ]
    valid_predictions = [prediction for prediction in predictions if prediction.get("valid")]
    citations = [
        evidence_id
        for prediction in valid_predictions
        for evidence_id in prediction["evidence_ids"]
    ]
    real_citations = sum(
        evidence_id in {
            item["evidence_id"]
            for item in row["evidence"]
        }
        for prediction, row in zip(predictions, rows, strict=True)
        if prediction.get("valid")
        for evidence_id in prediction["evidence_ids"]
    )
    latencies = [prediction["latency_seconds"] for prediction in predictions]
    per_dimension: dict[str, dict[str, Any]] = {}
    for dimension in sorted({row["dimension"] for row in rows}):
        indexes = [index for index, row in enumerate(rows) if row["dimension"] == dimension]
        dimension_rows = [rows[index] for index in indexes]
        dimension_predictions = [predictions[index] for index in indexes]
        dimension_errors = [
            item["score"] - row["label"]["score"]
            for row, item in zip(dimension_rows, dimension_predictions, strict=True)
            if item.get("valid")
        ]
        dimension_citations = [
            evidence_id
            for item in dimension_predictions
            if item.get("valid")
            for evidence_id in item["evidence_ids"]
        ]
        dimension_real_citations = sum(
            evidence_id
            in {source["evidence_id"] for source in row["evidence"]}
            for row, item in zip(dimension_rows, dimension_predictions, strict=True)
            if item.get("valid")
            for evidence_id in item["evidence_ids"]
        )
        per_dimension[dimension] = {
            "examples": len(dimension_rows),
            "valid_json_rate": (
                sum(item.get("valid", False) for item in dimension_predictions)
                / len(dimension_predictions)
            ),
            "mae": (
                statistics.fmean(abs(error) for error in dimension_errors)
                if dimension_errors
                else None
            ),
            "rmse": (
                math.sqrt(statistics.fmean(error * error for error in dimension_errors))
                if dimension_errors
                else None
            ),
            "within_one_point_rate": (
                sum(abs(error) <= 1 for error in dimension_errors) / len(dimension_errors)
                if dimension_errors
                else None
            ),
            "evidence_id_precision": (
                dimension_real_citations / len(dimension_citations)
                if dimension_citations
                else None
            ),
        }
    per_example_predictions = []
    for row, prediction in zip(rows, predictions, strict=True):
        reference_score = row["label"]["score"]
        predicted_score = prediction.get("score")
        valid = bool(prediction.get("valid", False))
        per_example_predictions.append(
            {
                "example_id": row["example_id"],
                "idea_id": row["idea_id"],
                "dimension": row["dimension"],
                "rubric_version": row["rubric_version"],
                "reference_score": reference_score,
                "predicted_score": predicted_score,
                "absolute_error": (
                    abs(predicted_score - reference_score) if valid else None
                ),
                "valid_json": valid,
                "reference_evidence_ids": row["label"]["evidence_ids"],
                "predicted_evidence_ids": prediction.get("evidence_ids", []),
                "reason": prediction.get("reason"),
                "raw_output": prediction.get("raw_output"),
                "latency_seconds": prediction["latency_seconds"],
            }
        )
    return {
        "examples": len(rows),
        "valid_json_rate": sum(item.get("valid", False) for item in predictions) / len(rows),
        "mae": statistics.fmean(abs(error) for error in errors) if errors else None,
        "rmse": math.sqrt(statistics.fmean(error * error for error in errors)) if errors else None,
        "within_one_point_rate": (
            sum(abs(error) <= 1 for error in errors) / len(errors) if errors else None
        ),
        "evidence_id_precision": real_citations / len(citations) if citations else None,
        "predicted_evidence_ids": len(citations),
        "mean_latency_seconds": statistics.fmean(latencies),
        "per_dimension": per_dimension,
        "per_example_predictions": per_example_predictions,
        "cost_per_score_usd": None,
    }


def _evaluate_one(
    rows: list[dict[str, Any]],
    *,
    base_model: str,
    adapter_path: Path | None,
    device: str,
    model_revision: str | None,
    max_new_tokens: int,
    quantization: str | None,
) -> dict[str, Any]:
    model, tokenizer, torch_device = load_model_and_tokenizer(
        base_model,
        adapter_path=adapter_path,
        device=device,
        revision=model_revision,
        quantization=quantization,
    )
    predictions: list[dict[str, Any]] = []
    for row in rows:
        raw, latency = generate_prediction(
            model,
            tokenizer,
            torch_device,
            row,
            max_new_tokens=max_new_tokens,
        )
        parsed = parse_prediction(raw)
        predictions.append(
            {
                "valid": parsed is not None,
                "score": parsed["score"] if parsed else None,
                "reason": parsed["reason"] if parsed else None,
                "evidence_ids": parsed["evidence_ids"] if parsed else [],
                "raw_output": raw,
                "latency_seconds": latency,
            }
        )
    results = _metrics(rows, predictions)
    del model
    if torch_device.type == "cuda":
        import torch

        torch.cuda.empty_cache()
    return results


def _verify_official_adapter_provenance(
    adapter_path: Path,
    training_config_path: Path,
    test_file: Path,
    *,
    base_model: str,
    model_revision: str | None,
    workspace_root: Path,
) -> _VerifiedAdapterProvenance:
    root = Path(workspace_root).resolve()
    training_config_path = training_config_path.resolve()
    try:
        training_config_path.relative_to(root)
    except ValueError as error:
        raise ValueError(
            "training_config_path must resolve inside the workspace root"
        ) from error
    config_bytes = training_config_path.read_bytes()
    config = json.loads(config_bytes)
    _validate_provenance_identity(config, base_model, model_revision)
    _verify_adapter_artifacts(
        config,
        adapter_path,
        training_config_path,
        workspace_root,
    )
    manifest, train_rows, test_rows = _load_provenance_splits(
        config,
        test_file,
        workspace_root,
    )
    train_ideas = _verify_split_rows(manifest, train_rows, test_rows)
    _verify_fit_validation_split(config, train_rows, train_ideas)
    return _VerifiedAdapterProvenance(
        config=config,
        training_config_sha256=hashlib.sha256(config_bytes).hexdigest(),
    )


def _validate_provenance_identity(
    config: Any,
    base_model: str,
    model_revision: str | None,
) -> None:
    if (
        not isinstance(config, dict)
        or config.get("schema_version") != 1
        or config.get("training_mode") != "official"
    ):
        raise ValueError("Adapter provenance is not from a complete official training run")
    if config.get("base_model") != base_model:
        raise ValueError("Adapter provenance base model does not match evaluation")
    if (
        not isinstance(model_revision, str)
        or len(model_revision) != 40
        or any(character not in "0123456789abcdef" for character in model_revision)
        or config.get("base_model_commit") != model_revision
        or config.get("requested_model_revision") != model_revision
    ):
        raise ValueError("Adapter provenance model revision does not match evaluation")
    source_commit = config.get("source_commit")
    if not isinstance(source_commit, str) or (
        len(source_commit) != 40
        or any(character not in "0123456789abcdef" for character in source_commit)
    ):
        raise ValueError("Adapter provenance must contain a full source commit SHA")


def _verify_adapter_artifacts(
    config: dict[str, Any],
    adapter_path: Path,
    training_config_path: Path,
    workspace_root: Path,
) -> None:
    expected_adapter_path = resolve_workspace_path(
        training_config_path.parent / str(config.get("adapter_path", "")),
        workspace_root=workspace_root,
        path_name="adapter_path",
    )
    if adapter_path != expected_adapter_path:
        raise ValueError("Adapter path does not match training provenance")
    if hash_directory_contents(adapter_path) != config.get("adapter_sha256"):
        raise ValueError("Adapter files do not match the recorded SHA-256")

    provenance_path = adapter_path / "training_provenance.json"
    provenance_bytes = provenance_path.read_bytes()
    if hashlib.sha256(provenance_bytes).hexdigest() != config.get(
        "training_provenance_sha256"
    ):
        raise ValueError("Adapter training provenance file hash does not match")
    provenance = json.loads(provenance_bytes)
    if not isinstance(provenance, dict) or provenance.get("schema_version") != 1:
        raise ValueError("Adapter training provenance must use schema version 1")
    for key in (
        "training_run_id",
        "training_mode",
        "source_commit",
        "source_diff_sha256",
        "source_worktree_dirty",
        "base_model",
        "requested_model_revision",
        "base_model_commit",
        "dataset_sha256",
        "training_data_sha256",
        "test_data_sha256",
        "training_manifest_sha256",
        "prepared_splits_sha256",
    ):
        if provenance.get(key) != config.get(key):
            raise ValueError(f"Adapter provenance field '{key}' does not match")
    source_patch_value = config.get("source_patch_file")
    if not isinstance(source_patch_value, str):
        raise ValueError("Adapter provenance must reference its source patch")
    source_patch = resolve_workspace_path(
        training_config_path.parent / source_patch_value,
        workspace_root=workspace_root,
        path_name="source_patch_file",
    )
    if hashlib.sha256(source_patch.read_bytes()).hexdigest() != config.get(
        "source_diff_sha256"
    ):
        raise ValueError("Training source patch does not match adapter provenance")


def _load_provenance_splits(
    config: dict[str, Any],
    test_file: Path,
    workspace_root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    training_data = config.get("training_data")
    dataset_file_value = config.get("dataset_file")
    if not isinstance(training_data, str) or not isinstance(dataset_file_value, str):
        raise ValueError("Adapter provenance must reference its dataset and train JSONL")
    train_file = resolve_workspace_path(
        training_data,
        workspace_root=workspace_root,
        path_name="training_data",
    )
    if train_file.name != "train.jsonl":
        raise ValueError("Adapter provenance must reference prepared train.jsonl")
    prepared_dir = train_file.parent
    manifest_path = resolve_workspace_path(
        prepared_dir / "manifest.json",
        workspace_root=workspace_root,
        path_name="training_manifest",
    )
    prepared_test_file = resolve_workspace_path(
        prepared_dir / "test.jsonl",
        workspace_root=workspace_root,
        path_name="test_file",
    )
    if test_file != prepared_test_file.resolve():
        raise ValueError("Evaluation must use the exact prepared test.jsonl")
    if hashlib.sha256(train_file.read_bytes()).hexdigest() != config.get(
        "training_data_sha256"
    ):
        raise ValueError("Training JSONL does not match adapter provenance")
    if hashlib.sha256(prepared_test_file.read_bytes()).hexdigest() != config.get(
        "test_data_sha256"
    ):
        raise ValueError("Held-out JSONL does not match adapter provenance")
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != config.get(
        "training_manifest_sha256"
    ):
        raise ValueError("Split manifest does not match adapter provenance")
    if hashlib.sha256(
        train_file.read_bytes() + b"\0" + prepared_test_file.read_bytes()
    ).hexdigest() != config.get("prepared_splits_sha256"):
        raise ValueError("Prepared train/test files do not match dataset provenance")
    dataset_file = resolve_workspace_path(
        dataset_file_value,
        workspace_root=workspace_root,
        path_name="dataset_file",
    )
    if hashlib.sha256(dataset_file.read_bytes()).hexdigest() != config.get(
        "dataset_sha256"
    ):
        raise ValueError("Source dataset does not match adapter provenance")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Prepared split manifest must be a JSON object")
    if manifest.get("provisional") is True:
        raise ValueError("Provisional adapters cannot be used for official evaluation")
    train_rows = load_examples(train_file)
    test_rows = load_examples(prepared_test_file)
    return manifest, train_rows, test_rows


def _verify_split_rows(
    manifest: dict[str, Any],
    train_rows: list[dict[str, Any]],
    test_rows: list[dict[str, Any]],
) -> set[str]:
    train_ideas = {row["idea_id"] for row in train_rows}
    test_ideas = {row["idea_id"] for row in test_rows}
    for split_name, split_rows in (("training", train_rows), ("held-out", test_rows)):
        dimensions_by_idea: dict[str, set[str]] = {}
        for row in split_rows:
            dimensions_by_idea.setdefault(row["idea_id"], set()).add(row["dimension"])
        if any(dimensions != set(DIMENSIONS) for dimensions in dimensions_by_idea.values()):
            raise ValueError(f"Every {split_name} idea must contain all six dimensions")
    reviewed_test = sum(row["human_checked"] is True for row in test_rows)
    if len(train_rows) < MINIMUM_TRAIN_EXAMPLES:
        raise ValueError("Adapter training data is below the 300-record minimum")
    if reviewed_test < MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES:
        raise ValueError("Adapter held-out data is below the 60-reviewed-record minimum")
    if any(row["human_checked"] for row in train_rows):
        raise ValueError("Official training JSONL contains human-reviewed test labels")
    if train_ideas.intersection(test_ideas):
        raise ValueError("Training and held-out idea IDs overlap")
    if train_ideas != set(manifest.get("train_idea_ids", [])):
        raise ValueError("Training idea IDs do not match the split manifest")
    if test_ideas != set(manifest.get("test_idea_ids", [])):
        raise ValueError("Held-out idea IDs do not match the split manifest")
    if manifest.get("train_examples") != len(train_rows):
        raise ValueError("Training row count does not match the split manifest")
    if manifest.get("test_examples") != len(test_rows):
        raise ValueError("Held-out row count does not match the split manifest")
    if manifest.get("human_checked_test_examples") != reviewed_test:
        raise ValueError("Reviewed held-out count does not match the split manifest")
    return train_ideas


def _verify_fit_validation_split(
    config: dict[str, Any],
    train_rows: list[dict[str, Any]],
    train_ideas: set[str],
) -> None:
    fit_idea_ids = config.get("fit_idea_ids")
    validation_idea_ids = config.get("validation_idea_ids")
    if (
        not isinstance(fit_idea_ids, list)
        or not all(isinstance(idea_id, str) for idea_id in fit_idea_ids)
        or not isinstance(validation_idea_ids, list)
        or not all(isinstance(idea_id, str) for idea_id in validation_idea_ids)
    ):
        raise ValueError("Adapter provenance has invalid training idea IDs")
    fit_ideas = set(fit_idea_ids)
    validation_ideas = set(validation_idea_ids)
    fit_examples = config.get("fit_examples")
    validation_examples = config.get("validation_examples")
    minimum_fit_examples = config.get("minimum_fit_examples")
    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for value in (fit_examples, validation_examples, minimum_fit_examples)
    ):
        raise ValueError("Adapter provenance has invalid training split counts")
    if (
        config.get("train_examples_before_validation_split") != len(train_rows)
        or fit_examples < MINIMUM_TRAIN_EXAMPLES
        or minimum_fit_examples < MINIMUM_TRAIN_EXAMPLES
        or fit_examples + validation_examples != len(train_rows)
        or fit_ideas.intersection(validation_ideas)
        or fit_ideas.union(validation_ideas) != train_ideas
    ):
        raise ValueError("Training fit/validation split does not meet the official minimum")


def _resolve_evaluation_paths(
    test_file: Path,
    adapter_path: Path | None,
    training_config_path: Path | None,
    output_file: Path,
    minimum_human_checked: int,
    workspace_root: Path,
) -> tuple[Path, Path | None, Path | None, Path]:
    if minimum_human_checked < MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES:
        raise ValueError(
            "minimum_human_checked must be at least "
            f"{MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES}"
        )

    test_file = resolve_workspace_path(
        test_file,
        workspace_root=workspace_root,
        path_name="test_file",
    )
    output_file = resolve_workspace_path(
        output_file,
        workspace_root=workspace_root,
        path_name="output_file",
    )
    if adapter_path is not None:
        adapter_path = resolve_workspace_path(
            adapter_path,
            workspace_root=workspace_root,
            path_name="adapter_path",
        )
    if training_config_path is None and adapter_path is not None:
        raise ValueError("Adapter evaluation requires its training_config.json")
    if training_config_path is not None and adapter_path is None:
        raise ValueError("A training config is only valid when evaluating an adapter")
    if training_config_path is not None:
        training_config_path = resolve_workspace_path(
            training_config_path,
            workspace_root=workspace_root,
            path_name="training_config_path",
        )
    return test_file, adapter_path, training_config_path, output_file


def _load_reviewed_rows(
    test_file: Path,
    minimum_human_checked: int,
) -> tuple[list[dict[str, Any]], int]:
    examples = load_examples(test_file)
    rows = [example for example in examples if example["human_checked"]]
    if {row["dimension"] for row in rows} != set(DIMENSIONS):
        raise ValueError("Human-checked test split must contain all six rubric dimensions")
    if not rows:
        raise ValueError("Evaluation test split has no human-checked examples")
    if len(rows) < minimum_human_checked:
        raise ValueError(
            f"Test split has {len(rows)} human-checked examples; "
            f"at least {minimum_human_checked} are required"
        )
    return rows, len(examples)


def _verified_quantization(
    adapter_path: Path | None,
    training_config_path: Path | None,
    test_file: Path,
    *,
    base_model: str,
    model_revision: str | None,
    workspace_root: Path,
) -> tuple[_VerifiedAdapterProvenance | None, str | None]:
    if adapter_path is None or training_config_path is None:
        return None, None
    training_config = _verify_official_adapter_provenance(
        adapter_path,
        training_config_path,
        test_file,
        base_model=base_model,
        model_revision=model_revision,
        workspace_root=workspace_root,
    )
    quantization_config = training_config.config.get("quantization")
    if quantization_config is None:
        return training_config, None
    if (
        not isinstance(quantization_config, dict)
        or quantization_config.get("type") != "bitsandbytes-nf4"
        or quantization_config.get("double_quant") is not True
        or quantization_config.get("compute_dtype") != "float16"
    ):
        raise ValueError("Unsupported or mismatched adapter quantization metadata")
    return training_config, "bnb-nf4"


def _compare_results(
    left_results: dict[str, Any] | None,
    right_results: dict[str, Any] | None,
    *,
    left_name: str = "base",
    right_name: str = "finetuned",
) -> dict[str, Any] | None:
    if left_results is None or right_results is None:
        return None

    def delta(metric: str) -> float | None:
        left_value = left_results[metric]
        right_value = right_results[metric]
        if left_value is None or right_value is None:
            return None
        return right_value - left_value

    return {
        f"mae_delta_{right_name}_minus_{left_name}": delta("mae"),
        f"rmse_delta_{right_name}_minus_{left_name}": delta("rmse"),
        f"valid_json_rate_delta_{right_name}_minus_{left_name}": delta(
            "valid_json_rate"
        ),
        f"evidence_id_precision_delta_{right_name}_minus_{left_name}": delta(
            "evidence_id_precision"
        ),
    }


def _find_non_improvement_examples(
    base_results: dict[str, Any],
    finetuned_results: dict[str, Any] | None,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    if finetuned_results is None:
        return []
    base_rows = base_results.get("per_example_predictions") or []
    ft_rows = finetuned_results.get("per_example_predictions") or []
    cases: list[dict[str, Any]] = []
    for base_item, ft_item in zip(base_rows, ft_rows, strict=True):
        ft_valid = bool(ft_item.get("valid_json"))
        base_valid = bool(base_item.get("valid_json"))
        ft_err = ft_item.get("absolute_error")
        base_err = base_item.get("absolute_error")
        reason: str | None = None
        if not ft_valid:
            reason = (
                "Fine-tuned model failed to emit valid JSON output"
                if not base_valid
                else "Fine-tuned output was invalid JSON while base output was valid"
            )
        elif base_valid and ft_err is not None and base_err is not None:
            if ft_err > base_err:
                reason = (
                    f"Fine-tuned absolute error ({ft_err:.2f}) exceeded base ({base_err:.2f})"
                )
            elif ft_err == base_err and ft_err > 0:
                reason = (
                    f"Fine-tuned error ({ft_err:.2f}) did not improve over base ({base_err:.2f})"
                )
        if reason is not None:
            cases.append(
                {
                    "example_id": ft_item["example_id"],
                    "idea_id": ft_item["idea_id"],
                    "dimension": ft_item["dimension"],
                    "gold_score": ft_item["reference_score"],
                    "base_prediction": {
                        "valid_json": base_valid,
                        "score": base_item.get("predicted_score"),
                        "absolute_error": base_err,
                        "raw_output": base_item.get("raw_output"),
                    },
                    "finetuned_prediction": {
                        "valid_json": ft_valid,
                        "score": ft_item.get("predicted_score"),
                        "absolute_error": ft_err,
                        "raw_output": ft_item.get("raw_output"),
                    },
                    "failure_reason": reason,
                }
            )
            if len(cases) >= limit:
                break
    return cases


def _hosted_model_config_from_environment() -> dict[str, str] | None:
    values = {
        "base_url": os.environ.get("HOSTED_MODEL_API_BASE_URL", "").strip(),
        "api_key": os.environ.get("HOSTED_MODEL_API_KEY", "").strip(),
        "model": os.environ.get("HOSTED_MODEL_NAME", "").strip(),
    }
    configured = {name for name, value in values.items() if value}
    if not configured:
        return None
    missing = sorted(set(values) - configured)
    if missing:
        variable_names = {
            "base_url": "HOSTED_MODEL_API_BASE_URL",
            "api_key": "HOSTED_MODEL_API_KEY",
            "model": "HOSTED_MODEL_NAME",
        }
        raise ValueError(
            "Hosted model configuration is incomplete; set "
            + ", ".join(variable_names[name] for name in missing)
        )
    parsed_url = urlsplit(values["base_url"])
    if (
        not parsed_url.hostname
        or parsed_url.username
        or parsed_url.password
        or parsed_url.query
        or parsed_url.fragment
        or (
            parsed_url.scheme != "https"
            and parsed_url.hostname not in {"localhost", "127.0.0.1", "::1"}
        )
        or parsed_url.scheme not in {"http", "https"}
    ):
        raise ValueError(
            "HOSTED_MODEL_API_BASE_URL must use HTTPS, or HTTP on loopback, "
            "without embedded credentials, query, or fragment"
        )
    values["base_url"] = values["base_url"].rstrip("/")
    return values


def _hosted_prediction(
    client: httpx.Client,
    row: dict[str, Any],
    *,
    base_url: str,
    api_key: str,
    model: str,
    max_new_tokens: int,
) -> tuple[str, float]:
    started = time.perf_counter()
    response = client.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": make_prompt(row)}],
            "temperature": 0,
            "max_tokens": max_new_tokens,
        },
    )
    response.raise_for_status()
    payload = response.json()
    try:
        raw_output = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(
            "Hosted model response must contain choices[0].message.content"
        ) from error
    if not isinstance(raw_output, str):
        raise ValueError("Hosted model response content must be a string")
    return raw_output, time.perf_counter() - started


def _evaluate_hosted(
    rows: list[dict[str, Any]],
    *,
    config: dict[str, str],
    max_new_tokens: int,
) -> dict[str, Any]:
    predictions: list[dict[str, Any]] = []
    with httpx.Client(timeout=60.0) as client:
        for row in rows:
            raw, latency = _hosted_prediction(
                client,
                row,
                base_url=config["base_url"],
                api_key=config["api_key"],
                model=config["model"],
                max_new_tokens=max_new_tokens,
            )
            parsed = parse_prediction(raw)
            predictions.append(
                {
                    "valid": parsed is not None,
                    "score": parsed["score"] if parsed else None,
                    "reason": parsed["reason"] if parsed else None,
                    "evidence_ids": parsed["evidence_ids"] if parsed else [],
                    "raw_output": raw,
                    "latency_seconds": latency,
                }
            )
    return _metrics(rows, predictions)


def _build_evaluation_report(
    paths: _EvaluationPaths,
    example_count: int,
    rows: list[dict[str, Any]],
    base_model: str,
    model_revision: str | None,
    base_results: dict[str, Any],
    training_config: dict[str, Any] | None,
    quantization: str | None,
    finetuned_results: dict[str, Any] | None,
    comparison: dict[str, Any] | None,
    hosted_model: str | None,
    hosted_api_base_url: str | None,
    hosted_results: dict[str, Any] | None,
    hosted_comparison: dict[str, Any] | None,
    finetuned_vs_hosted: dict[str, Any] | None,
    non_improvement_examples: list[dict[str, Any]],
    hashes: _EvaluationHashes,
    started: float,
) -> dict[str, Any]:
    return {
        "test_file": str(paths.test_file),
        "test_rows_total": example_count,
        "test_examples": len(rows),
        "all_human_checked": True,
        "unchecked_test_rows_excluded": example_count - len(rows),
        "base_model": base_model,
        "base_model_revision": model_revision,
        "test_data_sha256": hashes.test_data_sha256,
        "base_model_results": base_results,
        "adapter_path": str(paths.adapter_path) if paths.adapter_path else None,
        "training_config_path": (
            str(paths.training_config_path) if paths.training_config_path else None
        ),
        "training_config_sha256": hashes.training_config_sha256,
        "adapter_sha256": (
            training_config.get("adapter_sha256") if training_config else None
        ),
        "quantization": quantization,
        "finetuned_model_results": finetuned_results,
        "comparison": comparison,
        "non_improvement_examples": non_improvement_examples,
        "hosted_model": hosted_model,
        "hosted_api_base_url": hosted_api_base_url,
        "hosted_model_status": (
            "completed" if hosted_results is not None else "not_configured"
        ),
        "hosted_model_results": hosted_results,
        "hosted_comparison": hosted_comparison,
        "finetuned_vs_hosted": finetuned_vs_hosted,
        "elapsed_seconds": time.perf_counter() - started,
        "limitations": [
            "Results apply only to the human-checked examples in this held-out test split.",
            (
                "Hosted model comparison was not run; configure the documented "
                "OpenAI-compatible endpoint to include it."
                if hosted_results is None
                else "Hosted provider cost is not estimated; cost_per_score_usd is null."
            ),
            "Local open-model inference cost is not estimated; cost_per_score_usd is null.",
        ],
    }


def evaluate(
    test_file: Path,
    *,
    base_model: str,
    model_revision: str | None,
    adapter_path: Path | None,
    training_config_path: Path | None = None,
    output_file: Path,
    device: str,
    minimum_human_checked: int,
    max_new_tokens: int,
    workspace_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    test_file, adapter_path, training_config_path, output_file = _resolve_evaluation_paths(
        test_file,
        adapter_path,
        training_config_path,
        output_file,
        minimum_human_checked,
        workspace_root,
    )
    root = Path(workspace_root).resolve()
    test_file = test_file.resolve()
    output_file = output_file.resolve()
    try:
        test_file.relative_to(root)
    except ValueError as error:
        raise ValueError("test_file must resolve inside the workspace root") from error
    try:
        output_file.relative_to(root)
    except ValueError as error:
        raise ValueError("output_file must resolve inside the workspace root") from error
    if adapter_path is not None:
        adapter_path = adapter_path.resolve()
        try:
            adapter_path.relative_to(root)
        except ValueError as error:
            raise ValueError(
                "adapter_path must resolve inside the workspace root"
            ) from error
    if training_config_path is not None:
        training_config_path = training_config_path.resolve()
        try:
            training_config_path.relative_to(root)
        except ValueError as error:
            raise ValueError(
                "training_config_path must resolve inside the workspace root"
            ) from error
    rows, example_count = _load_reviewed_rows(test_file, minimum_human_checked)
    hosted_config = _hosted_model_config_from_environment()
    verified_adapter, quantization = _verified_quantization(
        adapter_path,
        training_config_path,
        test_file,
        base_model=base_model,
        model_revision=model_revision,
        workspace_root=Path(workspace_root),
    )
    training_config = verified_adapter.config if verified_adapter else None
    started = time.perf_counter()
    test_data_sha256 = hashlib.sha256(test_file.read_bytes()).hexdigest()
    training_config_sha256 = (
        verified_adapter.training_config_sha256 if verified_adapter else None
    )
    base_results = _evaluate_one(
        rows,
        base_model=base_model,
        adapter_path=None,
        device=device,
        model_revision=model_revision,
        max_new_tokens=max_new_tokens,
        quantization=quantization,
    )
    finetuned_results = (
        _evaluate_one(
            rows,
            base_model=base_model,
            adapter_path=adapter_path,
            device=device,
            model_revision=model_revision,
            max_new_tokens=max_new_tokens,
            quantization=quantization,
        )
        if adapter_path is not None
        else None
    )
    comparison = _compare_results(base_results, finetuned_results)
    non_improvement_examples = _find_non_improvement_examples(
        base_results,
        finetuned_results,
    )
    hosted_results = (
        _evaluate_hosted(
            rows,
            config=hosted_config,
            max_new_tokens=max_new_tokens,
        )
        if hosted_config is not None
        else None
    )
    hosted_comparison = _compare_results(
        base_results,
        hosted_results,
        right_name="hosted",
    )
    finetuned_vs_hosted = _compare_results(
        finetuned_results,
        hosted_results,
        left_name="finetuned",
        right_name="hosted",
    )
    report = _build_evaluation_report(
        _EvaluationPaths(
            test_file=test_file,
            adapter_path=adapter_path,
            training_config_path=training_config_path,
        ),
        example_count,
        rows,
        base_model,
        model_revision,
        base_results,
        training_config,
        quantization,
        finetuned_results,
        comparison,
        hosted_config["model"] if hosted_config else None,
        hosted_config["base_url"] if hosted_config else None,
        hosted_results,
        hosted_comparison,
        finetuned_vs_hosted,
        non_improvement_examples,
        _EvaluationHashes(
            test_data_sha256=test_data_sha256,
            training_config_sha256=training_config_sha256,
        ),
        started,
    )
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare a base scorer with an optional LoRA adapter on held-out reviewed examples."
    )
    parser.add_argument("--test-file", type=Path, default=PROJECT_ROOT / "jobs/finetune/prepared/test.jsonl")
    parser.add_argument("--base-model", default="TinyLlama/TinyLlama-1.1B-Chat-v1.0")
    parser.add_argument("--model-revision")
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--training-config", type=Path)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "jobs/finetune/evidence/evaluation.json")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--minimum-human-checked", type=int, default=60)
    parser.add_argument("--max-new-tokens", type=int, default=128)
    arguments = parser.parse_args()
    if (
        arguments.minimum_human_checked < MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES
        or arguments.max_new_tokens < 1
    ):
        parser.error(
            "minimum-human-checked must be at least "
            f"{MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES} and max-new-tokens must be positive"
        )
    try:
        report = evaluate(
            arguments.test_file,
            base_model=arguments.base_model,
            model_revision=arguments.model_revision,
            adapter_path=arguments.adapter,
            training_config_path=arguments.training_config,
            output_file=arguments.output,
            device=arguments.device,
            minimum_human_checked=arguments.minimum_human_checked,
            max_new_tokens=arguments.max_new_tokens,
        )
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
