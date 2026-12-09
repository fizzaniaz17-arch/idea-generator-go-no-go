import argparse
import json
import math
import random
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter, ValidationError
from jobs.finetune.modeling import load_rubric

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
DEFAULT_TEST_FRACTION = 0.2
DEFAULT_SEED = 42
MINIMUM_TRAIN_EXAMPLES = 300
MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES = 60
SCENARIO_TYPES = {
    "synthetic_student_scenario",
    "student_submission",
    "producthunt_market_reference",
    "external_market_reference",
}
SCENARIO_QUALITIES = {"strong", "weak", "incomplete", "unrealistic", "redundant"}
TEST_FRACTION_ERROR = "test_fraction must be greater than 0 and less than 1"
_TEST_FRACTION_ADAPTER = TypeAdapter(
    Annotated[float, Field(gt=0, lt=1, allow_inf_nan=False)]
)


def _fail(line_number: int, message: str) -> ValueError:
    return ValueError(f"Invalid scoring example on line {line_number}: {message}")


def _validate_test_fraction(value: float) -> None:
    try:
        _TEST_FRACTION_ADAPTER.validate_python(value, strict=True)
    except ValidationError as error:
        raise ValueError(TEST_FRACTION_ERROR) from error


def _required_text(
    payload: dict[str, Any],
    key: str,
    line_number: int,
) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _fail(line_number, f"'{key}' must be a non-empty string")
    return value.strip()


def _json_object(
    payload: dict[str, Any],
    key: str,
    line_number: int,
    *,
    required: bool = True,
) -> dict[str, Any]:
    value = payload.get(key)
    if value is None and not required:
        return {}
    if not isinstance(value, dict) or (required and not value):
        requirement = "a non-empty object" if required else "an object"
        raise _fail(line_number, f"'{key}' must be {requirement}")
    return value


def _validate_rubric_version(
    dimension: str,
    rubric_version: str,
    line_number: int,
) -> None:
    version_prefix = f"{dimension}@v"
    version_number = rubric_version.removeprefix(version_prefix)
    if not rubric_version.startswith(version_prefix) or not version_number.isdigit():
        raise _fail(
            line_number,
            f"'rubric_version' must use the form '{dimension}@v<number>'",
        )
    if version_number not in {"3", "4"}:
        raise _fail(line_number, "scorer annotations must use a supported rubric version")
    try:
        load_rubric(dimension, int(version_number))
    except (OSError, ValueError) as error:
        raise _fail(line_number, "the referenced rubric is missing or invalid") from error


def _validate_evidence(
    evidence_value: Any,
    line_number: int,
) -> tuple[list[dict[str, str]], set[str]]:
    if not isinstance(evidence_value, list):
        raise _fail(line_number, "'evidence' must be a list")
    evidence: list[dict[str, str]] = []
    evidence_ids: set[str] = set()
    for index, item in enumerate(evidence_value):
        if not isinstance(item, dict):
            raise _fail(line_number, f"evidence item {index} must be an object")
        evidence_id = item.get("evidence_id")
        text = item.get("text")
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise _fail(line_number, f"evidence item {index} needs an evidence_id")
        if not isinstance(text, str) or not text.strip():
            raise _fail(line_number, f"evidence item {index} needs non-empty text")
        normalized_id = evidence_id.strip()
        if normalized_id in evidence_ids:
            raise _fail(line_number, f"duplicate evidence_id '{normalized_id}'")
        evidence_ids.add(normalized_id)
        normalized_item = {"evidence_id": normalized_id, "text": text.strip()}
        provenance_fields = {"source", "source_type", "url"}
        present_fields = provenance_fields.intersection(item)
        if present_fields and present_fields != provenance_fields:
            raise _fail(
                line_number,
                f"evidence item {index} must provide source, source_type, and url together",
            )
        if present_fields:
            source = item.get("source")
            source_type = item.get("source_type")
            url = item.get("url")
            if not isinstance(source, str) or not source.strip():
                raise _fail(line_number, f"evidence item {index} needs a non-empty source")
            if not isinstance(source_type, str) or source_type not in {
                "synthetic_scenario",
                "market_reference",
                "external_reference",
            }:
                raise _fail(line_number, f"evidence item {index} has an invalid source_type")
            if not isinstance(url, str):
                raise _fail(line_number, f"evidence item {index} url must be a string")
            if url:
                parsed_url = urlsplit(url)
                if parsed_url.scheme.lower() not in {"http", "https"} or not parsed_url.hostname:
                    raise _fail(line_number, f"evidence item {index} url must be HTTP(S)")
            if source_type == "market_reference" and not url:
                raise _fail(line_number, f"market-reference evidence item {index} needs a URL")
            normalized_item.update(
                source=source.strip(),
                source_type=source_type,
                url=url,
            )
        evidence.append(normalized_item)
    return evidence, evidence_ids


