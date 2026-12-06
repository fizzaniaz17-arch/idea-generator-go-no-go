import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any, Sequence

from jobs.finetune.prepare_dataset import validate_example

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _json_value(value: str, column: str, row_number: int) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid JSON in {column} on CSV row {row_number}"
        ) from error


def _resolve_path(path: Path, name: str) -> Path:
    root = PROJECT_ROOT.resolve()
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{name} must resolve inside the workspace root")
    return resolved


def _scenario_type(row: dict[str, str], idea: dict[str, Any]) -> str | None:
    value = (row.get("scenario_type") or "").strip() or idea.get("scenario_type")
    if value:
        return value
    if idea.get("source") == "synthetic":
        return "synthetic_student_scenario"
    if idea.get("source") == "producthunt":
        return "producthunt_market_reference"
    return None


def convert_annotation_sheet(
    input_path: str | Path | Sequence[str | Path],
) -> list[dict[str, Any]]:
    input_paths = [input_path] if isinstance(input_path, (str, Path)) else list(input_path)
    examples = []
    seen_example_ids: set[str] = set()
    for input_path_item in input_paths:
        with Path(input_path_item).open(encoding="utf-8-sig", newline="") as input_file:
            reader = csv.DictReader(input_file)
            required_columns = {
                "example_id",
                "idea_id",
                "idea_json",
                "profile_json",
                "evidence_json",
                "dimension",
                "rubric_version",
                "score",
                "reason",
                "evidence_ids_json",
                "human_checked",
            }
            missing_columns = required_columns - set(reader.fieldnames or [])
            if missing_columns:
                raise ValueError(
                    f"{input_path_item} is missing columns: "
                    + ", ".join(sorted(missing_columns))
                )

            for row_number, row in enumerate(reader, start=2):
                row_location = f"{input_path_item} CSV row {row_number}"
                example_id = (row.get("example_id") or "").strip()
                if not example_id:
                    raise ValueError(f"example_id is empty on {row_location}")
                if example_id in seen_example_ids:
                    raise ValueError(
                        f"Duplicate example_id '{example_id}' on {row_location}"
                    )
                seen_example_ids.add(example_id)

                score_text = (row.get("score") or "").strip()
                if not score_text:
                    raise ValueError(f"score is blank on {row_location}")
                try:
                    score = float(score_text)
                except ValueError as error:
                    raise ValueError(
                        f"score must be numeric on {row_location}"
                    ) from error
                if not math.isfinite(score):
                    raise ValueError(f"score must be finite on {row_location}")

                reason = (row.get("reason") or "").strip()
                if not reason:
                    raise ValueError(f"reason is blank on {row_location}")
                checked_text = (row.get("human_checked") or "").strip().casefold()
                if checked_text not in {"true", "false"}:
                    raise ValueError(
                        f"human_checked must be true or false on {row_location}"
                    )

                idea = _json_value(row["idea_json"], "idea_json", row_number)
                if not isinstance(idea, dict):
                    raise ValueError(f"idea_json must be an object on {row_location}")
                scenario_type = _scenario_type(row, idea)
                if scenario_type is not None:
                    idea.setdefault("scenario_type", scenario_type)
                if scenario_type == "producthunt_market_reference":
                    idea.setdefault("source_type", "market_reference")
                payload = {
                    "example_id": example_id,
                    "idea_id": (row.get("idea_id") or "").strip(),
                    "idea": idea,
                    "profile": _json_value(row["profile_json"], "profile_json", row_number),
                    "evidence": _json_value(
                        row["evidence_json"],
                        "evidence_json",
                        row_number,
                    ),
                    "dimension": (row.get("dimension") or "").strip(),
                    "rubric_version": (row.get("rubric_version") or "").strip(),
                    "label": {
                        "score": score,
                        "reason": reason,
                        "evidence_ids": _json_value(
                            row["evidence_ids_json"],
                            "evidence_ids_json",
                            row_number,
                        ),
                    },
                    "human_checked": checked_text == "true",
                    "suggested_split": (row.get("suggested_split") or "").strip() or None,
                    "scenario_type": scenario_type,
                    "scenario_quality": idea.get("scenario_quality"),
                }
                annotator = (row.get("annotator") or "").strip()
                if annotator:
                    payload["annotator"] = annotator
                examples.append(validate_example(payload, len(examples) + 1))
    if not examples:
        raise ValueError("Annotation sheet contains no examples")
    return examples


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert completed scorer annotation CSV to validated JSONL."
    )
    parser.add_argument(
        "--input",
        type=Path,
        nargs="+",
        default=[Path("jobs/finetune/scorer-annotation.csv")],
        help="Completed annotation CSV path",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("eval/scorer-labelled-set.jsonl"),
        help="Validated scorer JSONL destination",
    )
    arguments = parser.parse_args()
    try:
        input_paths = [
            _resolve_path(path, "input_path")
            for path in arguments.input
        ]
        output_path = _resolve_path(arguments.output, "output_path")
        examples = convert_annotation_sheet(input_paths)
        content = "".join(
            json.dumps(example, ensure_ascii=False, sort_keys=True) + "\n"
            for example in examples
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote {len(examples)} validated scorer examples to {output_path}")


if __name__ == "__main__":
    main()
