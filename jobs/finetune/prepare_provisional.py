import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import DIMENSIONS, PROJECT_ROOT, resolve_workspace_path
from jobs.finetune.prepare_dataset import (
    MINIMUM_TRAIN_EXAMPLES,
    load_examples,
    validate_dataset,
)

DEFAULT_INPUT = PROJECT_ROOT / "eval" / "scorer-labelled-set.jsonl"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "jobs" / "finetune" / "prepared" / "provisional"


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    content = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
        for row in rows
    )
    path.write_text(content, encoding="utf-8")


def prepare_provisional_training(
    input_path: str | Path = DEFAULT_INPUT,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    *,
    workspace_root: str | Path = PROJECT_ROOT,
) -> dict[str, Any]:
    source = resolve_workspace_path(
        input_path,
        workspace_root=workspace_root,
        path_name="input_path",
    )
    destination = resolve_workspace_path(
        output_dir,
        workspace_root=workspace_root,
        path_name="output_dir",
    )
    official_output = resolve_workspace_path(
        Path("jobs") / "finetune" / "prepared",
        workspace_root=workspace_root,
        path_name="official_output_dir",
    )
    if destination == official_output:
        raise ValueError("Provisional outputs must not overwrite official prepared data")
    if (destination / "test.jsonl").exists():
        raise ValueError("Provisional output must not contain a test.jsonl file")

    rows = load_examples(source)
    validation = validate_dataset(rows)
    if validation["scenario_types"] != ["synthetic_student_scenario"]:
        raise ValueError("Provisional training accepts only synthetic student scenarios")
    if any(row.get("suggested_split") not in {"train", "test"} for row in rows):
        raise ValueError("Every provisional example must have a suggested_split")
    if any(row["human_checked"] for row in rows):
        raise ValueError("Provisional synthetic labels must remain human-unreviewed")

    train = [row for row in rows if row["suggested_split"] == "train"]
    test = [row for row in rows if row["suggested_split"] == "test"]
    if len(train) < MINIMUM_TRAIN_EXAMPLES:
        raise ValueError(
            f"Provisional training split has {len(train)} examples; "
            f"at least {MINIMUM_TRAIN_EXAMPLES} are required"
        )
    for split_name, split in (("train", train), ("test", test)):
        if {row["dimension"] for row in split} != set(DIMENSIONS):
            raise ValueError(f"{split_name} split must include all six dimensions")

    train_idea_ids = sorted({row["idea_id"] for row in train})
    test_idea_ids = sorted({row["idea_id"] for row in test})
    if set(train_idea_ids).intersection(test_idea_ids):
        raise ValueError("Provisional train and test splits must not share ideas")

    destination.mkdir(parents=True, exist_ok=True)
    _write_jsonl(destination / "train.jsonl", train)
    manifest = {
        "provisional": True,
        "evaluation_ready": False,
        "test_file_written": False,
        "source_file": source.relative_to(Path(workspace_root).resolve()).as_posix(),
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "dataset_examples": len(rows),
        "dataset_ideas": validation["dataset_ideas"],
        "train_examples": len(train),
        "train_ideas": len(train_idea_ids),
        "train_idea_ids": train_idea_ids,
        "test_examples": len(test),
        "test_ideas": len(test_idea_ids),
        "test_idea_ids": test_idea_ids,
        "human_checked_test_examples": 0,
        "dimensions": list(DIMENSIONS),
        "scenario_types": validation["scenario_types"],
        "status": (
            "Synthetic-only provisional training data. No held-out test records "
            "were written; official evaluation requires genuine human review."
        ),
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Prepare only the suggested training rows for a provisional synthetic-data run. "
            "Does not write held-out examples or make the dataset evaluation-ready."
        )
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    arguments = parser.parse_args()
    try:
        manifest = prepare_provisional_training(arguments.input, arguments.output_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
