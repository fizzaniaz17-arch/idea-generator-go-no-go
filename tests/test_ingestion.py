import json

import pytest
from pydantic import ValidationError

from jobs.ingestion import ingest as ingest_module
from jobs.ingestion.ingest import (
    DEFAULT_SNAPSHOT_PATH,
    SnapshotError,
    ingest_cards,
    run_ingestion,
)
from services.scouts.src.connectors import ScoutClientError


def card(
    card_id="card_hackernews_1",
    source="hackernews",
    source_id="1",
    url="https://example.test/project",
    name="Example project",
):
    return {
        "id": card_id,
        "source_id": source_id,
        "name": name,
        "summary": "A public project",
        "stage": "discussion",
        "source": source,
        "url": url,
        "text": name,
        "fetched_at": "2026-12-02T00:00:00+00:00",
    }


class FakeToolClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def fetch(self, source, resource, parameters=None):
        self.calls.append((source, resource, parameters or {}))
        key = (source, resource, (parameters or {}).get("id"))
        response = self.responses[key]
        if isinstance(response, Exception):
            raise response
        return response


class FakeFetchResponse:
    def __init__(self, source, payload):
        self.source = source
        self.url = f"https://api.example.test/{source}"
        self.text = json.dumps(payload)
        self.fetched_at = "2026-12-02T00:00:00+00:00"


def test_ingestion_merges_repeated_runs_without_duplicate_cards(tmp_path):
    snapshot = tmp_path / "nested" / "cards.json"
    initial = card()
    added = card(
        card_id="card_github_team%2Fproject",
        source="github",
        source_id="team/project",
        url="https://example.test/project/",
        name="Same project from another platform",
    )

    first = ingest_cards([initial], snapshot)
    second = ingest_cards([initial, added], snapshot)
    third = ingest_cards([initial, added], snapshot)

    assert len(first) == 1
    assert len(second) == 2
    assert third == second
    assert json.loads(snapshot.read_text(encoding="utf-8")) == second


def test_ingestion_deduplicates_same_source_urls_but_keeps_other_sources(tmp_path):
    snapshot = tmp_path / "cards.json"
    cards = [
        card(card_id="card_hackernews_2", source_id="2", url="https://EXAMPLE.test/project/#top"),
        card(card_id="card_hackernews_1", source_id="1", url="https://example.test/project"),
        card(
            card_id="card_github_team%2Fproject",
            source="github",
            source_id="team/project",
            url="https://example.test/project",
        ),
    ]

    accepted = ingest_cards(cards, snapshot)

    assert [item["source"] for item in accepted] == ["github", "hackernews"]
    assert {item["id"] for item in accepted} == {
        "card_github_team%2Fproject",
        "card_hackernews_1",
    }


def test_ingestion_updates_existing_card_by_stable_id(tmp_path):
    snapshot = tmp_path / "cards.json"
    ingest_cards([card(name="Old summary")], snapshot)

    accepted = ingest_cards([card(name="Updated summary")], snapshot)

    assert len(accepted) == 1
    assert accepted[0]["name"] == "Updated summary"


def test_invalid_incoming_card_does_not_change_existing_snapshot(tmp_path):
    snapshot = tmp_path / "cards.json"
    existing = ingest_cards([card()], snapshot)
    invalid = {"id": "missing-required-fields"}

    with pytest.raises(ValidationError):
        ingest_cards([invalid], snapshot)

    assert json.loads(snapshot.read_text(encoding="utf-8")) == existing


def test_invalid_card_url_does_not_change_existing_snapshot(tmp_path):
    snapshot = tmp_path / "cards.json"
    existing = ingest_cards([card()], snapshot)

    with pytest.raises(ValueError, match="public HTTP"):
        ingest_cards([card(url="javascript:alert(1)")], snapshot)

    assert json.loads(snapshot.read_text(encoding="utf-8")) == existing


@pytest.mark.parametrize(
    "content",
    ["{", "{}", "null", '[{"id": "invalid"}]'],
)
def test_invalid_existing_snapshot_is_not_overwritten(tmp_path, content):
    snapshot = tmp_path / "cards.json"
    snapshot.write_text(content, encoding="utf-8")

    with pytest.raises(SnapshotError):
        ingest_cards([card()], snapshot)

    assert snapshot.read_text(encoding="utf-8") == content


def test_invalid_url_in_existing_snapshot_is_not_overwritten(tmp_path):
    snapshot = tmp_path / "cards.json"
    content = json.dumps([card(url="javascript:alert(1)")])
    snapshot.write_text(content, encoding="utf-8")

    with pytest.raises(SnapshotError, match="card schema"):
        ingest_cards([card()], snapshot)

    assert snapshot.read_text(encoding="utf-8") == content


def test_snapshot_replace_failure_preserves_previous_file_and_cleans_temp(
    tmp_path,
    monkeypatch,
):
    snapshot = tmp_path / "cards.json"
    previous = ingest_cards([card()], snapshot)

    def fail_replace(source, destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(ingest_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        ingest_cards([card(name="New card")], snapshot)

    assert json.loads(snapshot.read_text(encoding="utf-8")) == previous
    assert list(tmp_path.glob(".cards.json.*.tmp")) == []


def test_runner_collects_both_sources_and_reports_partial_failures(tmp_path):
    client = FakeToolClient(
        {
            ("hackernews", "topstories", None): FakeFetchResponse("hackernews", [1]),
            ("hackernews", "item", "1"): ScoutClientError("item temporarily unavailable"),
            ("github", "search_repositories", None): FakeFetchResponse(
                "github",
                {
                    "items": [
                        {
                            "full_name": "team/project",
                            "name": "project",
                            "description": "A public project",
                            "html_url": "https://github.com/team/project",
                            "language": "Python",
                            "stargazers_count": 12,
                            "forks_count": 2,
                            "archived": False,
                        }
                    ]
                },
            ),
        }
    )

    report = run_ingestion(
        client,
        "student project ideas",
        hackernews_limit=1,
        github_limit=1,
        output_path=tmp_path / "cards.json",
    )

    assert report.cards_by_source == {"github": 1}
    assert len(report.failures) == 1
    assert report.failures[0].source == "hackernews"
    assert report.failures[0].resource == "item:1"
    assert len(json.loads(report.snapshot_path.read_text(encoding="utf-8"))) == 1
    assert client.calls[-1] == (
        "github",
        "search_repositories",
        {"q": "student project ideas", "per_page": "1", "page": "1"},
    )


def test_runner_validates_query_before_making_network_calls(tmp_path):
    client = FakeToolClient({})

    with pytest.raises(ValueError, match="query must not be empty"):
        run_ingestion(client, "  ", output_path=tmp_path / "cards.json")

    assert client.calls == []


def test_runner_validates_both_limits_before_making_network_calls(tmp_path):
    client = FakeToolClient({})

    with pytest.raises(ValueError, match="GitHub limit must be between"):
        run_ingestion(
            client,
            "student projects",
            hackernews_limit=1,
            github_limit=101,
            output_path=tmp_path / "cards.json",
        )

    assert client.calls == []


def test_default_snapshot_path_is_repository_relative():
    assert DEFAULT_SNAPSHOT_PATH.name == "cards.snapshot.json"
    assert DEFAULT_SNAPSHOT_PATH.parent.name == "eval"
