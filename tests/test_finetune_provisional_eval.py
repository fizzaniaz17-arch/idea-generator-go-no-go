import hashlib
import json

import pytest

from jobs.finetune.evaluate_provisional import _prepare_evaluation_rows, _read_json
from jobs.finetune.prepare_dataset import DIMENSIONS


def _examples() -> list[dict]:
    examples = []
    for idea_number, split in ((0, "train"), (1, "test")):
        for dimension in DIMENSIONS:
            evidence_id = f"synthetic-{idea_number}#scenario"
            examples.append(
                {
                    "example_id": f"synthetic-{idea_number}::{dimension}",
                    "idea_id": f"synthetic-{idea_number}",
                    "idea": {
                        "problem": "A synthetic example",
                        "source": "synthetic",
                        "scenario_type": "synthetic_student_scenario",
                    },
                    "profile": {"persona_origin": "synthetic"},
                    "evidence": [
                        {
                            "evidence_id": evidence_id,
                            "text": "Synthetic facts",
                            "source": "synthetic test fixture",
                            "source_type": "synthetic_scenario",
                            "url": "https://example.invalid/synthetic-test-fixture",
                        }
                    ],
                    "dimension": dimension,
                    "rubric_version": f"{dimension}@v3",
                    "label": {
                        "score": 5 if dimension == "learning" else 3,
                        "reason": "The synthetic evidence supports this score.",
                        "evidence_ids": [evidence_id],
                    },
                    "human_checked": False,
                    "annotator": "test-fixture",
                    "scenario_type": "synthetic_student_scenario",
                    "suggested_split": split,
                }
            )
    return examples


def _write_inputs(
    tmp_path,
    *,
    overlapping_manifest: bool = False,
    overlapping_rows: bool = False,
):
    examples = _examples()
    if overlapping_rows:
        examples = examples[: len(DIMENSIONS)]
        for index, row in enumerate(examples):
            row["suggested_split"] = "train" if index < 3 else "test"
    dataset = tmp_path / "scorer.jsonl"
    dataset.write_text(
        "".join(json.dumps(row) + "\n" for row in examples),
        encoding="utf-8",
    )
    train_count = sum(row["suggested_split"] == "train" for row in examples)
    test_count = sum(row["suggested_split"] == "test" for row in examples)
    train_idea_ids = sorted(
        {row["idea_id"] for row in examples if row["suggested_split"] == "train"}
    )
    test_idea_ids = sorted(
        {row["idea_id"] for row in examples if row["suggested_split"] == "test"}
    )
    manifest = {
        "provisional": True,
        "evaluation_ready": False,
        "source_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "train_idea_ids": train_idea_ids,
        "test_idea_ids": (
            train_idea_ids if overlapping_manifest else test_idea_ids
        ),
        "train_examples": train_count,
        "test_examples": test_count,
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    audit = {
        "review_type": "AI-authored annotation audit; not human review",
        "source": {
            "corrected_jsonl_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest()
        },
        "review": {"held_out_examples_examined": test_count},
        "corrections": (
            []
            if overlapping_rows
            else [
                {
                    "example_id": "synthetic-1::learning",
                    "split": "test",
                    "score_before": 1,
                    "score_after": 5,
                }
            ]
        ),
    }
    audit_path = tmp_path / "audit.json"
    audit_path.write_text(json.dumps(audit), encoding="utf-8")
    return dataset, manifest_path, audit_path


def test_provisional_evaluation_keeps_original_and_ai_reviewed_references_separate(
    tmp_path,
):
    dataset, manifest, audit = _write_inputs(tmp_path)

    original_rows, reviewed_rows, _, _ = _prepare_evaluation_rows(
        dataset,
        manifest,
        audit,
        workspace_root=tmp_path,
    )

    assert len(original_rows) == len(reviewed_rows) == 6
    assert original_rows[-1]["label"]["score"] == 1
    assert reviewed_rows[-1]["label"]["score"] == 5
    assert all(not row["human_checked"] for row in reviewed_rows)


def test_provisional_evaluation_rejects_manifest_that_claims_overlap(tmp_path):
    dataset, manifest, audit = _write_inputs(tmp_path, overlapping_manifest=True)

    with pytest.raises(ValueError, match="Test idea IDs do not match"):
        _prepare_evaluation_rows(
            dataset,
            manifest,
            audit,
            workspace_root=tmp_path,
        )


def test_provisional_evaluation_rejects_actual_idea_leakage(tmp_path):
    dataset, manifest, audit = _write_inputs(tmp_path, overlapping_rows=True)

    with pytest.raises(ValueError, match="Training and test idea IDs overlap"):
        _prepare_evaluation_rows(
            dataset,
            manifest,
            audit,
            workspace_root=tmp_path,
        )


def test_provisional_json_reader_rejects_paths_outside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside_path = tmp_path / "outside.json"
    outside_path.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="inside the workspace root"):
        _read_json(outside_path, workspace_root=workspace)
