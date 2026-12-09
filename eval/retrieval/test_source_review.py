import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from eval.retrieval.source_derived.prepare_source_review import (
    DEFAULT_OUTPUT_PATH,
    REVIEW_FIELDS,
    build_manifest,
    build_review_rows,
    load_source_decisions,
    load_source_queries,
    verify_seed_cards,
    write_review_files,
)
from services.kb.src.main import CardRecord, search

EVALUATION_DIR = Path(__file__).resolve().parent / "source_derived"


def _card(
    card_id: str,
    *,
    name: str,
    summary: str,
    text: str,
    source: str = "github",
) -> CardRecord:
    return CardRecord(
        id=card_id,
        source_id=card_id.removeprefix("card_"),
        name=name,
        summary=summary,
        problem="",
        customer="",
        stage="launched",
        source=source,
        url=f"https://example.test/{card_id}",
        text=text,
        fetched_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


def test_approved_source_queries_have_exact_ids_text_and_seed_mappings():
    queries = load_source_queries()
    expected_seeds = {
        "source-q001": "card_github_microsoft%2FPowerToys",
        "source-q002": "card_github_shadcn-ui%2Fui",
        "source-q003": "card_github_langflow-ai%2Flangflow",
        "source-q004": "card_github_jlevy%2Fthe-art-of-command-line",
        "source-q005": "card_github_f%2Fprompts.chat",
        "source-q006": "card_github_avelino%2Fawesome-go",
        "source-q007": "card_github_kubernetes%2Fkubernetes",
        "source-q008": "card_hackernews_50764457",
        "source-q009": "card_hackernews_50748168",
        "source-q010": "card_hackernews_50742379",
        "source-q011": "card_hackernews_50770970",
        "source-q012": "card_github_tensorflow%2Ftensorflow",
        "source-q013": "card_github_x1xhlol%2Fsystem-prompts-and-models-of-ai-tools",
        "source-q014": "card_github_earendil-works%2Fpi",
        "source-q015": "card_producthunt_1344060",
        "source-q016": "card_producthunt_1330650",
        "source-q017": "card_producthunt_1332337",
        "source-q018": "card_producthunt_1335457",
        "source-q019": "card_producthunt_1334590",
    }

    assert len(queries) == 19
    assert len({query["query_id"] for query in queries}) == 19
    assert "source-q020" not in {query["query_id"] for query in queries}
    assert {query["query_id"]: query["source_card_id"] for query in queries} == expected_seeds
    assert queries[17]["query"] == (
        "Is there a tool that turns photos of an item into a ready-to-paste eBay listing?"
    )


def test_all_twenty_decisions_are_preserved_with_q020_rejected():
    queries = load_source_queries()
    decisions = load_source_decisions(queries=queries)
    rejected = [decision for decision in decisions if decision["status"] == "rejected"]
    q018 = json.loads(
        (EVALUATION_DIR / "source-query-decisions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()[17]
    )

    assert len(decisions) == 20
    assert len(rejected) == 1
    assert rejected[0]["query_id"] == "source-q020"
    assert rejected[0]["source_card_id"] == "card_producthunt_1343509"
    assert "not confirmed as the same source" in rejected[0]["rationale"]
    assert decisions[17]["decision"] == "approved with revision"
    assert q018["original_query"].endswith("ready-to-post eBay listing?")


def test_source_query_loader_rejects_missing_duplicate_or_rejected_queries(tmp_path):
    path = tmp_path / "source-queries.jsonl"
    record = {
        "query_id": "source-q001",
        "query": "example",
        "source_card_id": "card_seed",
    }
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected exactly 19"):
        load_source_queries(path, repository_root=tmp_path)

    records = [record] * 19
    path.write_text(
        "".join(json.dumps(item) + "\n" for item in records),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate query ID"):
        load_source_queries(path, repository_root=tmp_path)


def test_missing_seed_detection_names_query_and_seed():
    query = {
        "query_id": "source-q001",
        "query": "missing seed",
        "source_card_id": "card_missing",
    }
    with pytest.raises(
        ValueError,
        match=r"source-q001=card_missing",
    ):
        verify_seed_cards([_card("card_present", name="present", summary="", text="")], [query])


def test_retrieval_rank_source_metadata_and_blank_annotations_are_preserved():
    cards = [
        _card(
            "card_beta",
            name="Volunteer availability",
            summary="Matches volunteer availability to open shifts.",
            text="Volunteer availability and shift scheduling.",
            source="hackernews",
        ),
        _card(
            "card_alpha",
            name="Volunteer shift matcher",
            summary="Matches volunteer availability to open shifts.",
            text="Volunteer availability and shift scheduling.",
        ),
    ]
    queries = [
        {
            "query_id": "source-q001",
            "query": "volunteer shift scheduling",
            "source_card_id": "card_alpha",
        }
    ]

    expected = search(
        {"query": queries[0]["query"], "limit": 5},
        cards=cards,
        retrieved_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )["items"]
    rows = build_review_rows(
        cards,
        queries,
        retrieved_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )

    assert [row["retrieval_rank"] for row in rows] == ["1", "2"]
    assert rows[0]["card_id"] == "card_alpha"
    assert rows[0]["seed_card_id"] == "card_alpha"
    assert rows[0]["source_type"] == "github"
    assert rows[0]["retrieval_score"] == str(expected[0]["score"])
    assert rows[0]["retrieval_evidence_id"].startswith("card_alpha#c")
    assert rows[0]["retrieval_quote"]
    for row in rows:
        assert row["evidence_quote"] == ""
        assert row["relevance_label"] == ""
        assert row["reviewer"] == ""
        assert row["review_date"] == ""
        assert row["rationale"] == ""


def test_default_output_is_separate_from_existing_root_review_packet():
    assert DEFAULT_OUTPUT_PATH == EVALUATION_DIR / "source-derived-review.csv"
    assert DEFAULT_OUTPUT_PATH != EVALUATION_DIR.parent / "source-derived-review.csv"


def test_manifest_hashes_counts_and_review_status_are_reproducible(tmp_path):
    repository = tmp_path / "repo"
    evaluation = repository / "eval" / "retrieval" / "source_derived"
    evaluation.mkdir(parents=True)
    cards_path = repository / "cards.json"
    queries_path = evaluation / "source-queries.jsonl"
    decisions_path = evaluation / "source-query-decisions.jsonl"
    cards_path.write_text("[]", encoding="utf-8")
    queries_path.write_text("query\n", encoding="utf-8")
    decisions_path.write_text("decision\n", encoding="utf-8")
    cards = [_card("card_alpha", name="Volunteer shift", summary="", text="")]
    queries = [
        {
            "query_id": "source-q001",
            "query": "volunteer shift",
            "source_card_id": "card_alpha",
        }
    ]
    decisions = [
        {
            "query_id": f"source-q{index:03d}",
            "status": "approved" if index < 20 else "rejected",
            "decision": "approved as written",
            "query": "test",
            "source_card_id": f"card_{index}",
            "rationale": "reviewed",
        }
        for index in range(1, 21)
    ]
    rows = [
        {
            "query_id": "source-q001",
            "query_text": "volunteer shift",
            "seed_card_id": "card_alpha",
            "card_id": "card_alpha",
            "source_id": "alpha",
            "source_type": "github",
            "source_name": "Volunteer shift",
            "source_summary": "Matches volunteer shifts.",
            "source_url": "https://example.test/alpha",
            "retrieval_rank": "1",
            "retrieval_score": "0.5",
            "relevance_label": "",
            "reviewer": "",
            "review_date": "",
            "rationale": "",
        }
    ]
    timestamp = datetime(2026, 12, 9, tzinfo=timezone.utc)

    first = build_manifest(
        cards_path=cards_path,
        queries_path=queries_path,
        decisions_path=decisions_path,
        cards=cards,
        queries=queries,
        decisions=decisions,
        rows=rows,
        limit=5,
        retrieved_at=timestamp,
        repository_root=repository,
    )
    second = build_manifest(
        cards_path=cards_path,
        queries_path=queries_path,
        decisions_path=decisions_path,
        cards=cards,
        queries=queries,
        decisions=decisions,
        rows=rows,
        limit=5,
        retrieved_at=timestamp,
        repository_root=repository,
    )

    assert first == second
    assert first["query_count"] == 1
    assert first["approved_query_count"] == 19
    assert first["rejected_query_count"] == 1
    assert first["candidate_count"] == 1
    assert first["missing_seed_ids"] == []
    assert first["retrieval_settings"]["limit_per_query"] == 5
    assert first["review_status"] == "pending_manual_annotation"
    assert first["relevance_labels_assigned"] == 0
    assert first["query_set_status"] == "approved_and_frozen"
    assert first["preparation_status"] == "complete"
    assert first["preparation_validation"]["status"] == "passed_allow_pending"
    assert first["human_review_status"] == "not_started"
    assert first["human_annotation_count"] == 0
    assert first["strict_annotation_validation_status"] == "not_run"
    assert first["final_evaluation_status"] == "not_run_pending_human_review"
    assert first["metrics_status"] == "not_calculated"
    assert first["metrics"] == {
        "precision_at_5": None,
        "ndcg_at_5": None,
    }


def test_writer_refuses_to_overwrite_existing_review_files(tmp_path):
    repository = tmp_path / "repo"
    repository.mkdir()
    output = repository / "review.csv"
    manifest_path = repository / "review.manifest.json"
    output.write_text("preserve this review\n", encoding="utf-8")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        write_review_files(
            output_path=output,
            manifest_path=manifest_path,
            rows=[],
            manifest={},
            repository_root=repository,
        )

    assert output.read_text(encoding="utf-8") == "preserve this review\n"
    assert not manifest_path.exists()


def test_review_csv_schema_has_required_evidence_and_annotation_fields():
    assert {
        "query_id",
        "query_text",
        "seed_card_id",
        "card_id",
        "source_id",
        "source_type",
        "source_name",
        "source_summary",
        "source_url",
        "retrieval_rank",
        "retrieval_score",
        "retrieved_at",
        "fetched_at",
        "evidence_quote",
        "relevance_label",
        "reviewer",
        "review_date",
        "rationale",
    }.issubset(REVIEW_FIELDS)
    assert len(REVIEW_FIELDS) == len(set(REVIEW_FIELDS))
