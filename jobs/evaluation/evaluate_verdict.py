from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from services.verdict.src.engine import DIMENSIONS, VerdictEngine

VERDICT_CLASSES: tuple[str, ...] = (
    "GO",
    "PIVOT",
    "NO-GO",
    "INSUFFICIENT_EVIDENCE",
)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASELINE_CONFIG = PROJECT_ROOT / "config" / "verdict.yaml"
OFFICIAL_MIN_HUMAN_REVIEWED = 20


def load_verdict_config(config_path: Path) -> dict[str, Any]:
    """Load thresholds and goal-profile weights from a verdict YAML file."""
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Verdict config at {config_path} must be a YAML mapping")

    t_go = float(raw.get("T_go", 70.0))
    t_no = float(raw.get("T_no", 50.0))
    floor = float(raw.get("floor", 1.5))
    if not 0 <= t_no <= t_go <= 100:
        raise ValueError("Verdict config thresholds must satisfy 0 <= T_no <= T_go <= 100")
    if not 0 <= floor <= 5:
        raise ValueError("Verdict config floor must be between 0 and 5")

    weights_map: dict[str, dict[str, float]] = {}
    raw_weights = raw.get("weights") or {}
    if not isinstance(raw_weights, dict):
        raise ValueError("Verdict config weights must be a mapping of profile goals")
    for goal, goal_weights in raw_weights.items():
        if not isinstance(goal_weights, dict) or set(goal_weights) != set(DIMENSIONS):
            raise ValueError(
                f"Weights for profile '{goal}' must define all six dimensions"
            )
        parsed_weights = {dim: float(goal_weights[dim]) for dim in DIMENSIONS}
        if any(value < 0 for value in parsed_weights.values()) or sum(parsed_weights.values()) <= 0:
            raise ValueError(f"Weights for profile '{goal}' must be non-negative with positive sum")
        weights_map[str(goal)] = parsed_weights

    return {
        "thresholds": {"T_go": t_go, "T_no": t_no, "floor": floor},
        "weights": weights_map,
    }