def _validate_label(
    value: Any,
    evidence_ids: set[str],
    line_number: int,
) -> dict[str, Any]:
    label = value
    if not isinstance(label, dict):
        raise _fail(line_number, "'label' must be an object")
    score = label.get("score")
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not math.isfinite(score)
        or not 0 <= score <= 5
    ):
        raise _fail(line_number, "'label.score' must be a finite number from 0 to 5")
    reason = label.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise _fail(line_number, "'label.reason' must be a non-empty string")
    cited_ids = label.get("evidence_ids")
    if not isinstance(cited_ids, list) or not all(
        isinstance(evidence_id, str) and evidence_id.strip()
        for evidence_id in cited_ids
    ):
        raise _fail(line_number, "'label.evidence_ids' must be a list of non-empty strings")
    normalized_cited_ids = [evidence_id.strip() for evidence_id in cited_ids]
    if len(set(normalized_cited_ids)) != len(normalized_cited_ids):
        raise _fail(line_number, "'label.evidence_ids' must not contain duplicates")
    unknown_ids = set(normalized_cited_ids) - evidence_ids
    if unknown_ids:
        raise _fail(
            line_number,
            f"'label.evidence_ids' references unknown IDs: {', '.join(sorted(unknown_ids))}",
        )
    return {
        "score": float(score),
        "reason": reason.strip(),
        "evidence_ids": normalized_cited_ids,
    }


