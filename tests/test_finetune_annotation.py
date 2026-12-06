import csv
import json

import pytest

from jobs.finetune.build_annotation_sheet import (
    ANNOTATION_COLUMNS,
    build_annotation_sheet,
)
from jobs.finetune.build_student_annotation import build_student_annotation
from jobs.finetune.convert_annotation_sheet import convert_annotation_sheet
from jobs.finetune.prepare_dataset import DIMENSIONS, split_by_idea


def _cards(count: int = 8) -> list[dict[str, str]]:
    return [
        {
            "id": f"card_producthunt_{index}",
            "name": f"Student campus product {index}",
            "summary": f"Product summary {index} for distinct student campus workflows",
            "text": (
                f"Product {index} helps student teams manage a distinct campus workflow with "
                f"reliable collaboration, reporting, automation, and customer "
                f"support features. It serves a specific group number {index}. "
                "The product includes a searchable workspace, configurable "
                "dashboards, onboarding guidance, integrations, account controls, "
                "and usage insights for organizations with distributed teams."
            ),
            "source": "producthunt",
            "url": f"https://example.test/product-{index}",
            "stage": "launched",
        }
        for index in range(count)
    ]


def test_annotation_sheet_has_six_dimensions_and_reproducible_idea_split(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards()), encoding="utf-8")
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"

    manifest = build_annotation_sheet(source, first, idea_count=4, seed=42)
    repeated = build_annotation_sheet(source, second, idea_count=4, seed=42)

    with first.open(encoding="utf-8-sig", newline="") as input_file:
        rows = list(csv.DictReader(input_file))
    assert first.read_bytes() == second.read_bytes()
    assert list(rows[0]) == list(ANNOTATION_COLUMNS)
    assert len(rows) == 4 * len(DIMENSIONS)
    assert {row["dimension"] for row in rows} == set(DIMENSIONS)
    assert {row["score"] for row in rows} == {""}
    assert {row["human_checked"] for row in rows} == {"false"}
    assert {row["scenario_type"] for row in rows} == {"producthunt_market_reference"}
    assert {row["annotator"] for row in rows} == {""}
    assert manifest == {
        "ideas": 4,
        "examples": 24,
        "train_examples": 18,
        "test_examples": 6,
        "test_ideas": 1,
    }
    assert repeated == manifest
    for idea_id in {row["idea_id"] for row in rows}:
        assert len({row["suggested_split"] for row in rows if row["idea_id"] == idea_id}) == 1
    for row in rows:
        idea = json.loads(row["idea_json"])
        assert idea["source_type"] == "market_reference"
        assert idea["source_url"].startswith("https://")


def test_annotation_sheet_requires_enough_descriptive_product_records(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(1)), encoding="utf-8")

    with pytest.raises(ValueError, match="Need 2 descriptive"):
        build_annotation_sheet(source, tmp_path / "annotation.csv", idea_count=2)


