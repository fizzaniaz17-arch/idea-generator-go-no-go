import json
import shutil

from jobs.finetune.prepare_provisional import prepare_provisional_training
from jobs.finetune.train import _idea_split, _load_training_examples
from jobs.finetune.modeling import PROJECT_ROOT


def test_student_scorer_data_prepares_train_only_provisional_split(tmp_path):
    source = PROJECT_ROOT / "eval" / "scorer-labelled-set.jsonl"
    local_source = tmp_path / "eval" / "scorer-labelled-set.jsonl"
    local_source.parent.mkdir()
    shutil.copyfile(source, local_source)
    output_dir = tmp_path / "jobs" / "finetune" / "prepared" / "provisional"

    manifest = prepare_provisional_training(
        local_source,
        output_dir,
        workspace_root=tmp_path,
    )
    train_file = output_dir / "train.jsonl"
    loaded, loaded_manifest = _load_training_examples(
        train_file,
        workspace_root=tmp_path,
    )
    fit, validation, fit_ideas, validation_ideas = _idea_split(
        loaded,
        seed=42,
        validation_fraction=0.01,
    )

    assert manifest["provisional"] is True
    assert manifest["evaluation_ready"] is False
    assert manifest["test_file_written"] is False
    assert manifest["train_examples"] == 306
    assert manifest["test_examples"] == 78
    assert manifest["human_checked_test_examples"] == 0
    assert loaded_manifest == manifest
    assert len(loaded) == 306
    assert len(fit) == 300
    assert len(validation) == 6
    assert set(fit_ideas).isdisjoint(validation_ideas)
    assert set(fit_ideas).union(validation_ideas) == set(manifest["train_idea_ids"])
    assert not (output_dir / "test.jsonl").exists()
    assert all(row["human_checked"] is False for row in loaded)
    assert all(row["suggested_split"] == "train" for row in loaded)
    assert "human_checked_test_examples" in json.loads(
        (output_dir / "manifest.json").read_text(encoding="utf-8")
    )