def validate_example(payload: Any, line_number: int) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise _fail(line_number, "the row must be a JSON object")

    example_id = _required_text(payload, "example_id", line_number)
    idea_id = _required_text(payload, "idea_id", line_number)
    dimension = _required_text(payload, "dimension", line_number)
    if dimension not in DIMENSIONS:
        raise _fail(line_number, f"'dimension' must be one of {', '.join(DIMENSIONS)}")

    idea = _json_object(payload, "idea", line_number)
    profile = _json_object(payload, "profile", line_number, required=False)
    rubric_version = _required_text(payload, "rubric_version", line_number)
    _validate_rubric_version(dimension, rubric_version, line_number)
    evidence, evidence_ids = _validate_evidence(payload.get("evidence"), line_number)
    label = _validate_label(payload.get("label"), evidence_ids, line_number)
    human_checked = payload.get("human_checked")
    if not isinstance(human_checked, bool):
        raise _fail(line_number, "'human_checked' must be a boolean")

    scenario_type = payload.get("scenario_type")
    if scenario_type is not None:
        if not isinstance(scenario_type, str) or scenario_type not in SCENARIO_TYPES:
            raise _fail(line_number, "'scenario_type' is not a supported dataset provenance type")
        idea_source = idea.get("source")
        if scenario_type == "synthetic_student_scenario":
            if (
                idea.get("scenario_type") != scenario_type
                or idea_source != "synthetic"
                or profile.get("persona_origin") != "synthetic"
            ):
                raise _fail(
                    line_number,
                    "synthetic scenarios must identify synthetic idea and persona provenance",
                )
            if not any(item.get("source_type") == "synthetic_scenario" for item in evidence):
                raise _fail(line_number, "synthetic scenarios need cited synthetic scenario evidence")
            if not isinstance(payload.get("annotator"), str) or not payload["annotator"].strip():
                raise _fail(line_number, "synthetic scenarios need a non-empty annotator")
        elif scenario_type == "producthunt_market_reference":
            idea_source_type = idea.get("source_type")
            if (
                idea_source != "producthunt"
                or idea_source_type is not None
                and idea_source_type != "market_reference"
            ):
                raise _fail(line_number, "Product Hunt rows must retain market-reference provenance")

    annotator = payload.get("annotator")
    if annotator is not None and (not isinstance(annotator, str) or not annotator.strip()):
        raise _fail(line_number, "'annotator' must be a non-empty string when supplied")
    scenario_quality = payload.get("scenario_quality")
    if scenario_quality is not None and (
        not isinstance(scenario_quality, str) or scenario_quality not in SCENARIO_QUALITIES
    ):
        raise _fail(line_number, "'scenario_quality' is not a supported scenario label")
    suggested_split = payload.get("suggested_split")
    if suggested_split is not None and (
        not isinstance(suggested_split, str) or suggested_split not in {"train", "test"}
    ):
        raise _fail(line_number, "'suggested_split' must be 'train' or 'test'")

    example = {
        "example_id": example_id,
        "idea_id": idea_id,
        "idea": idea,
        "profile": profile,
        "evidence": evidence,
        "dimension": dimension,
        "rubric_version": rubric_version,
        "label": label,
        "human_checked": human_checked,
    }
    if scenario_type is not None:
        example["scenario_type"] = scenario_type
    if annotator is not None:
        example["annotator"] = annotator.strip()
    if scenario_quality is not None:
        example["scenario_quality"] = scenario_quality
    if suggested_split is not None:
        example["suggested_split"] = suggested_split
    return example


def load_examples(path: str | Path) -> list[dict[str, Any]]:
    examples: list[dict[str, Any]] = []
    seen_example_ids: set[str] = set()
    seen_idea_dimensions: set[tuple[str, str]] = set()
    for line_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON on line {line_number}") from error
        example = validate_example(payload, line_number)
        example_id = example["example_id"]
        if example_id in seen_example_ids:
            raise _fail(line_number, f"duplicate example_id '{example_id}'")
        seen_example_ids.add(example_id)
        idea_dimension = (example["idea_id"], example["dimension"])
        if idea_dimension in seen_idea_dimensions:
            raise _fail(
                line_number,
                f"duplicate dimension '{example['dimension']}' for idea '{example['idea_id']}'",
            )
        seen_idea_dimensions.add(idea_dimension)
        examples.append(example)
    return examples