def test_converter_rejects_blank_labels(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "annotation.csv"
    build_annotation_sheet(source, sheet, idea_count=2)

    with pytest.raises(ValueError, match="score is blank"):
        convert_annotation_sheet(sheet)


def test_converter_expands_completed_rows_to_valid_scorer_examples(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "annotation.csv"
    build_annotation_sheet(source, sheet, idea_count=2)

    with sheet.open("r", encoding="utf-8-sig", newline="") as sheet_file:
        reader = csv.DictReader(sheet_file)
        rows = list(reader)
        fieldnames = reader.fieldnames
    for row in rows:
        row["score"] = "2.5"
        row["reason"] = "The supplied material does not support a stronger conclusion."
        row["evidence_ids_json"] = "[]"
        row["human_checked"] = "true"
    with sheet.open("w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    examples = convert_annotation_sheet(sheet)

    assert len(examples) == 2 * len(DIMENSIONS)
    assert {example["dimension"] for example in examples} == set(DIMENSIONS)
    assert all(example["human_checked"] is True for example in examples)
    assert all(example["label"]["score"] == 2.5 for example in examples)
    assert {example["scenario_type"] for example in examples} == {
        "producthunt_market_reference"
    }


def test_student_scenario_builder_creates_64_six_dimension_scenarios(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards()), encoding="utf-8")
    sheet = tmp_path / "student-annotations.csv"
    report = tmp_path / "review-report.md"
    repeated_sheet = tmp_path / "student-annotations-repeat.csv"
    repeated_report = tmp_path / "review-report-repeat.md"

    manifest = build_student_annotation(source, sheet, report)
    repeated_manifest = build_student_annotation(source, repeated_sheet, repeated_report)

    with sheet.open(encoding="utf-8-sig", newline="") as sheet_file:
        rows = list(csv.DictReader(sheet_file))
    assert sheet.read_bytes() == repeated_sheet.read_bytes()
    assert report.read_bytes() == repeated_report.read_bytes()
    assert repeated_manifest == manifest
    assert manifest["scenarios"] == 64
    assert manifest["examples"] == 64 * len(DIMENSIONS)
    assert manifest["train_examples"] == 306
    assert manifest["test_examples"] == 78
    assert manifest["human_checked_examples"] == 0
    assert len({row["idea_id"] for row in rows}) == 64
    assert {row["dimension"] for row in rows} == set(DIMENSIONS)
    assert {row["scenario_type"] for row in rows} == {"synthetic_student_scenario"}
    assert {row["annotator"] for row in rows} == {"Hamza Ahmad"}
    assert {row["human_checked"] for row in rows} == {"false"}
    assert len({row["suggested_split"] for row in rows}) == 2
    assert all(row["reason"].strip() for row in rows)
    assert all(0 <= float(row["score"]) <= 5 for row in rows)
    ideas = [json.loads(row["idea_json"]) for row in rows]
    assert len({idea["domain"] for idea in ideas}) == 16
    qualities = {
        json.loads(row["idea_json"])["scenario_quality"]
        for row in rows
    }
    assert qualities == {
        "strong",
        "weak",
        "incomplete",
        "unrealistic",
        "redundant",
    }
    assert all(
        (
            {"strong", "weak", "incomplete"} <= {
            idea["scenario_quality"]
            for idea in ideas
            if idea["domain"] == domain
            }
            and len(
                {
                    idea["scenario_quality"]
                    for idea in ideas
                    if idea["domain"] == domain
                }
            ) == 4
        )
        for domain in {idea["domain"] for idea in ideas}
    )
    assert report.is_file()
    assert "not real student submissions" in report.read_text(encoding="utf-8")

    examples = convert_annotation_sheet(sheet)

    assert len(examples) == 384
    assert {example["scenario_type"] for example in examples} == {
        "synthetic_student_scenario"
    }
    assert all(example["human_checked"] is False for example in examples)
    assert all(example["annotator"] == "Hamza Ahmad" for example in examples)
    assert all(len(example["label"]["reason"]) >= 20 for example in examples)
    assert all(
        example["label"]["score"] == 5
        and "directly match" in example["label"]["reason"]
        for example in examples
        if example["scenario_quality"] == "weak"
        and example["dimension"] == "learning"
    )
    for idea_id in {example["idea_id"] for example in examples}:
        idea_rows = [example for example in examples if example["idea_id"] == idea_id]
        quality = idea_rows[0]["idea"]["scenario_quality"]
        dimension_scores = {example["dimension"]: example["label"]["score"] for example in idea_rows}
        assert set(dimension_scores) == set(DIMENSIONS)
        if quality == "strong":
            assert dimension_scores == {dimension: 5 for dimension in DIMENSIONS}
            demand = next(row for row in idea_rows if row["dimension"] == "demand_pain")
            assert len(demand["label"]["evidence_ids"]) == 6
        elif quality == "incomplete":
            assert dimension_scores["demand_pain"] == 0
            assert not next(
                row for row in idea_rows if row["dimension"] == "demand_pain"
            )["label"]["evidence_ids"]
        elif quality == "unrealistic":
            assert dimension_scores["risk"] == 0
            assert dimension_scores["feasibility"] == 0
        elif quality == "redundant":
            assert dimension_scores["differentiation"] == 0
    assert all(
        example["rubric_version"] == f"{example['dimension']}@v3"
        for example in examples
    )
    train, test = split_by_idea(examples, seed=42)
    assert {row["idea_id"] for row in train} == {
        row["idea_id"] for row in examples if row["suggested_split"] == "train"
    }
    assert {row["idea_id"] for row in test} == {
        row["idea_id"] for row in examples if row["suggested_split"] == "test"
    }
    assert any(
        item["source_type"] == "market_reference"
        and item["url"].startswith("https://")
        for example in examples
        for item in example["evidence"]
    )


def test_converter_combines_student_scenarios_and_market_references(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards()), encoding="utf-8")
    market_sheet = tmp_path / "market.csv"
    student_sheet = tmp_path / "students.csv"
    build_annotation_sheet(source, market_sheet, idea_count=2)
    build_student_annotation(
        source,
        student_sheet,
        tmp_path / "review-report.md",
    )

    for path in (market_sheet, student_sheet):
        with path.open(encoding="utf-8-sig", newline="") as sheet_file:
            reader = csv.DictReader(sheet_file)
            fields = reader.fieldnames
            row = next(reader)
        row["score"] = "2.5"
        row["reason"] = "The supplied scenario supports only a moderate conclusion."
        row["evidence_ids_json"] = "[]"
        row["human_checked"] = "false"
        with path.open("w", encoding="utf-8-sig", newline="") as sheet_file:
            writer = csv.DictWriter(sheet_file, fieldnames=fields)
            writer.writeheader()
            writer.writerow(row)

    combined = convert_annotation_sheet([market_sheet, student_sheet])

    assert len(combined) == 2
    assert {example["scenario_type"] for example in combined} == {
        "producthunt_market_reference",
        "synthetic_student_scenario",
    }
    assert all(example["human_checked"] is False for example in combined)


def test_converter_rejects_bad_market_reference_provenance(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "market.csv"
    build_annotation_sheet(source, sheet, idea_count=2)
    with sheet.open(encoding="utf-8-sig", newline="") as sheet_file:
        reader = csv.DictReader(sheet_file)
        fields = reader.fieldnames
        rows = list(reader)
    rows[0]["score"] = "3"
    rows[0]["reason"] = "The cited evidence supports this score."
    rows[0]["evidence_ids_json"] = "[]"
    idea = json.loads(rows[0]["idea_json"])
    idea["source_type"] = "synthetic_scenario"
    rows[0]["idea_json"] = json.dumps(idea)
    with sheet.open("w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match="market-reference provenance"):
        convert_annotation_sheet(sheet)


def test_converter_rejects_invalid_market_reference_url(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "market.csv"
    build_annotation_sheet(source, sheet, idea_count=2)
    with sheet.open(encoding="utf-8-sig", newline="") as sheet_file:
        reader = csv.DictReader(sheet_file)
        fields = reader.fieldnames
        rows = list(reader)
    rows[0]["score"] = "3"
    rows[0]["reason"] = "The cited evidence supports this score."
    rows[0]["evidence_ids_json"] = "[]"
    evidence = json.loads(rows[0]["evidence_json"])
    evidence[0]["url"] = "ftp://invalid.example/reference"
    rows[0]["evidence_json"] = json.dumps(evidence)
    with sheet.open("w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match="must be HTTP"):
        convert_annotation_sheet(sheet)


def test_converter_rejects_duplicate_example_ids(tmp_path):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "market.csv"
    build_annotation_sheet(source, sheet, idea_count=2)
    with sheet.open(encoding="utf-8-sig", newline="") as sheet_file:
        reader = csv.DictReader(sheet_file)
        fields = reader.fieldnames
        rows = list(reader)
    rows[0]["score"] = "3"
    rows[0]["reason"] = "The provided record supports a neutral assessment."
    rows[0]["evidence_ids_json"] = "[]"
    rows[1]["example_id"] = rows[0]["example_id"]
    with sheet.open("w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match="Duplicate example_id"):
        convert_annotation_sheet(sheet)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("score", "6", "label.score"),
        ("human_checked", "yes", "human_checked must be true or false"),
        ("reason", " ", "reason is blank"),
    ],
)
def test_converter_rejects_invalid_labels_and_review_status(
    tmp_path,
    field,
    value,
    message,
):
    source = tmp_path / "cards.json"
    source.write_text(json.dumps(_cards(2)), encoding="utf-8")
    sheet = tmp_path / "market.csv"
    build_annotation_sheet(source, sheet, idea_count=2)
    with sheet.open(encoding="utf-8-sig", newline="") as sheet_file:
        reader = csv.DictReader(sheet_file)
        fields = reader.fieldnames
        rows = list(reader)
    rows[0]["score"] = "3"
    rows[0]["reason"] = "The cited evidence supports this score."
    rows[0]["evidence_ids_json"] = "[]"
    rows[0][field] = value
    with sheet.open("w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match=message):
        convert_annotation_sheet(sheet)
