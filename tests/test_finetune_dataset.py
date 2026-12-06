import json
from pathlib import Path

import pytest

from jobs.finetune.prepare_dataset import (
    DIMENSIONS,
    load_examples,
    prepare_dataset,
    split_by_idea,
    validate_dataset,
)


def _examples(idea_count: int = 3, *, human_checked: bool = True) -> list[dict]:
    examples = []
    for idea_number in range(idea_count):
        for dimension in DIMENSIONS:
            evidence_id = f"card_{idea_number}#c0"
            examples.append(
                {
                    "example_id": f"idea_{idea_number}_{dimension}",
                    "idea_id": f"idea_{idea_number}",
                    "idea": {"problem": f"Problem {idea_number}"},
                    "profile": {},
                    "evidence": [{"evidence_id": evidence_id, "text": "Observed need"}],
                    "dimension": dimension,
                    "rubric_version": f"{dimension}@v3",
                    "label": {
                        "score": 3,
                        "reason": "The evidence supports a moderate score.",
                        "evidence_ids": [evidence_id],
                    },
                    "human_checked": human_checked,
                }
            )
    return examples


def _write_jsonl(path, examples: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(example) + "\n" for example in examples),
        encoding="utf-8",
    )


def test_split_by_idea_is_reproducible_and_has_no_idea_leakage():
    examples = _examples()

    train, test = split_by_idea(examples, seed=13)
    repeated_train, repeated_test = split_by_idea(examples, seed=13)

    train_ideas = {example["idea_id"] for example in train}
    test_ideas = {example["idea_id"] for example in test}
    assert train == repeated_train
    assert test == repeated_test
    assert train_ideas.isdisjoint(test_ideas)
    assert len(train) + len(test) == len(examples)


def test_split_by_idea_honors_suggested_splits_and_keeps_dimensions_together():
    examples = _examples(idea_count=4)
    expected_train_ideas = {"idea_0", "idea_2"}
    expected_test_ideas = {"idea_1", "idea_3"}
    for example in examples:
        example["suggested_split"] = (
            "train" if example["idea_id"] in expected_train_ideas else "test"
        )

    train, test = split_by_idea(examples, seed=13, test_fraction=0.5)

    train_ideas = {example["idea_id"] for example in train}
    test_ideas = {example["idea_id"] for example in test}
    assert train_ideas == expected_train_ideas
    assert test_ideas == expected_test_ideas
    assert train_ideas.isdisjoint(test_ideas)
    assert len(train) == len(test) == 12
    for split, idea_ids in ((train, train_ideas), (test, test_ideas)):
        for idea_id in idea_ids:
            idea_rows = [row for row in split if row["idea_id"] == idea_id]
            assert len(idea_rows) == len(DIMENSIONS)
            assert {row["dimension"] for row in idea_rows} == set(DIMENSIONS)


@pytest.mark.parametrize("partial_scope", ["one_record", "one_idea"])
def test_split_by_idea_rejects_partial_suggested_split_metadata(partial_scope):
    examples = _examples(idea_count=3)
    if partial_scope == "one_record":
        examples[0]["suggested_split"] = "train"
    else:
        for example in examples:
            if example["idea_id"] == "idea_0":
                example["suggested_split"] = "train"

    with pytest.raises(ValueError, match="suggested_split metadata must be provided"):
        split_by_idea(examples)


def test_jsonl_validator_rejects_partial_suggested_split_metadata():
    examples = _examples(idea_count=2)
    examples[0]["suggested_split"] = "train"

    with pytest.raises(ValueError, match="suggested_split metadata must be provided"):
        validate_dataset(examples)


def test_split_by_idea_rejects_conflicting_suggested_split_for_an_idea():
    examples = _examples(idea_count=2)
    for example in examples:
        example["suggested_split"] = "train"
    examples[0]["suggested_split"] = "test"

    with pytest.raises(ValueError, match="one suggested split"):
        split_by_idea(examples)


def test_split_by_idea_rejects_invalid_suggested_split():
    examples = _examples(idea_count=2)
    for example in examples:
        example["suggested_split"] = "train"
    examples[0]["suggested_split"] = "validation"

    with pytest.raises(ValueError, match="suggested_split must be 'train' or 'test'"):
        split_by_idea(examples)


def test_current_approved_dataset_preserves_heldout_review_assignments():
    dataset_path = (
        Path(__file__).resolve().parents[1]
        / "eval"
        / "scorer-labelled-set.jsonl"
    )
    examples = load_examples(dataset_path)

    train, test = split_by_idea(examples, seed=13)

    train_ideas = {example["idea_id"] for example in train}
    test_ideas = {example["idea_id"] for example in test}
    assert len(examples) == 384
    assert len(train) == 306
    assert len(train_ideas) == 51
    assert len(test) == 78
    assert len(test_ideas) == 13
    assert train_ideas.isdisjoint(test_ideas)
    assert all(
        example["suggested_split"] == "train"
        for example in train
    )
    assert all(
        example["suggested_split"] == "test"
        for example in test
    )
    assert sum(example["human_checked"] is True for example in test) == 78
    assert sum(example["human_checked"] is True for example in train) == 0
    for idea_id in train_ideas | test_ideas:
        idea_rows = [
            example
            for example in examples
            if example["idea_id"] == idea_id
        ]
        assert len(idea_rows) == len(DIMENSIONS)
        assert {example["dimension"] for example in idea_rows} == set(DIMENSIONS)