def load_calibration_rows(input_path: Path) -> list[dict[str, Any]]:
    """Load and validate JSONL verdict calibration scenarios."""
    rows: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(
        input_path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON on line {line_no} of {input_path}") from error
        if not isinstance(row, dict):
            raise ValueError(f"Line {line_no} of {input_path} must be a JSON object")
        expected = row.get("expected_verdict", row.get("human_verdict"))
        if expected not in VERDICT_CLASSES:
            raise ValueError(
                f"Line {line_no} of {input_path} has invalid expected_verdict: {expected!r}"
            )
        rows.append(row)
    if not rows:
        raise ValueError(f"No calibration scenarios found in {input_path}")
    return rows


def compute_classification_metrics(
    y_true: list[str],
    y_pred: list[str],
) -> dict[str, Any]:
    """Compute accuracy, per-class precision/recall/F1, and 4x4 confusion matrix."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have the same length")
    matrix: dict[str, dict[str, int]] = {
        actual: {predicted: 0 for predicted in VERDICT_CLASSES}
        for actual in VERDICT_CLASSES
    }
    correct = 0
    for actual, predicted in zip(y_true, y_pred, strict=True):
        if actual not in matrix or predicted not in matrix[actual]:
            raise ValueError(f"Unknown verdict label in ({actual!r}, {predicted!r})")
        matrix[actual][predicted] += 1
        if actual == predicted:
            correct += 1

    total = len(y_true)
    per_class: dict[str, dict[str, float | int]] = {}
    f1_scores: list[float] = []
    for label in VERDICT_CLASSES:
        tp = matrix[label][label]
        fp = sum(matrix[actual][label] for actual in VERDICT_CLASSES if actual != label)
        fn = sum(matrix[label][pred] for pred in VERDICT_CLASSES if pred != label)
        support = sum(matrix[label].values())
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        f1_scores.append(f1)
        per_class[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }

    return {
        "labels": list(VERDICT_CLASSES),
        "total": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total > 0 else 0.0,
        "macro_f1": round(sum(f1_scores) / len(VERDICT_CLASSES), 4),
        "per_class": per_class,
        "confusion_matrix": matrix,
    }


def _build_engine_payload(row: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    source = row.get("verdict_input") if isinstance(row.get("verdict_input"), dict) else row
    payload: dict[str, Any] = {
        "idea_id": source.get("idea_id", row.get("scenario_id", "scenario")),
        "version": source.get("version", 1),
        "profile_goal": source.get("profile_goal"),
        "scores": deepcopy(source["scores"]),
        "source_count": source["source_count"],
        "platform_count": source["platform_count"],
        "estimated_hours": source.get("estimated_hours"),
        "available_hours": source.get("available_hours"),
        "thresholds": dict(config["thresholds"]),
    }
    if "duplicate" in source and source["duplicate"] is not None:
        payload["duplicate"] = deepcopy(source["duplicate"])
    if "risk_blocker" in source and source["risk_blocker"] is not None:
        payload["risk_blocker"] = source["risk_blocker"]
    goal = payload.get("profile_goal")
    if isinstance(goal, str) and goal in config["weights"]:
        payload["weights"] = dict(config["weights"][goal])
    elif "weights" in source and source["weights"] is not None:
        payload["weights"] = dict(source["weights"])
    return payload


def evaluate_config_on_rows(
    rows: list[dict[str, Any]],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Run VerdictEngine across all scenarios under the supplied config."""
    engine = VerdictEngine()
    y_true: list[str] = []
    y_pred: list[str] = []
    predictions: list[dict[str, Any]] = []

    for index, row in enumerate(rows, start=1):
        expected = row.get("expected_verdict", row.get("human_verdict"))
        payload = _build_engine_payload(row, config)
        result = engine.evaluate(payload)
        predicted = result["verdict"]
        y_true.append(expected)
        y_pred.append(predicted)
        predictions.append(
            {
                "scenario_id": row.get("scenario_id", f"row-{index}"),
                "idea_id": result["idea_id"],
                "profile_goal": payload.get("profile_goal"),
                "expected": expected,
                "predicted": predicted,
                "correct": expected == predicted,
                "score": result["score"],
                "confidence": result["confidence"],
                "gates": result["gates"],
            }
        )

    metrics = compute_classification_metrics(y_true, y_pred)
    return {
        **metrics,
        "predictions": predictions,
    }


def run_verdict_evaluation(
    input_path: Path,
    baseline_config_path: Path = DEFAULT_BASELINE_CONFIG,
    *,
    tuned_config_path: Path | None = None,
    official: bool = False,
) -> dict[str, Any]:
    """Evaluate baseline (and optional tuned) verdict config against a scenario dataset."""
    rows = load_calibration_rows(input_path)
    human_reviewed_count = sum(1 for row in rows if row.get("human_reviewed") is True)
    if official and human_reviewed_count < OFFICIAL_MIN_HUMAN_REVIEWED:
        raise ValueError(
            f"Official evaluation requires at least {OFFICIAL_MIN_HUMAN_REVIEWED} "
            f"human-reviewed rows (found {human_reviewed_count})."
        )

    baseline_config = load_verdict_config(baseline_config_path)
    baseline_results = evaluate_config_on_rows(rows, baseline_config)

    report: dict[str, Any] = {
        "mode": "official" if official else "draft",
        "input_path": str(input_path),
        "baseline_config_path": str(baseline_config_path),
        "tuned_config_path": str(tuned_config_path) if tuned_config_path else None,
        "total_rows": len(rows),
        "human_reviewed_count": human_reviewed_count,
        "baseline": baseline_results,
    }

    if tuned_config_path is not None:
        tuned_config = load_verdict_config(tuned_config_path)
        tuned_results = evaluate_config_on_rows(rows, tuned_config)
        report["tuned"] = tuned_results
        report["deltas"] = {
            "accuracy_delta": round(
                tuned_results["accuracy"] - baseline_results["accuracy"],
                4,
            ),
            "macro_f1_delta": round(
                tuned_results["macro_f1"] - baseline_results["macro_f1"],
                4,
            ),
            "per_class_f1_delta": {
                label: round(
                    tuned_results["per_class"][label]["f1"]
                    - baseline_results["per_class"][label]["f1"],
                    4,
                )
                for label in VERDICT_CLASSES
            },
            "verdict_changes": [
                {
                    "scenario_id": b["scenario_id"],
                    "idea_id": b["idea_id"],
                    "expected": b["expected"],
                    "baseline_predicted": b["predicted"],
                    "tuned_predicted": t["predicted"],
                }
                for b, t in zip(
                    baseline_results["predictions"],
                    tuned_results["predictions"],
                    strict=True,
                )
                if b["predicted"] != t["predicted"]
            ],
        }

    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate deterministic M11 verdict configurations against a labelled dataset."
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to the JSONL verdict calibration dataset.",
    )
    parser.add_argument(
        "--baseline-config",
        type=Path,
        default=DEFAULT_BASELINE_CONFIG,
        help="Path to the baseline verdict YAML config (default: config/verdict.yaml).",
    )
    parser.add_argument(
        "--tuned-config",
        type=Path,
        default=None,
        help="Optional path to a candidate tuned verdict YAML config for before/after comparison.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write the JSON evaluation report.",
    )
    parser.add_argument(
        "--official",
        action="store_true",
        help="Require at least 20 rows with human_reviewed=true before running.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_verdict_evaluation(
            args.input,
            args.baseline_config,
            tuned_config_path=args.tuned_config,
            official=args.official,
        )
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    baseline = report["baseline"]
    print(
        f"[{report['mode']}] rows={report['total_rows']} "
        f"human_reviewed={report['human_reviewed_count']} "
        f"baseline_accuracy={baseline['accuracy']:.4f} "
        f"baseline_macro_f1={baseline['macro_f1']:.4f}"
    )
    if "tuned" in report:
        tuned = report["tuned"]
        deltas = report["deltas"]
        print(
            f"tuned_accuracy={tuned['accuracy']:.4f} "
            f"(delta={deltas['accuracy_delta']:+.4f}) "
            f"tuned_macro_f1={tuned['macro_f1']:.4f} "
            f"(delta={deltas['macro_f1_delta']:+.4f})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
