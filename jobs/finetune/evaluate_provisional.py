import argparse
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from jobs.finetune.evaluate import _metrics
from jobs.finetune.modeling import (
    DIMENSIONS,
    PROJECT_ROOT,
    generate_prediction,
    load_model_and_tokenizer,
    parse_prediction,
    hash_directory_contents,
    resolve_workspace_path,
)
from jobs.finetune.prepare_dataset import (
    MINIMUM_TRAIN_EXAMPLES,
    load_examples,
)

DEFAULT_DATASET = PROJECT_ROOT / "eval" / "scorer-labelled-set.jsonl"
DEFAULT_MANIFEST = (
    PROJECT_ROOT / "jobs" / "finetune" / "prepared" / "provisional" / "manifest.json"
)
DEFAULT_AUDIT = (
    PROJECT_ROOT
    / "jobs"
    / "finetune"
    / "evidence"
    / "ai-review-test-f99c942-2026-12-06.json"
)
DEFAULT_BASE_MODEL = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"
_REQUIRED_TRAINING_PROVENANCE_FIELDS = (
    "schema_version",
    "training_run_id",
    "base_model",
    "requested_model_revision",
    "base_model_commit",
    "training_data_sha256",
    "training_manifest_sha256",
    "train_examples_before_validation_split",
    "minimum_fit_examples",
    "fit_examples",
    "validation_examples",
    "fit_idea_ids",
    "validation_idea_ids",
    "seed",
    "validation_fraction_by_idea",
    "device",
    "gpu_name",
    "torch_version",
    "torch_cuda_version",
    "epochs",
    "learning_rate",
    "batch_size",
    "gradient_accumulation_steps",
    "max_length",
    "max_target_tokens",
    "gradient_checkpointing",
    "lora_rank",
    "lora_alpha",
    "lora_dropout",
)


def _read_json(
    path: Path,
    *,
    workspace_root: Path = PROJECT_ROOT,
    path_name: str = "json_path",
) -> dict[str, Any]:
    root = Path(workspace_root).resolve()
    supplied = Path(path)
    resolved = (root / supplied).resolve() if not supplied.is_absolute() else supplied.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{path_name} must resolve inside the workspace root")
    return json.loads(resolved.read_text(encoding="utf-8"))


