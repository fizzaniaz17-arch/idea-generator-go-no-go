import json
from pathlib import Path

import pytest

from jobs.finetune import evaluate as evaluation
from jobs.finetune.evaluate import _metrics
from jobs.finetune.modeling import (
    load_rubric,
    make_prompt,
    parse_prediction,
    resolve_workspace_path,
)
from jobs.finetune.train import _encode_rows, _idea_split, _load_training_examples
from jobs.finetune.prepare_dataset import DIMENSIONS


def _examples(idea_count: int = 4) -> list[dict]:
    return [
        {
            "example_id": f"idea-{idea_number}-{dimension}",
            "idea_id": f"idea-{idea_number}",
            "idea": {"problem": f"Problem {idea_number}"},
            "profile": {},
            "evidence": [
                {"evidence_id": f"card-{idea_number}#c0", "text": "Observed need"}
            ],
            "dimension": dimension,
            "rubric_version": f"{dimension}@v3",
            "label": {
                "score": 3,
                "reason": "The evidence supports a moderate score.",
                "evidence_ids": [f"card-{idea_number}#c0"],
            },
            "human_checked": True,
        }
        for idea_number in range(idea_count)
        for dimension in DIMENSIONS
    ]


def _write_training_split(
    tmp_path: Path,
    train_rows: list[dict],
    test_rows: list[dict],
    *,
    include_test_file: bool = True,
    manifest_test_idea_ids: list[str] | None = None,
    manifest_reviewed_count: int | None = None,
) -> Path:
    split_dir = tmp_path / "prepared"
    split_dir.mkdir()
    train_file = split_dir / "train.jsonl"
    train_file.write_text(
        "".join(json.dumps(row) + "\n" for row in train_rows),
        encoding="utf-8",
    )
    if include_test_file:
        (split_dir / "test.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in test_rows),
            encoding="utf-8",
        )
    manifest = {
        "train_examples": len(train_rows),
        "train_idea_ids": sorted({row["idea_id"] for row in train_rows}),
        "test_examples": len(test_rows),
        "test_idea_ids": (
            manifest_test_idea_ids
            if manifest_test_idea_ids is not None
            else sorted({row["idea_id"] for row in test_rows})
        ),
        "human_checked_test_examples": (
            manifest_reviewed_count
            if manifest_reviewed_count is not None
            else sum(row["human_checked"] is True for row in test_rows)
        ),
    }
    (split_dir / "manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    return train_file


def test_prompt_uses_actual_v3_rubric_and_evidence():
    example = _examples(1)[0]

    rubric = load_rubric(example["dimension"])
    prompt = make_prompt(example)

    assert rubric["version"] == 3
    assert rubric["dimension"] == example["dimension"]
    assert "Score anchors" in prompt
    assert "card-0#c0" in prompt


def test_prompt_is_compact_and_independent_of_reference_labels():
    example = _examples(1)[0]
    example["idea"].update(
        {
            "title": "Small course tool",
            "direct_competitor_count": 1,
            "market_saturated": False,
            "unaddressed_gap": True,
            "unused_large_field": "x" * 10000,
        }
    )
    example["profile"] = {
        "hours_per_week": 8,
        "weeks_available": 10,
        "team_size": 2,
        "learning_priorities": ["API design"],
        "unused_large_field": "y" * 10000,
    }
    example["evidence"].append(
        {
            "evidence_id": "irrelevant-market-lead",
            "source_type": "market_reference",
            "text": "z" * 10000,
        }
    )

    prompt = make_prompt(example)
    example["label"]["score"] = 0
    example["label"]["reason"] = "Changed reference label"
    example["label"]["evidence_ids"] = ["different-reference-id"]

    assert prompt == make_prompt(example)
    assert "Problem 0" in prompt
    assert "API design" not in prompt
    assert "unused_large_field" not in prompt
    assert "irrelevant-market-lead" not in prompt
    assert "Changed reference label" not in prompt
    assert len(prompt) < 2000


def test_synthetic_demand_prompt_compacts_shared_evidence_id_prefix():
    example = _examples(1)[0]
    example["scenario_type"] = "synthetic_student_scenario"
    example["idea_id"] = "synthetic-idea"
    example["evidence"] = [
        {
            "evidence_id": f"synthetic-idea#demand-{signal}",
            "text": f"Simulated signal {signal}",
            "source_type": "synthetic_scenario",
        }
        for signal in range(1, 7)
    ]

    prompt = make_prompt(example)

    assert '"id_prefix":"synthetic-idea#demand-"' in prompt
    assert '"id_suffixes":["1","2","3","4","5","6"]' in prompt


def test_training_rejects_prompt_truncation():
    class Tokenizer:
        eos_token = "</s>"

        def __call__(self, text, **kwargs):
            return {"input_ids": list(range(len(text.split())))}

    with pytest.raises(ValueError, match="configured prompt budget"):
        _encode_rows(
            _examples(1),
            Tokenizer(),
            max_length=40,
            max_target_tokens=10,
        )


def test_prediction_parser_accepts_json_and_rejects_malformed_outputs():
    parsed = parse_prediction(
        '```json\n{"score": 3.5, "reason": "Supported", "evidence_ids": ["card#c0"]}\n```'
    )

    assert parsed == {
        "score": 3.5,
        "reason": "Supported",
        "evidence_ids": ["card#c0"],
    }
    assert parse_prediction('{"score": 8, "reason": "bad", "evidence_ids": []}') is None
    assert parse_prediction("not json") is None


def test_validation_split_is_reproducible_and_separated_by_idea():
    examples = _examples()

    fit, validation, fit_ideas, validation_ideas = _idea_split(
        examples,
        seed=17,
        validation_fraction=0.25,
    )
    repeated = _idea_split(examples, seed=17, validation_fraction=0.25)

    assert set(fit_ideas).isdisjoint(validation_ideas)
    assert fit == repeated[0]
    assert validation == repeated[1]
    assert {row["idea_id"] for row in fit} == set(fit_ideas)
    assert {row["idea_id"] for row in validation} == set(validation_ideas)


def test_default_sized_training_set_keeps_300_fit_rows():
    examples = _examples(51)

    fit, validation, fit_ideas, validation_ideas = _idea_split(
        examples,
        seed=42,
        validation_fraction=0.01,
    )

    assert len(fit) == 300
    assert len(validation) == 6
    assert len(fit_ideas) == 50
    assert len(validation_ideas) == 1
    assert set(fit_ideas).isdisjoint(validation_ideas)


def test_training_loader_rejects_test_split(tmp_path):
    test_file = tmp_path / "test.jsonl"
    test_file.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="never test.jsonl"):
        _load_training_examples(test_file, workspace_root=tmp_path)


