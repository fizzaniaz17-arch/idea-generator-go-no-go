import json
from pathlib import Path

import pytest
import yaml

from jobs.evaluation.evaluate_verdict import (
    DEFAULT_BASELINE_CONFIG,
    VERDICT_CLASSES,
    compute_classification_metrics,
    load_calibration_rows,
    main,
    run_verdict_evaluation,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DRAFT_DATASET_PATH = PROJECT_ROOT / "eval" / "verdict-calibration-draft.jsonl"


def _make_row(
    idx: int,
    *,
    score_value: float = 4.0,
    expected_verdict: str = "GO",
    human_reviewed: bool = False,
    profile_goal: str = "startup",
) -> dict:
    dimensions = (
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    )
    return {
        "scenario_id": f"s-{idx:02d}",
        "idea_id": f"idea-{idx:02d}",
        "profile_goal": profile_goal,
        "source_count": 5,
        "platform_count": 2,
        "estimated_hours": 50,
        "available_hours": 100,
        "duplicate": None,
        "risk_blocker": None,
        "scores": [
            {
                "dimension": dim,
                "score": score_value,
                "confidence": 0.85,
                "evidence_ids": [f"ev-{idx}-{dim}#c0"],
            }
            for dim in dimensions
        ],
        "expected_verdict": expected_verdict,
        "human_reviewed": human_reviewed,
        "label_status": "reviewed" if human_reviewed else "ai_draft_pending_team_review",
    }


def test_confusion_matrix_and_metrics_on_deterministic_inputs():
    y_true = ["GO", "GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE", "PIVOT"]
    y_pred = ["GO", "PIVOT", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE", "GO"]

    metrics = compute_classification_metrics(y_true, y_pred)

    assert metrics["total"] == 6
    assert metrics["correct"] == 4
    assert metrics["accuracy"] == pytest.approx(4 / 6, abs=1e-4)
    assert set(metrics["confusion_matrix"]) == set(VERDICT_CLASSES)
    assert metrics["confusion_matrix"]["GO"] == {
        "GO": 1,
        "PIVOT": 1,
        "NO-GO": 0,
        "INSUFFICIENT_EVIDENCE": 0,
    }
    assert metrics["confusion_matrix"]["PIVOT"] == {
        "GO": 1,
        "PIVOT": 1,
        "NO-GO": 0,
        "INSUFFICIENT_EVIDENCE": 0,
    }
    assert metrics["per_class"]["GO"]["precision"] == 0.5
    assert metrics["per_class"]["GO"]["recall"] == 0.5
    assert metrics["per_class"]["GO"]["f1"] == 0.5
    assert metrics["per_class"]["NO-GO"]["f1"] == 1.0
    assert metrics["per_class"]["INSUFFICIENT_EVIDENCE"]["f1"] == 1.0


def test_official_mode_rejects_unreviewed_rows_and_accepts_20_reviewed(tmp_path):
    draft_path = tmp_path / "unreviewed.jsonl"
    rows = [_make_row(i, human_reviewed=(i < 19)) for i in range(24)]
    draft_path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="at least 20 human-reviewed"):
        run_verdict_evaluation(draft_path, DEFAULT_BASELINE_CONFIG, official=True)

    assert main(["--input", str(draft_path), "--official"]) == 2

    reviewed_path = tmp_path / "reviewed.jsonl"
    reviewed_rows = [_make_row(i, human_reviewed=True) for i in range(20)]
    reviewed_path.write_text(
        "\n".join(json.dumps(row) for row in reviewed_rows) + "\n",
        encoding="utf-8",
    )
    report = run_verdict_evaluation(reviewed_path, DEFAULT_BASELINE_CONFIG, official=True)
    assert report["mode"] == "official"
    assert report["human_reviewed_count"] == 20
    assert report["baseline"]["accuracy"] == 1.0


def test_tuned_config_comparison_reports_before_after_deltas(tmp_path):
    dataset_path = tmp_path / "tune.jsonl"
    rows = [
        _make_row(1, score_value=3.4, expected_verdict="GO"),
        _make_row(2, score_value=2.6, expected_verdict="PIVOT"),
    ]
    dataset_path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )

    tuned_cfg = yaml.safe_load(
        DEFAULT_BASELINE_CONFIG.read_text(encoding="utf-8")
    )
    tuned_cfg["T_go"] = 67.0
    tuned_path = tmp_path / "tuned.yaml"
    tuned_path.write_text(yaml.safe_dump(tuned_cfg), encoding="utf-8")

    output_path = tmp_path / "report.json"
    exit_code = main(
        [
            "--input",
            str(dataset_path),
            "--baseline-config",
            str(DEFAULT_BASELINE_CONFIG),
            "--tuned-config",
            str(tuned_path),
            "--output",
            str(output_path),
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["baseline"]["accuracy"] == 0.5
    assert report["tuned"]["accuracy"] == 1.0
    assert report["deltas"]["accuracy_delta"] == 0.5
    assert len(report["deltas"]["verdict_changes"]) == 1
    assert report["deltas"]["verdict_changes"][0]["baseline_predicted"] == "PIVOT"
    assert report["deltas"]["verdict_changes"][0]["tuned_predicted"] == "GO"


def test_draft_calibration_dataset_is_valid_with_partial_human_review_and_covers_all_classes():
    rows = load_calibration_rows(DRAFT_DATASET_PATH)

    assert len(rows) == 24
    held_ids = {"cal-04", "cal-15"}
    approved_rows = [row for row in rows if row["scenario_id"] not in held_ids]
    held_rows = [row for row in rows if row["scenario_id"] in held_ids]
    assert len(approved_rows) == 22
    assert all(row["human_reviewed"] is True for row in approved_rows)
    assert all(row["label_status"] == "reviewed" for row in approved_rows)
    assert len(held_rows) == 2
    assert all(row["human_reviewed"] is False for row in held_rows)
    assert all(
        row["label_status"] == "ai_draft_pending_team_review"
        for row in held_rows
    )
    assert {row["expected_verdict"] for row in rows} == set(VERDICT_CLASSES)
    assert {row["profile_goal"] for row in rows} == {
        "startup",
        "portfolio",
        "course_project",
    }

    report = run_verdict_evaluation(DRAFT_DATASET_PATH, DEFAULT_BASELINE_CONFIG, official=False)
    assert report["mode"] == "draft"
    assert report["total_rows"] == 24
    assert report["human_reviewed_count"] == 22
    assert report["baseline"]["accuracy"] == 1.0
    for verdict_label in VERDICT_CLASSES:
        assert report["baseline"]["per_class"][verdict_label]["support"] == 6