def _prepare_evaluation_rows(
    dataset_path: Path,
    manifest_path: Path,
    audit_path: Path,
    *,
    workspace_root: Path = PROJECT_ROOT,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    dataset_path = resolve_workspace_path(
        dataset_path,
        workspace_root=workspace_root,
        path_name="dataset_path",
    )
    manifest_path = resolve_workspace_path(
        manifest_path,
        workspace_root=workspace_root,
        path_name="manifest_path",
    )
    audit_path = resolve_workspace_path(
        audit_path,
        workspace_root=workspace_root,
        path_name="audit_path",
    )
    examples = load_examples(dataset_path)
    dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    manifest = _read_json(
        manifest_path,
        workspace_root=workspace_root,
        path_name="manifest_path",
    )
    audit = _read_json(
        audit_path,
        workspace_root=workspace_root,
        path_name="audit_path",
    )
    if not manifest.get("provisional") or manifest.get("evaluation_ready") is not False:
        raise ValueError("Evaluation requires a provisional, non-official split manifest")
    if manifest.get("source_sha256") != dataset_hash:
        raise ValueError("Provisional split manifest does not match the dataset SHA-256")
    if audit.get("review_type") != "AI-authored annotation audit; not human review":
        raise ValueError("AI review audit provenance is missing or invalid")
    if audit.get("source", {}).get("corrected_jsonl_sha256") != dataset_hash:
        raise ValueError("AI review audit does not match the dataset SHA-256")
    if any(row["human_checked"] for row in examples):
        raise ValueError("Provisional evaluation requires the current unchecked dataset")
    if {row["scenario_type"] for row in examples} != {"synthetic_student_scenario"}:
        raise ValueError("Provisional evaluation only accepts synthetic student scenarios")

    train_rows = [row for row in examples if row["suggested_split"] == "train"]
    test_rows = [row for row in examples if row["suggested_split"] == "test"]
    train_ideas = {row["idea_id"] for row in train_rows}
    test_ideas = {row["idea_id"] for row in test_rows}
    if not train_ideas.isdisjoint(test_ideas):
        raise ValueError("Training and test idea IDs overlap")
    if train_ideas != set(manifest.get("train_idea_ids", [])):
        raise ValueError("Training idea IDs do not match the provisional manifest")
    if test_ideas != set(manifest.get("test_idea_ids", [])):
        raise ValueError("Test idea IDs do not match the provisional manifest")
    if len(train_rows) != manifest.get("train_examples"):
        raise ValueError("Training row count does not match the provisional manifest")
    if len(test_rows) != manifest.get("test_examples"):
        raise ValueError("Test row count does not match the provisional manifest")
    if len(test_rows) != audit.get("review", {}).get("held_out_examples_examined"):
        raise ValueError("AI review audit does not cover every held-out example")
    if {row["dimension"] for row in test_rows} != set(DIMENSIONS):
        raise ValueError("Held-out test rows must include all six v3 dimensions")

    original_rows = [dict(row, label=dict(row["label"])) for row in test_rows]
    correction_map = {}
    for correction in audit.get("corrections", []):
        if correction.get("split") == "test":
            example_id = correction["example_id"]
            if example_id in correction_map:
                raise ValueError(f"Duplicate AI review correction for {example_id}")
            correction_map[example_id] = correction
    current_by_id = {row["example_id"]: row for row in test_rows}
    if not set(correction_map).issubset(current_by_id):
        raise ValueError("AI review correction references a non-test example")

    for row in original_rows:
        correction = correction_map.get(row["example_id"])
        if correction is None:
            continue
        current = current_by_id[row["example_id"]]
        if current["label"]["score"] != correction.get("score_after"):
            raise ValueError(f"AI-reviewed score mismatch for {row['example_id']}")
        if row["label"]["score"] != correction.get("score_after"):
            raise ValueError(f"Dataset score mismatch for {row['example_id']}")
        row["label"]["score"] = correction["score_before"]
    return original_rows, test_rows, manifest, audit


def _predict(
    rows: list[dict[str, Any]],
    *,
    base_model: str,
    model_revision: str | None,
    adapter_path: Path | None,
    device: str,
    max_new_tokens: int,
) -> list[dict[str, Any]]:
    import torch

    model, tokenizer, torch_device = load_model_and_tokenizer(
        base_model,
        adapter_path=adapter_path,
        device=device,
        revision=model_revision,
    )
    predictions: list[dict[str, Any]] = []
    try:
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
                    "example_id": row["example_id"],
                    "valid_json": parsed is not None,
                    "score": parsed["score"] if parsed else None,
                    "reason": parsed["reason"] if parsed else None,
                    "evidence_ids": parsed["evidence_ids"] if parsed else [],
                    "raw_output": raw,
                    "latency_seconds": latency,
                }
            )
    finally:
        del model
        if torch_device.type == "cuda":
            torch.cuda.empty_cache()
    return predictions


def _model_metrics(
    original_rows: list[dict[str, Any]],
    audited_rows: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
) -> dict[str, Any]:
    normalized_predictions = [
        {
            "valid": row["valid_json"],
            "score": row["score"],
            "evidence_ids": row["evidence_ids"],
            "latency_seconds": row["latency_seconds"],
        }
        for row in predictions
    ]
    return {
        "original_synthetic_labels": _metrics(original_rows, normalized_predictions),
        "AI_reviewed_synthetic_labels": _metrics(audited_rows, normalized_predictions),
    }