def split_by_idea(
    examples: list[dict[str, Any]],
    *,
    seed: int = DEFAULT_SEED,
    test_fraction: float = DEFAULT_TEST_FRACTION,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    _validate_test_fraction(test_fraction)
    idea_ids = sorted({example["idea_id"] for example in examples})
    if len(idea_ids) < 2:
        raise ValueError("at least two distinct idea_id values are required for a split")

    suggested_splits = [
        example.get("suggested_split")
        for example in examples
    ]
    has_suggested_splits = any(split is not None for split in suggested_splits)
    if has_suggested_splits:
        if any(split is None for split in suggested_splits):
            raise ValueError(
                "suggested_split metadata must be provided for every example or omitted entirely"
            )
        invalid_splits = [
            split
            for split in suggested_splits
            if not isinstance(split, str) or split not in {"train", "test"}
        ]
        if invalid_splits:
            raise ValueError("suggested_split must be 'train' or 'test'")

        splits_by_idea: dict[str, set[str]] = {}
        for example in examples:
            splits_by_idea.setdefault(example["idea_id"], set()).add(
                example["suggested_split"],
            )
        conflicting_ideas = sorted(
            idea_id
            for idea_id, splits in splits_by_idea.items()
            if len(splits) != 1
        )
        if conflicting_ideas:
            raise ValueError(
                "Each idea must use one suggested split; conflicting idea IDs: "
                + ", ".join(conflicting_ideas)
            )
        test_idea_ids = {
            idea_id
            for idea_id, splits in splits_by_idea.items()
            if next(iter(splits)) == "test"
        }
        train_idea_ids = set(idea_ids) - test_idea_ids
    else:
        random.Random(seed).shuffle(idea_ids)
        test_idea_count = min(
            len(idea_ids) - 1,
            max(1, math.ceil(len(idea_ids) * test_fraction)),
        )
        test_idea_ids = set(idea_ids[:test_idea_count])
        train_idea_ids = set(idea_ids) - test_idea_ids

    train = [example for example in examples if example["idea_id"] in train_idea_ids]
    test = [example for example in examples if example["idea_id"] in test_idea_ids]
    return (
        sorted(train, key=lambda row: (row["idea_id"], row["dimension"], row["example_id"])),
        sorted(test, key=lambda row: (row["idea_id"], row["dimension"], row["example_id"])),
    )


def _dimension_coverage(examples: list[dict[str, Any]]) -> set[str]:
    return {example["dimension"] for example in examples}


def validate_dataset(examples: list[dict[str, Any]]) -> dict[str, Any]:
    if not examples:
        raise ValueError("Dataset contains no examples")
    suggested_split_count = sum(
        example.get("suggested_split") is not None
        for example in examples
    )
    if 0 < suggested_split_count < len(examples):
        raise ValueError(
            "suggested_split metadata must be provided for every example or omitted entirely"
        )
    dimensions_by_idea: dict[str, set[str]] = {}
    splits_by_idea: dict[str, set[str]] = {}
    for example in examples:
        dimensions_by_idea.setdefault(example["idea_id"], set()).add(example["dimension"])
        if example.get("suggested_split") is not None:
            splits_by_idea.setdefault(example["idea_id"], set()).add(
                example["suggested_split"],
            )
    incomplete_ideas = [
        idea_id
        for idea_id, dimensions in dimensions_by_idea.items()
        if dimensions != set(DIMENSIONS)
    ]
    if incomplete_ideas:
        raise ValueError(
            "Each idea must have exactly one example for all six dimensions; incomplete idea IDs: "
            + ", ".join(sorted(incomplete_ideas))
        )
    split_conflicts = [
        idea_id for idea_id, splits in splits_by_idea.items() if len(splits) > 1
    ]
    if split_conflicts:
        raise ValueError(
            "Each idea must use one suggested split; conflicting idea IDs: "
            + ", ".join(sorted(split_conflicts))
        )
    return {
        "dataset_examples": len(examples),
        "dataset_ideas": len(dimensions_by_idea),
        "dimensions": list(DIMENSIONS),
        "human_checked_examples": sum(example["human_checked"] is True for example in examples),
        "scenario_types": sorted(
            {example.get("scenario_type", "unspecified") for example in examples}
        ),
        "suggested_splits": {
            split: sum(
                example.get("suggested_split") == split
                for example in examples
            )
            for split in ("train", "test")
        },
    }


def _write_jsonl(path: Path, examples: list[dict[str, Any]]) -> None:
    content = "".join(
        json.dumps(example, ensure_ascii=False, sort_keys=True) + "\n"
        for example in examples
    )
    path.write_text(content, encoding="utf-8")


def prepare_dataset(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    seed: int = DEFAULT_SEED,
    test_fraction: float = DEFAULT_TEST_FRACTION,
    minimum_train_examples: int = MINIMUM_TRAIN_EXAMPLES,
    minimum_human_checked_test_examples: int = MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES,
    workspace_root: str | Path = PROJECT_ROOT,
) -> dict[str, Any]:
    if minimum_train_examples < MINIMUM_TRAIN_EXAMPLES:
        raise ValueError(
            f"minimum_train_examples must be at least {MINIMUM_TRAIN_EXAMPLES}"
        )
    if (
        minimum_human_checked_test_examples
        < MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES
    ):
        raise ValueError(
            "minimum_human_checked_test_examples must be at least "
            f"{MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES}"
        )

    input_file = _resolve_workspace_path(input_path, workspace_root, "input_path")
    destination = _resolve_workspace_path(output_dir, workspace_root, "output_dir")
    examples = load_examples(input_file)
    validate_dataset(examples)
    missing_dimensions = set(DIMENSIONS) - _dimension_coverage(examples)
    if missing_dimensions:
        raise ValueError(
            "Dataset is missing rubric dimensions: "
            + ", ".join(sorted(missing_dimensions))
        )

    train, test = split_by_idea(examples, seed=seed, test_fraction=test_fraction)
    if len(train) < minimum_train_examples:
        raise ValueError(
            f"Training split has {len(train)} examples; "
            f"at least {minimum_train_examples} are required"
        )
    for split_name, split in (("train", train), ("test", test)):
        missing_split_dimensions = set(DIMENSIONS) - _dimension_coverage(split)
        if missing_split_dimensions:
            raise ValueError(
                f"{split_name} split is missing rubric dimensions: "
                + ", ".join(sorted(missing_split_dimensions))
            )

    human_checked_test = sum(example["human_checked"] is True for example in test)
    if human_checked_test < minimum_human_checked_test_examples:
        raise ValueError(
            f"Test split has {human_checked_test} human-checked examples; "
            f"at least {minimum_human_checked_test_examples} are required"
        )

    destination.mkdir(parents=True, exist_ok=True)
    _write_jsonl(destination / "train.jsonl", train)
    _write_jsonl(destination / "test.jsonl", test)

    manifest = {
        "seed": seed,
        "test_fraction_by_idea": test_fraction,
        "dataset_examples": len(examples),
        "dataset_ideas": len({example["idea_id"] for example in examples}),
        "train_examples": len(train),
        "train_ideas": len({example["idea_id"] for example in train}),
        "train_idea_ids": sorted({example["idea_id"] for example in train}),
        "test_examples": len(test),
        "test_ideas": len({example["idea_id"] for example in test}),
        "test_idea_ids": sorted({example["idea_id"] for example in test}),
        "human_checked_test_examples": human_checked_test,
        "scenario_types": sorted(
            {
                example.get("scenario_type", "unspecified")
                for example in examples
            }
        ),
        "dimensions": list(DIMENSIONS),
        "minimum_train_examples": minimum_train_examples,
        "minimum_human_checked_test_examples": minimum_human_checked_test_examples,
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def _resolve_workspace_path(
    path: str | Path,
    workspace_root: str | Path,
    path_name: str,
) -> Path:
    root = Path(workspace_root).resolve()
    resolved = (root / Path(path)).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{path_name} must resolve inside the workspace root")
    return resolved


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate and split human-scored examples by idea."
    )
    parser.add_argument("--input", type=Path, required=True, help="Scorer examples in JSONL format")
    parser.add_argument("--output-dir", type=Path, help="Directory for split files")
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate JSONL structure and provenance without requiring human-review thresholds",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--test-fraction", type=float, default=DEFAULT_TEST_FRACTION)
    arguments = parser.parse_args()
    try:
        if arguments.validate_only:
            input_file = _resolve_workspace_path(
                arguments.input,
                PROJECT_ROOT,
                "input_path",
            )
            manifest = validate_dataset(load_examples(input_file))
            print(json.dumps(manifest, indent=2, sort_keys=True))
            return
        if arguments.output_dir is None:
            parser.error("--output-dir is required unless --validate-only is set")
        manifest = prepare_dataset(
            arguments.input,
            arguments.output_dir,
            seed=arguments.seed,
            test_fraction=arguments.test_fraction,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
