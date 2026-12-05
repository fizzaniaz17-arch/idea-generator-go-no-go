import json

import pytest

from jobs.ingestion.collect_snapshot import (
    SnapshotCollectionError,
    collect_snapshot,
    write_snapshot,
)
from services.scouts.src.connectors import ScoutClientError


class StubResponse:
    def __init__(self, source, payload):
        self.source = source
        self.text = json.dumps(payload)
        self.url = "https://api.example.test/data"
        self.fetched_at = "2026-12-04T00:00:00+00:00"


class StubToolClient:
    def __init__(self):
        self.calls = []
        self.producthunt_page = 0

    def fetch(self, source, resource, parameters=None):
        parameters = parameters or {}
        self.calls.append((source, resource, parameters))
        if source == "producthunt":
            self.producthunt_page += 1
            page_number = self.producthunt_page
            payload = {
                "data": {
                    "posts": {
                        "edges": [
                            {
                                "node": {
                                    "id": f"ph-{page_number}",
                                    "name": "Product Hunt idea",
                                    "tagline": "A useful launched product",
                                    "description": "More product context.",
                                    "url": (
                                        "https://www.producthunt.com/products/"
                                        f"ph-{page_number}"
                                    ),
                                    "createdAt": "2026-12-01T00:00:00Z",
                                    "votesCount": 12,
                                }
                            }
                        ],
                        "pageInfo": {
                            "hasNextPage": page_number == 1,
                            "endCursor": "ph-cursor-1" if page_number == 1 else None,
                        },
                    }
                }
            }
        elif source == "hackernews" and resource == "topstories":
            payload = [101]
        elif source == "hackernews":
            payload = {
                "id": 101,
                "type": "story",
                "title": "Hacker News idea",
                "url": "https://example.org/hn-project",
            }
        else:
            payload = {
                "items": [
                    {
                        "full_name": "team/gh-project",
                        "name": "GitHub idea",
                        "description": "A public open-source product.",
                        "html_url": "https://github.com/team/gh-project",
                    }
                ]
            }
        return StubResponse(source, payload)


class ResumableToolClient(StubToolClient):
    def __init__(self, *, fail_on_cursor):
        super().__init__()
        self.fail_on_cursor = fail_on_cursor

    def fetch(self, source, resource, parameters=None):
        parameters = parameters or {}
        if source == "producthunt" and parameters.get("after") == "ph-cursor-1":
            self.calls.append((source, resource, parameters))
            if self.fail_on_cursor:
                raise ScoutClientError("simulated rate limit")
            return StubResponse(
                source,
                {
                    "data": {
                        "posts": {
                            "edges": [
                                {
                                    "node": {
                                        "id": "ph-2",
                                        "name": "Second Product Hunt idea",
                                        "tagline": "Another useful product",
                                        "description": "More product context.",
                                        "url": (
                                            "https://www.producthunt.com/products/ph-2"
                                        ),
                                        "createdAt": "2026-12-01T00:00:00Z",
                                        "votesCount": 8,
                                    }
                                }
                            ],
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                        }
                    }
                },
            )
        return super().fetch(source, resource, parameters)


class HNFailureToolClient(StubToolClient):
    def fetch(self, source, resource, parameters=None):
        if source == "hackernews" and resource == "topstories":
            self.calls.append((source, resource, parameters or {}))
            raise ScoutClientError("simulated robots policy failure")
        return super().fetch(source, resource, parameters)


def test_collect_snapshot_requires_three_sources_and_writes_json_array(tmp_path):
    client = StubToolClient()

    cards, warnings = collect_snapshot(client, target_cards=4)
    output = tmp_path / "snapshot.json"
    written = write_snapshot(cards, output)

    saved_cards = json.loads(output.read_text(encoding="utf-8"))
    assert written == 4
    assert sum(card["source"] == "producthunt" for card in saved_cards) == 2
    assert {card["source"] for card in saved_cards} == {
        "hackernews",
        "github",
        "producthunt",
    }
    assert warnings == []
    assert client.calls[0][0:2] == ("producthunt", "posts")
    assert client.calls[-1] == (
        "producthunt",
        "posts",
        {"first": "1", "after": "ph-cursor-1"},
    )


def test_collect_snapshot_resumes_from_checkpoint_without_refetching_sources(tmp_path):
    checkpoint = tmp_path / "snapshot.checkpoint.json"
    first_client = ResumableToolClient(fail_on_cursor=True)

    with pytest.raises(SnapshotCollectionError, match="simulated rate limit"):
        collect_snapshot(
            first_client,
            target_cards=4,
            checkpoint_path=checkpoint,
        )

    saved = json.loads(checkpoint.read_text(encoding="utf-8"))
    assert saved["producthunt_cursor"] == "ph-cursor-1"
    assert set(saved["completed_stages"]) == {
        "producthunt_initial",
        "hackernews",
        "github",
    }

    with pytest.raises(ValueError, match="use --resume"):
        collect_snapshot(
            ResumableToolClient(fail_on_cursor=False),
            target_cards=4,
            checkpoint_path=checkpoint,
        )

    with pytest.raises(ValueError, match="settings do not match"):
        collect_snapshot(
            ResumableToolClient(fail_on_cursor=False),
            target_cards=5,
            checkpoint_path=checkpoint,
            resume=True,
        )

    resumed_client = ResumableToolClient(fail_on_cursor=False)
    cards, warnings = collect_snapshot(
        resumed_client,
        target_cards=4,
        checkpoint_path=checkpoint,
        resume=True,
    )

    assert len(cards) == 4
    assert {card.source for card in cards} == {
        "hackernews",
        "github",
        "producthunt",
    }
    assert warnings == []
    assert resumed_client.calls == [
        ("producthunt", "posts", {"first": "1", "after": "ph-cursor-1"})
    ]


def test_resume_retries_source_stage_without_saved_cards(tmp_path):
    checkpoint = tmp_path / "snapshot.checkpoint.json"

    with pytest.raises(SnapshotCollectionError, match="Collected 3 unique cards"):
        collect_snapshot(
            HNFailureToolClient(),
            target_cards=4,
            checkpoint_path=checkpoint,
        )

    resumed_client = StubToolClient()
    resumed_client.producthunt_page = 1
    cards, warnings = collect_snapshot(
        resumed_client,
        target_cards=4,
        checkpoint_path=checkpoint,
        resume=True,
    )

    assert {card.source for card in cards} == {
        "hackernews",
        "github",
        "producthunt",
    }
    assert len(cards) == 4
    assert warnings == []
    assert any(call[0:2] == ("hackernews", "topstories") for call in resumed_client.calls)


def test_collect_snapshot_fails_without_target_or_three_source_coverage():
    with pytest.raises(ValueError, match="at least 3"):
        collect_snapshot(StubToolClient(), target_cards=2)

    with pytest.raises(SnapshotCollectionError, match="Collected 4 unique cards"):
        collect_snapshot(StubToolClient(), target_cards=5)
