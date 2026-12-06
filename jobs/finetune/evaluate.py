import argparse
import hashlib
import json
import math
import statistics
import time
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import (
    DIMENSIONS,
    PROJECT_ROOT,
    generate_prediction,
    load_model_and_tokenizer,
    parse_prediction,
    resolve_workspace_path,
)
from jobs.finetune.prepare_dataset import (
    MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES,
    load_examples,
)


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
) -> dict[str, Any]:
    model, tokenizer, torch_device = load_model_and_tokenizer(
        base_model,
        adapter_path=adapter_path,
        device=device,
        revision=model_revision,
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


def evaluate(
    test_file: Path,
    *,
    base_model: str,
    model_revision: str | None,
    adapter_path: Path | None,
    output_file: Path,
    device: str,
    minimum_human_checked: int,
    max_new_tokens: int,
    workspace_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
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

    started = time.perf_counter()
    base_results = _evaluate_one(
        rows,
        base_model=base_model,
        adapter_path=None,
        device=device,
        model_revision=model_revision,
        max_new_tokens=max_new_tokens,
    )
    finetuned_results = (
        _evaluate_one(
            rows,
            base_model=base_model,
            adapter_path=adapter_path,
            device=device,
            model_revision=model_revision,
            max_new_tokens=max_new_tokens,
        )
        if adapter_path is not None
        else None
    )
    comparison = None
    if finetuned_results is not None:
        comparison = {
            "mae_delta_finetuned_minus_base": (
                finetuned_results["mae"] - base_results["mae"]
                if finetuned_results["mae"] is not None and base_results["mae"] is not None
                else None
            ),
            "rmse_delta_finetuned_minus_base": (
                finetuned_results["rmse"] - base_results["rmse"]
                if finetuned_results["rmse"] is not None and base_results["rmse"] is not None
                else None
            ),
            "valid_json_rate_delta_finetuned_minus_base": (
                finetuned_results["valid_json_rate"] - base_results["valid_json_rate"]
            ),
            "evidence_id_precision_delta_finetuned_minus_base": (
                finetuned_results["evidence_id_precision"]
                - base_results["evidence_id_precision"]
                if (
                    finetuned_results["evidence_id_precision"] is not None
                    and base_results["evidence_id_precision"] is not None
                )
                else None
            ),
        }
    report = {
        "test_file": str(test_file.resolve()),
        "test_rows_total": len(examples),
        "test_examples": len(rows),
        "all_human_checked": True,
        "unchecked_test_rows_excluded": len(examples) - len(rows),
        "base_model": base_model,
        "base_model_revision": model_revision,
        "test_data_sha256": hashlib.sha256(test_file.read_bytes()).hexdigest(),
        "base_model_results": base_results,
        "adapter_path": str(adapter_path.resolve()) if adapter_path else None,
        "finetuned_model_results": finetuned_results,
        "comparison": comparison,
        "elapsed_seconds": time.perf_counter() - started,
        "limitations": [
            "Results apply only to the human-checked examples in this held-out test split.",
            "No hosted-model result or hosted inference cost is included.",
            "Local open-model inference cost is not estimated; cost_per_score_usd is null.",
        ],
    }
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