def test_workspace_paths_reject_traversal(tmp_path):
    outside = tmp_path.parent / "outside.json"

    with pytest.raises(ValueError, match="inside the workspace root"):
        resolve_workspace_path(outside, workspace_root=tmp_path)


def test_training_loader_checks_disjoint_manifest_idea_ids(tmp_path):
    examples = _examples(11)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] != "idea-0"]
    for row in train_rows:
        row["human_checked"] = False
    train_file = _write_training_split(tmp_path, train_rows, test_rows)

    loaded, _ = _load_training_examples(train_file, workspace_root=tmp_path)

    assert loaded == train_rows


def test_official_training_loader_requires_test_file(tmp_path):
    examples = _examples(2)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] == "idea-1"]
    train_file = _write_training_split(
        tmp_path,
        train_rows,
        test_rows,
        include_test_file=False,
    )

    with pytest.raises(ValueError, match="requires the prepared test.jsonl"):
        _load_training_examples(train_file, workspace_root=tmp_path)


def test_training_loader_rejects_unreviewed_test_rows_before_training(tmp_path):
    examples = _examples(11)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] != "idea-0"]
    for row in train_rows:
        row["human_checked"] = False
    test_rows[0]["human_checked"] = False
    train_file = _write_training_split(
        tmp_path,
        train_rows,
        test_rows,
        manifest_reviewed_count=len(test_rows) - 1,
    )

    with pytest.raises(ValueError, match="at least 60 human-checked"):
        _load_training_examples(train_file, workspace_root=tmp_path)


def test_training_loader_rejects_manifest_that_overstates_reviewed_rows(tmp_path):
    examples = _examples(11)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] != "idea-0"]
    for row in train_rows:
        row["human_checked"] = False
    test_rows[0]["human_checked"] = False
    train_file = _write_training_split(
        tmp_path,
        train_rows,
        test_rows,
        manifest_reviewed_count=len(test_rows),
    )

    with pytest.raises(ValueError, match="Reviewed test row count"):
        _load_training_examples(train_file, workspace_root=tmp_path)


def test_training_loader_rejects_malformed_test_data(tmp_path):
    examples = _examples(11)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] != "idea-0"]
    for row in train_rows:
        row["human_checked"] = False
    train_file = _write_training_split(tmp_path, train_rows, test_rows)
    (train_file.parent / "test.jsonl").write_text(
        "{invalid json}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid JSON on line 1"):
        _load_training_examples(train_file, workspace_root=tmp_path)


def test_training_loader_rejects_test_idea_ids_that_disagree_with_manifest(tmp_path):
    examples = _examples(11)
    train_rows = [row for row in examples if row["idea_id"] == "idea-0"]
    test_rows = [row for row in examples if row["idea_id"] != "idea-0"]
    for row in train_rows:
        row["human_checked"] = False
    manifest_test_idea_ids = sorted({row["idea_id"] for row in test_rows})
    manifest_test_idea_ids.append("unrepresented-idea")
    train_file = _write_training_split(
        tmp_path,
        train_rows,
        test_rows,
        manifest_test_idea_ids=manifest_test_idea_ids,
    )

    with pytest.raises(ValueError, match="Test idea IDs do not match"):
        _load_training_examples(train_file, workspace_root=tmp_path)


def test_evaluation_excludes_unreviewed_rows(tmp_path, monkeypatch):
    rows = _examples(3)
    rows[-1]["human_checked"] = False
    test_file = tmp_path / "test.jsonl"
    test_file.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        evaluation,
        "_evaluate_one",
        lambda selected, **kwargs: {"examples": len(selected)},
    )

    report = evaluation.evaluate(
        test_file,
        base_model="unused",
        model_revision=None,
        adapter_path=None,
        output_file=tmp_path / "report.json",
        device="cpu",
        minimum_human_checked=1,
        max_new_tokens=8,
        workspace_root=tmp_path,
    )

    assert report["test_rows_total"] == len(rows)
    assert report["test_examples"] == len(rows) - 1
    assert report["unchecked_test_rows_excluded"] == 1


def test_evaluation_metrics_include_dimension_scores_and_real_evidence_rate():
    rows = _examples(1)
    predictions = [
        {
            "valid": True,
            "score": 4,
            "evidence_ids": [rows[0]["evidence"][0]["evidence_id"]],
            "latency_seconds": 0.1,
        }
        for _ in rows
    ]

    metrics = _metrics(rows, predictions)

    assert metrics["mae"] == 1
    assert metrics["within_one_point_rate"] == 1
    assert metrics["evidence_id_precision"] == 1
    assert set(metrics["per_dimension"]) == set(DIMENSIONS)