def _metric_deltas(
    base: dict[str, Any],
    finetuned: dict[str, Any],
) -> dict[str, float | None]:
    metrics = (
        "mae",
        "rmse",
        "within_one_point_rate",
        "valid_json_rate",
        "evidence_id_precision",
    )
    deltas: dict[str, float | None] = {}
    for name in metrics:
        baseline = base.get(name)
        candidate = finetuned.get(name)
        deltas[f"{name}_delta_finetuned_minus_base"] = (
            candidate - baseline
            if isinstance(candidate, (int, float))
            and isinstance(baseline, (int, float))
            else None
        )
    return deltas


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _verify_configured_adapter_path(
    config: dict[str, Any],
    training_config_path: Path,
    adapter_path: Path,
    workspace_root: Path,
) -> None:
    run_id = config.get("training_run_id")
    if not isinstance(run_id, str) or re.fullmatch(r"[0-9a-f]{32}", run_id) is None:
        raise ValueError("Training config has a missing or invalid training_run_id")
    recorded_path = config.get("adapter_path")
    if not isinstance(recorded_path, str) or not recorded_path:
        raise ValueError("Training config is missing adapter_path")
    relative_path = Path(recorded_path)
    if relative_path.is_absolute():
        raise ValueError("Training config adapter_path must be relative")
    configured_path = resolve_workspace_path(
        training_config_path.parent / relative_path,
        workspace_root=workspace_root,
        path_name="configured_adapter_path",
    )
    if configured_path != adapter_path:
        raise ValueError("Supplied adapter path does not match training config adapter path")


def _verify_training_provenance(
    config: dict[str, Any],
    adapter_path: Path,
    workspace_root: Path,
) -> None:
    provenance_path = adapter_path / "training_provenance.json"
    if not provenance_path.is_file():
        raise ValueError("Adapter is missing training_provenance.json")
    provenance = _read_json(
        provenance_path,
        workspace_root=workspace_root,
        path_name="adapter_provenance_path",
    )
    if any(field not in provenance for field in _REQUIRED_TRAINING_PROVENANCE_FIELDS):
        raise ValueError("Adapter training provenance is incomplete")
    if provenance.get("schema_version") != 1:
        raise ValueError("Adapter training provenance has an unsupported schema version")
    provenance_hash = config.get("training_provenance_sha256")
    if (
        not _is_sha256(provenance_hash)
        or hashlib.sha256(provenance_path.read_bytes()).hexdigest() != provenance_hash
    ):
        raise ValueError("Adapter training provenance hash does not match config")
    if any(config.get(field) != value for field, value in provenance.items()):
        raise ValueError("Adapter training provenance does not match training config")


def _verify_training_data_hashes(
    config: dict[str, Any],
    train_file: Path,
    manifest_path: Path,
) -> None:
    train_hash = hashlib.sha256(train_file.read_bytes()).hexdigest()
    if config.get("training_data_sha256") != train_hash:
        raise ValueError("Training config does not match the provisional train file")
    manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    if config.get("training_manifest_sha256") != manifest_hash:
        raise ValueError("Training config does not match the provisional manifest hash")


def _verify_training_rows(
    train_file: Path,
    manifest: dict[str, Any],
) -> tuple[list[dict[str, Any]], set[str], set[str]]:
    training_examples = load_examples(train_file)
    if len(training_examples) != manifest.get("train_examples"):
        raise ValueError("Training data row count does not match the split manifest")
    train_ideas = set(manifest.get("train_idea_ids", []))
    test_ideas = set(manifest.get("test_idea_ids", []))
    if not train_ideas or not test_ideas or train_ideas.intersection(test_ideas):
        raise ValueError("Split manifest has invalid or overlapping idea IDs")
    dimensions_by_idea: dict[str, list[str]] = {}
    for row in training_examples:
        dimensions_by_idea.setdefault(row["idea_id"], []).append(row["dimension"])
        if row.get("suggested_split") != "train":
            raise ValueError("Training data contains a non-training suggested split")
        if row["human_checked"]:
            raise ValueError("Provisional training data contains human-checked rows")
    if set(dimensions_by_idea) != train_ideas:
        raise ValueError("Training data idea IDs do not match the split manifest")
    if any(
        len(dimensions) != len(DIMENSIONS) or set(dimensions) != set(DIMENSIONS)
        for dimensions in dimensions_by_idea.values()
    ):
        raise ValueError(
            "Training data must contain each of the six dimensions once per idea"
        )
    return training_examples, train_ideas, test_ideas