def test_jsonl_validator_checks_complete_dimensions_and_review_status():
    manifest = validate_dataset(_examples(idea_count=3, human_checked=False))

    assert manifest["dataset_examples"] == 18
    assert manifest["dataset_ideas"] == 3
    assert manifest["dimensions"] == list(DIMENSIONS)
    assert manifest["human_checked_examples"] == 0


def test_jsonl_validator_rejects_split_conflicts_within_an_idea():
    examples = _examples(idea_count=2)
    for example in examples:
        example["suggested_split"] = "train"
    examples[0]["suggested_split"] = "test"

    with pytest.raises(ValueError, match="one suggested split"):
        validate_dataset(examples)


def test_prepare_dataset_writes_splits_and_manifest(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    output = tmp_path / "prepared"
    _write_jsonl(source, _examples(idea_count=64))

    manifest = prepare_dataset(
        source,
        output,
        workspace_root=tmp_path,
    )

    train = load_examples(output / "train.jsonl")
    test = load_examples(output / "test.jsonl")
    train_ideas = {example["idea_id"] for example in train}
    test_ideas = {example["idea_id"] for example in test}
    assert train_ideas.isdisjoint(test_ideas)
    assert manifest["dataset_examples"] == 384
    assert manifest["train_examples"] == 306
    assert manifest["test_examples"] == 78
    assert manifest["human_checked_test_examples"] == 78
    assert set(manifest["train_idea_ids"]).isdisjoint(manifest["test_idea_ids"])
    assert json.loads((output / "manifest.json").read_text(encoding="utf-8")) == manifest


def test_prepare_dataset_rejects_unreviewed_test_set(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    _write_jsonl(source, _examples(idea_count=64, human_checked=False))

    with pytest.raises(ValueError, match="human-checked"):
        prepare_dataset(
            source,
            tmp_path / "prepared",
            workspace_root=tmp_path,
        )


def test_loader_rejects_labels_that_cite_missing_evidence(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    example = _examples(idea_count=1)[0]
    example["label"]["evidence_ids"] = ["missing-card#c0"]
    _write_jsonl(source, [example])

    with pytest.raises(ValueError, match="unknown IDs"):
        load_examples(source)


def test_loader_rejects_duplicate_dimension_for_an_idea(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    examples = _examples(idea_count=1)
    duplicate = dict(examples[0])
    duplicate["example_id"] = "another-example-id"
    _write_jsonl(source, [*examples, duplicate])

    with pytest.raises(ValueError, match="duplicate dimension"):
        load_examples(source)


def test_prepare_dataset_rejects_ideas_missing_any_v3_dimension(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    _write_jsonl(source, _examples(idea_count=2)[:-1])

    with pytest.raises(ValueError, match="exactly one example for all six dimensions"):
        prepare_dataset(
            source,
            tmp_path / "prepared",
            workspace_root=tmp_path,
        )


def test_prepare_dataset_rejects_minimum_overrides_below_required_floors(tmp_path):
    source = tmp_path / "unused.jsonl"
    output = tmp_path / "prepared"

    with pytest.raises(ValueError, match="minimum_train_examples must be at least 300"):
        prepare_dataset(
            source,
            output,
            minimum_train_examples=299,
            workspace_root=tmp_path,
        )

    with pytest.raises(
        ValueError,
        match="minimum_human_checked_test_examples must be at least 60",
    ):
        prepare_dataset(
            source,
            output,
            minimum_human_checked_test_examples=59,
            workspace_root=tmp_path,
        )


def test_split_keeps_a_training_group_for_large_test_fraction():
    train, test = split_by_idea(_examples(idea_count=2), test_fraction=0.99)

    assert {example["idea_id"] for example in train}
    assert {example["idea_id"] for example in test}


@pytest.mark.parametrize("fraction", [0, 1, float("nan"), float("inf")])
def test_split_rejects_non_finite_or_out_of_range_test_fraction(fraction):
    examples = _examples()

    with pytest.raises(ValueError, match="test_fraction"):
        split_by_idea(examples, test_fraction=fraction)


def test_prepare_dataset_rejects_paths_outside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "examples.jsonl"
    _write_jsonl(source, _examples())

    with pytest.raises(ValueError, match="inside the workspace root"):
        prepare_dataset(
            source,
            tmp_path / "outside",
            workspace_root=workspace,
        )


def test_prepare_dataset_rejects_input_outside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "examples.jsonl"
    _write_jsonl(source, _examples())

    with pytest.raises(ValueError, match="inside the workspace root"):
        prepare_dataset(source, "prepared", workspace_root=workspace)


def test_prepare_dataset_enforces_the_300_training_example_floor_by_default(tmp_path):
    source = tmp_path / "scorer-examples.jsonl"
    _write_jsonl(source, _examples())

    with pytest.raises(ValueError, match="at least 300"):
        prepare_dataset(source, tmp_path / "prepared", workspace_root=tmp_path)
