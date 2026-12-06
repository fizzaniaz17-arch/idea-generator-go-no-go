import hashlib
import json

import pytest

import jobs.finetune.evaluate_provisional as provisional
from jobs.finetune.evaluate_provisional import (
    _prepare_evaluation_rows,
    _read_json,
    _verify_training_config,
)
from jobs.finetune.modeling import hash_directory_contents
from jobs.finetune.prepare_dataset import DIMENSIONS


def _examples(
    idea_splits: tuple[tuple[int, str], ...] | None = None,
) -> list[dict]:
    examples = []
    if idea_splits is None:
        idea_splits = ((0, "train"), (1, "test"), (2, "train"))
    for idea_number, split in idea_splits:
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
    idea_splits: tuple[tuple[int, str], ...] | None = None,
):
    examples = _examples(idea_splits)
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


def _write_training_provenance(tmp_path):
    test_idea_ids = {1, *range(51, 63)}
    idea_splits = tuple(
        (idea_number, "test" if idea_number in test_idea_ids else "train")
        for idea_number in range(64)
    )
    dataset, manifest_path, audit_path = _write_inputs(
        tmp_path,
        idea_splits=idea_splits,
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    train_file = tmp_path / "train.jsonl"
    training_rows = [
        row
        for row in _examples(idea_splits)
        if row["suggested_split"] == "train"
    ]
    train_file.write_text(
        "".join(json.dumps(row) + "\n" for row in training_rows),
        encoding="utf-8",
    )
    run_dir = tmp_path / "run"
    adapter_path = run_dir / "adapter"
    adapter_path.mkdir(parents=True)
    (adapter_path / "adapter_model.safetensors").write_bytes(b"synthetic adapter")
    training_config_path = run_dir / "training_config.json"
    fit_idea_ids = manifest["train_idea_ids"][:-1]
    validation_idea_ids = manifest["train_idea_ids"][-1:]
    config = {
        "schema_version": 1,
        "training_run_id": "1f" * 16,
        "adapter_path": "adapter",
        "training_data_sha256": hashlib.sha256(train_file.read_bytes()).hexdigest(),
        "training_manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest(),
        "train_examples_before_validation_split": manifest["train_examples"],
        "minimum_fit_examples": 300,
        "fit_examples": len(fit_idea_ids) * len(DIMENSIONS),
        "validation_examples": len(validation_idea_ids) * len(DIMENSIONS),
        "fit_idea_ids": fit_idea_ids,
        "validation_idea_ids": validation_idea_ids,
        "base_model": "synthetic-base",
        "requested_model_revision": None,
        "base_model_commit": "synthetic-commit",
        "seed": 42,
        "validation_fraction_by_idea": 0.01,
        "device": "cpu",
        "gpu_name": None,
        "torch_version": "synthetic",
        "torch_cuda_version": None,
        "epochs": 3,
        "learning_rate": 2e-4,
        "batch_size": 1,
        "gradient_accumulation_steps": 8,
        "max_length": 512,
        "max_target_tokens": 224,
        "gradient_checkpointing": True,
        "lora_rank": 8,
        "lora_alpha": 16,
        "lora_dropout": 0.05,
    }
    provenance = {
        field: config[field]
        for field in provisional._REQUIRED_TRAINING_PROVENANCE_FIELDS
    }
    provenance_bytes = (
        json.dumps(provenance, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    (adapter_path / "training_provenance.json").write_bytes(provenance_bytes)
    config["training_provenance_sha256"] = hashlib.sha256(
        provenance_bytes
    ).hexdigest()
    config["adapter_sha256"] = hash_directory_contents(adapter_path)
    training_config_path.write_text(json.dumps(config), encoding="utf-8")
    return (
        dataset,
        manifest_path,
        audit_path,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        config,
    )


def test_training_provenance_binds_config_to_adapter_and_split(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        _,
    ) = _write_training_provenance(tmp_path)

    config = _verify_training_config(
        training_config_path,
        train_file,
        manifest_path,
        manifest,
        adapter_path,
        workspace_root=tmp_path,
    )

    assert config["training_run_id"] == "1f" * 16
    assert config["adapter_sha256"] == hash_directory_contents(adapter_path)


def test_provisional_evaluation_rejects_mismatched_adapter_before_prediction(
    tmp_path,
    monkeypatch,
):
    (
        dataset,
        manifest_path,
        audit_path,
        _,
        adapter_path,
        training_config_path,
        _,
        _,
    ) = _write_training_provenance(tmp_path)
    (adapter_path / "adapter_model.safetensors").write_bytes(b"changed adapter")
    monkeypatch.setattr(
        provisional,
        "_predict",
        lambda *args, **kwargs: pytest.fail("inference ran before provenance check"),
    )

    with pytest.raises(ValueError, match="adapter artifact hash"):
        provisional.evaluate_provisional(
            dataset_path=dataset,
            manifest_path=manifest_path,
            audit_path=audit_path,
            base_model="synthetic-base",
            model_revision="synthetic-commit",
            adapter_path=adapter_path,
            training_config_path=training_config_path,
            baseline_report_path=None,
            output_path=tmp_path / "report.json",
            device="cpu",
            max_new_tokens=8,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_missing_run_identity(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        config,
    ) = _write_training_provenance(tmp_path)
    config.pop("training_run_id")
    training_config_path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match="training_run_id"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_missing_adapter_hash(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        config,
    ) = _write_training_provenance(tmp_path)
    config.pop("adapter_sha256")
    training_config_path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match="adapter artifact hash"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_missing_adapter_sidecar(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        _,
    ) = _write_training_provenance(tmp_path)
    (adapter_path / "training_provenance.json").unlink()

    with pytest.raises(ValueError, match="missing training_provenance.json"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_config_manifest_identity_mismatch(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        config,
    ) = _write_training_provenance(tmp_path)
    config["training_manifest_sha256"] = "0" * 64
    training_config_path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match="provenance does not match training config"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_unbound_training_settings(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        config,
    ) = _write_training_provenance(tmp_path)
    config["lora_rank"] = 16
    training_config_path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match="provenance does not match training config"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            adapter_path,
            workspace_root=tmp_path,
        )


def test_training_provenance_rejects_adapter_path_mismatch(tmp_path):
    (
        _,
        manifest_path,
        _,
        train_file,
        adapter_path,
        training_config_path,
        manifest,
        _,
    ) = _write_training_provenance(tmp_path)
    other_adapter = adapter_path.parent / "other-adapter"
    other_adapter.mkdir()
    (other_adapter / "adapter_model.safetensors").write_bytes(b"synthetic adapter")

    with pytest.raises(ValueError, match="adapter path"):
        _verify_training_config(
            training_config_path,
            train_file,
            manifest_path,
            manifest,
            other_adapter,
            workspace_root=tmp_path,
        )