def _unique_idea_ids(config: dict[str, Any], field: str) -> set[str]:
    values = config.get(field)
    if (
        not isinstance(values, list)
        or not all(isinstance(idea_id, str) for idea_id in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError(f"Training config has invalid {field}")
    return set(values)


def _verify_fit_validation_split(
    config: dict[str, Any],
    training_examples: list[dict[str, Any]],
    train_ideas: set[str],
    test_ideas: set[str],
) -> None:
    fit_ideas = _unique_idea_ids(config, "fit_idea_ids")
    validation_ideas = _unique_idea_ids(config, "validation_idea_ids")
    if not fit_ideas or not validation_ideas:
        raise ValueError("Training config must identify fit and validation idea groups")
    if fit_ideas.intersection(validation_ideas):
        raise ValueError("Fit and internal validation idea IDs overlap")
    if fit_ideas.union(validation_ideas) != train_ideas:
        raise ValueError("Training config idea IDs do not match the train-only manifest")
    if test_ideas.intersection(fit_ideas | validation_ideas):
        raise ValueError("Held-out test idea IDs appear in training or validation")

    fit_examples = sum(row["idea_id"] in fit_ideas for row in training_examples)
    validation_examples = sum(
        row["idea_id"] in validation_ideas for row in training_examples
    )
    minimum_fit_examples = config.get("minimum_fit_examples")
    if (
        type(minimum_fit_examples) is not int
        or minimum_fit_examples < MINIMUM_TRAIN_EXAMPLES
    ):
        raise ValueError(
            f"Training config minimum_fit_examples must be at least "
            f"{MINIMUM_TRAIN_EXAMPLES}"
        )
    counts_match = (
        config.get("train_examples_before_validation_split") == len(training_examples)
        and config.get("fit_examples") == fit_examples
        and config.get("validation_examples") == validation_examples
        and fit_examples + validation_examples == len(training_examples)
        and fit_examples >= minimum_fit_examples
    )
    if not counts_match:
        raise ValueError("Training config counts do not match the verified training split")


def _verify_adapter_hash(config: dict[str, Any], adapter_path: Path) -> None:
    expected_hash = config.get("adapter_sha256")
    if not _is_sha256(expected_hash):
        raise ValueError("Training config has a missing or invalid adapter artifact hash")
    if hash_directory_contents(adapter_path) != expected_hash:
        raise ValueError("Supplied adapter artifact hash does not match training config")


def _verify_training_config(
    training_config_path: Path,
    train_file: Path,
    manifest_path: Path,
    manifest: dict[str, Any],
    adapter_path: Path,
    *,
    workspace_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    training_config_path = resolve_workspace_path(
        training_config_path,
        workspace_root=workspace_root,
        path_name="training_config_path",
    )
    train_file = resolve_workspace_path(
        train_file,
        workspace_root=workspace_root,
        path_name="train_file",
    )
    manifest_path = resolve_workspace_path(
        manifest_path,
        workspace_root=workspace_root,
        path_name="manifest_path",
    )
    adapter_path = resolve_workspace_path(
        adapter_path,
        workspace_root=workspace_root,
        path_name="adapter_path",
    )
    config = _read_json(
        training_config_path,
        workspace_root=workspace_root,
        path_name="training_config_path",
    )
    _verify_configured_adapter_path(
        config,
        training_config_path,
        adapter_path,
        Path(workspace_root),
    )
    _verify_training_provenance(config, adapter_path, Path(workspace_root))
    _verify_training_data_hashes(config, train_file, manifest_path)
    training_examples, train_ideas, test_ideas = _verify_training_rows(
        train_file,
        manifest,
    )
    _verify_fit_validation_split(config, training_examples, train_ideas, test_ideas)
    _verify_adapter_hash(config, adapter_path)
    return config


def evaluate_provisional(
    *,
    dataset_path: Path,
    manifest_path: Path,
    audit_path: Path,
    base_model: str,
    model_revision: str | None,
    adapter_path: Path | None,
    training_config_path: Path | None,
    baseline_report_path: Path | None,
    output_path: Path,
    device: str,
    max_new_tokens: int,
    workspace_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    dataset_path = resolve_workspace_path(
        dataset_path, workspace_root=workspace_root, path_name="dataset_path"
    )
    manifest_path = resolve_workspace_path(
        manifest_path, workspace_root=workspace_root, path_name="manifest_path"
    )
    audit_path = resolve_workspace_path(
        audit_path, workspace_root=workspace_root, path_name="audit_path"
    )
    output_path = resolve_workspace_path(
        output_path, workspace_root=workspace_root, path_name="output_path"
    )
    if adapter_path is not None:
        adapter_path = resolve_workspace_path(
            adapter_path, workspace_root=workspace_root, path_name="adapter_path"
        )
    if training_config_path is not None:
        training_config_path = resolve_workspace_path(
            training_config_path,
            workspace_root=workspace_root,
            path_name="training_config_path",
        )
    if baseline_report_path is not None:
        baseline_report_path = resolve_workspace_path(
            baseline_report_path,
            workspace_root=workspace_root,
            path_name="baseline_report_path",
        )
    if adapter_path is None and training_config_path is not None:
        raise ValueError("A training config is only valid when evaluating an adapter")
    if adapter_path is not None and training_config_path is None:
        raise ValueError("Adapter evaluation requires its training_config.json")

    original_rows, audited_rows, manifest, audit = _prepare_evaluation_rows(
        dataset_path,
        manifest_path,
        audit_path,
        workspace_root=workspace_root,
    )
    training_config = None
    training_config_hash = None
    if training_config_path is not None:
        if adapter_path is None:
            raise ValueError("Adapter evaluation requires its training_config.json")
        train_file = manifest_path.parent / "train.jsonl"
        training_config = _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=workspace_root,
        )
        if training_config.get("base_model") != base_model:
            raise ValueError("Training config base model does not match evaluation")
        if training_config.get("base_model_commit") != model_revision:
            raise ValueError("Training config model revision does not match evaluation")
        resolved_config_path = Path(training_config_path).resolve()
        resolved_workspace_root = Path(workspace_root).resolve()
        if not resolved_config_path.is_relative_to(resolved_workspace_root):
            raise ValueError("training_config_path must resolve inside the workspace root")
        training_config_hash = hashlib.sha256(
            resolved_config_path.read_bytes()
        ).hexdigest()

    baseline = None
    baseline_hash = None
    if baseline_report_path is not None:
        root = Path(workspace_root).resolve()
        baseline_report_path = Path(baseline_report_path).resolve()
        if not baseline_report_path.is_relative_to(root):
            raise ValueError(
                "baseline_report_path must resolve inside the workspace root"
            )
        baseline_hash = hashlib.sha256(baseline_report_path.read_bytes()).hexdigest()
        baseline = _read_json(
            baseline_report_path,
            workspace_root=workspace_root,
            path_name="baseline_report_path",
        )
        expected_ids = [row["example_id"] for row in audited_rows]
        if baseline.get("model_type") != "base":
            raise ValueError("Baseline report must contain base-model predictions")
        if baseline.get("dataset_sha256") != hashlib.sha256(dataset_path.read_bytes()).hexdigest():
            raise ValueError("Baseline and adapter evaluation dataset hashes differ")
        if baseline.get("model_revision") != model_revision:
            raise ValueError("Baseline and adapter model revisions differ")
        if [row.get("example_id") for row in baseline.get("predictions", [])] != expected_ids:
            raise ValueError("Baseline report does not cover the same held-out examples")
        if adapter_path is None:
            raise ValueError("A baseline report can only be combined with adapter evaluation")
    elif adapter_path is not None:
        raise ValueError("Adapter comparison requires the pre-training base report")

    started = time.perf_counter()
    predictions = _predict(
        audited_rows,
        base_model=base_model,
        model_revision=model_revision,
        adapter_path=adapter_path,
        device=device,
        max_new_tokens=max_new_tokens,
    )
    results = _model_metrics(original_rows, audited_rows, predictions)
    model_type = "adapter" if adapter_path is not None else "base"
    training_provenance = None
    if training_config is not None:
        training_provenance = {
            "verified": True,
            "training_run_id": training_config["training_run_id"],
            "training_data_sha256": training_config["training_data_sha256"],
            "training_manifest_sha256": training_config[
                "training_manifest_sha256"
            ],
            "fit_idea_ids": training_config["fit_idea_ids"],
            "validation_idea_ids": training_config["validation_idea_ids"],
            "adapter_sha256": training_config["adapter_sha256"],
        }
    limitations = [
        "All examples and labels are synthetic; results are not human-reviewed or real-world validation.",
        "The base and adapter comparisons are provisional and must not be presented as official evaluation.",
        "The internal validation split contains one idea group and is too small for generalization claims.",
        "No hosted-model result or hosted inference cost is included.",
    ]
    if training_provenance is None:
        limitations.append("Base-only evaluation has no adapter training provenance.")
    else:
        limitations.append(
            "Run, data, split, and adapter hashes were verified for consistency; "
            "this is not an independent attestation of training execution."
        )
    report: dict[str, Any] = {
        "evaluation_type": "provisional AI-reviewed synthetic benchmark",
        "official_human_evaluation": False,
        "human_checked_test_examples": 0,
        "model_type": model_type,
        "base_model": base_model,
        "model_revision": model_revision,
        "adapter_path": str(adapter_path.resolve()) if adapter_path else None,
        "training_config_sha256": training_config_hash,
        "training_provenance": training_provenance,
        "dataset_path": str(dataset_path),
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "ai_review_path": str(audit_path),
        "ai_review_sha256": hashlib.sha256(audit_path.read_bytes()).hexdigest(),
        "ai_review_type": audit["review_type"],
        "test_examples": len(audited_rows),
        "test_idea_groups": len(manifest["test_idea_ids"]),
        "train_test_idea_overlap": [],
        "metrics": results,
        "predictions": [
            {
                **prediction,
                "original_label_score": original["label"]["score"],
                "AI_reviewed_label_score": audited["label"]["score"],
                "dimension": audited["dimension"],
            }
            for prediction, original, audited in zip(
                predictions, original_rows, audited_rows, strict=True
            )
        ],
        "latency_seconds": time.perf_counter() - started,
        "limitations": limitations,
    }
    if baseline is not None:
        report["baseline_report_path"] = str(baseline_report_path)
        report["baseline_report_sha256"] = baseline_hash
        report["comparison"] = {
            reference: _metric_deltas(
                baseline["metrics"][reference],
                results[reference],
            )
            for reference in results
        }
        report["base_metrics"] = baseline["metrics"]
        report["base_predictions"] = baseline["predictions"]
    root = Path(workspace_root).resolve()
    output_path = Path(output_path).resolve()
    if not output_path.is_relative_to(root):
        raise ValueError("output_path must resolve inside the workspace root")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run explicitly provisional evaluation on the synthetic held-out set. "
            "This does not replace human-reviewed official evaluation."
        )
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--audit", type=Path, default=DEFAULT_AUDIT)
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--training-config", type=Path)
    parser.add_argument("--baseline-report", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "jobs/finetune/evidence/provisional-evaluation.json",
    )
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--max-new-tokens", type=int, default=224)
    arguments = parser.parse_args()
    if arguments.max_new_tokens < 1:
        parser.error("max-new-tokens must be positive")
    try:
        report = evaluate_provisional(
            dataset_path=arguments.dataset,
            manifest_path=arguments.manifest,
            audit_path=arguments.audit,
            base_model=arguments.base_model,
            model_revision=arguments.model_revision,
            adapter_path=arguments.adapter,
            training_config_path=arguments.training_config,
            baseline_report_path=arguments.baseline_report,
            output_path=arguments.output,
            device=arguments.device,
            max_new_tokens=arguments.max_new_tokens,
        )
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
