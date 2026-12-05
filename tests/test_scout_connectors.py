import json

import httpx
import pytest

from services.scouts.src.connectors import (
    GitHubScout,
    HackerNewsScout,
    HTTPM5Client,
    ProductHuntScout,
    ScoutClientError,
)


class StubToolClient:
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


class StubResponse:
    def __init__(self, source, text, url="https://api.example.test/data"):
        self.source = source
        self.text = text
        self.url = url
        self.fetched_at = "2026-12-02T00:00:00+00:00"


def response(source, data):
    return StubResponse(source, json.dumps(data))


def test_hackernews_scout_normalizes_story_and_preserves_provenance():
    client = StubToolClient(
        {
            ("hackernews", "topstories", None): response("hackernews", [42]),
            ("hackernews", "item", "42"): response(
                "hackernews",
                {
                    "id": 42,
                    "type": "story",
                    "title": "Useful project",
                    "text": "<p>Public teams need a faster workflow.</p><script>hidden</script>",
                    "url": "https://example.org/project",
                    "score": 17,
                    "descendants": 4,
                    "by": "author",
                },
            ),
        }
    )

    result = HackerNewsScout(client).collect(limit=1)

    assert len(result.cards) == 1
    card = result.cards[0]
    assert card.id == "card_hackernews_42"
    assert card.source_id == "42"
    assert card.source == "hackernews"
    assert card.name == "Useful project"
    assert card.summary == "Public teams need a faster workflow."
    assert "hidden" not in card.text
    assert card.url == "https://example.org/project"
    assert card.metadata["score"] == 17
    assert result.failures == ()


def test_hackernews_scout_keeps_successes_when_one_item_fails():
    client = StubToolClient(
        {
            ("hackernews", "topstories", None): response("hackernews", [1, 2]),
            ("hackernews", "item", "1"): response(
                "hackernews",
                {"id": 1, "type": "story", "title": "First"},
            ),
            ("hackernews", "item", "2"): ScoutClientError("temporary M5 failure"),
        }
    )

    result = HackerNewsScout(client).collect(limit=2)

    assert [card.source_id for card in result.cards] == ["1"]
    assert len(result.failures) == 1
    assert result.failures[0].resource == "item:2"


def test_hackernews_scout_rejects_an_item_that_does_not_match_its_requested_id():
    client = StubToolClient(
        {
            ("hackernews", "topstories", None): response("hackernews", [1]),
            ("hackernews", "item", "1"): response(
                "hackernews",
                {"id": 2, "type": "story", "title": "Mismatched item"},
            ),
        }
    )

    result = HackerNewsScout(client).collect(limit=1)

    assert not result.cards
    assert len(result.failures) == 1
    assert "does not match requested ID" in result.failures[0].message


def test_hackernews_scout_reports_invalid_story_list_and_json():
    invalid_list = StubToolClient(
        {("hackernews", "topstories", None): response("hackernews", {"ids": [1]})}
    )
    invalid_json = StubToolClient(
        {("hackernews", "topstories", None): StubResponse("hackernews", "{")}
    )

    assert not HackerNewsScout(invalid_list).collect().cards
    assert "invalid story ID list" in HackerNewsScout(invalid_list).collect().failures[0].message
    assert "invalid JSON" in HackerNewsScout(invalid_json).collect().failures[0].message


def test_hackernews_scout_returns_an_empty_batch_for_no_stories():
    client = StubToolClient(
        {("hackernews", "topstories", None): response("hackernews", [])}
    )

    result = HackerNewsScout(client).collect()

    assert result.cards == ()
    assert result.failures == ()
    assert client.calls == [("hackernews", "topstories", {})]


def test_hackernews_scout_paginates_story_ids_by_offset():
    client = StubToolClient(
        {
            ("hackernews", "topstories", None): response(
                "hackernews",
                [10, 11, 12],
            ),
            ("hackernews", "item", "11"): response(
                "hackernews",
                {"id": 11, "type": "story", "title": "Second story"},
            ),
            ("hackernews", "item", "12"): response(
                "hackernews",
                {"id": 12, "type": "story", "title": "Third story"},
            ),
        }
    )

    second = HackerNewsScout(client).collect(limit=1, offset=1)
    third = HackerNewsScout(client).collect(limit=2, offset=2)

    assert [card.source_id for card in second.cards] == ["11"]
    assert second.has_more
    assert [card.source_id for card in third.cards] == ["12"]
    assert not third.has_more


def test_hackernews_scout_rejects_invalid_offset():
    with pytest.raises(ValueError, match="offset must be a non-negative integer"):
        HackerNewsScout(StubToolClient({})).collect(offset=-1)


def test_hackernews_scout_skips_non_story_and_unsafe_url():
    client = StubToolClient(
        {
            ("hackernews", "topstories", None): response("hackernews", [1, 2]),
            ("hackernews", "item", "1"): response(
                "hackernews",
                {"id": 1, "type": "comment", "title": "Not a story"},
            ),
            ("hackernews", "item", "2"): response(
                "hackernews",
                {
                    "id": 2,
                    "type": "story",
                    "title": "Safe fallback",
                    "url": "javascript:alert(1)",
                },
            ),
        }
    )

    result = HackerNewsScout(client).collect(limit=2)

    assert len(result.cards) == 1
    assert result.cards[0].url == "https://news.ycombinator.com/item?id=2"


def test_hackernews_scout_enforces_limit():
    client = StubToolClient({})

    with pytest.raises(ValueError, match="limit must be between"):
        HackerNewsScout(client).collect(limit=101)
    assert client.calls == []


def test_github_scout_normalizes_repositories_and_sends_bounded_search():
    client = StubToolClient(
        {
            ("github", "search_repositories", None): response(
                "github",
                {
                    "items": [
                        {
                            "full_name": "team/project",
                            "name": "project",
                            "description": "Open workflow toolkit",
                            "html_url": "https://github.com/team/project",
                            "language": "Python",
                            "stargazers_count": 123,
                            "forks_count": 9,
                            "archived": False,
                        }
                    ]
                },
            )
        }
    )

    result = GitHubScout(client).collect("workflow automation", limit=1, page=2)

    assert len(result.cards) == 1
    assert result.has_more
    card = result.cards[0]
    assert card.id == "card_github_team%2Fproject"
    assert card.source_id == "team/project"
    assert card.source == "github"
    assert card.summary == "Open workflow toolkit"
    assert card.metadata["language"] == "Python"
    assert card.metadata["stargazers_count"] == 123
    assert client.calls == [
        (
            "github",
            "search_repositories",
            {"q": "workflow automation", "per_page": "1", "page": "2"},
        )
    ]


def test_github_scout_reports_invalid_payload_and_partial_items():
    invalid_payload = StubToolClient(
        {("github", "search_repositories", None): response("github", {"total_count": 1})}
    )
    invalid_items = StubToolClient(
        {
            ("github", "search_repositories", None): response(
                "github",
                {
                    "items": [
                        {"full_name": "broken"},
                        {
                            "full_name": "team/good",
                            "name": "good",
                            "description": None,
                            "html_url": "https://github.com/team/good",
                        },
                    ]
                },
            )
        }
    )

    result_invalid = GitHubScout(invalid_payload).collect("test")
    result_partial = GitHubScout(invalid_items).collect("test")

    assert not result_invalid.cards
    assert "invalid repository list" in result_invalid.failures[0].message
    assert [card.source_id for card in result_partial.cards] == ["team/good"]
    assert len(result_partial.failures) == 1


def test_github_scout_returns_an_empty_batch_for_no_matches():
    client = StubToolClient(
        {("github", "search_repositories", None): response("github", {"items": []})}
    )

    result = GitHubScout(client).collect("no matching projects")

    assert result.cards == ()
    assert result.failures == ()


def test_github_scout_rejects_empty_query_and_invalid_limit():
    scout = GitHubScout(StubToolClient({}))
    with pytest.raises(ValueError, match="query must not be empty"):
        scout.collect("  ")
    with pytest.raises(ValueError, match="limit must be between"):
        scout.collect("topic", limit=0)


def test_producthunt_scout_normalizes_posts_and_preserves_page_cursor():
    client = StubToolClient(
        {
            ("producthunt", "posts", None): response(
                "producthunt",
                {
                    "data": {
                        "posts": {
                            "edges": [
                                {
                                    "node": {
                                        "id": "12345",
                                        "name": "Useful project",
                                        "tagline": "A workflow for small teams",
                                        "description": "More product context",
                                        "url": "https://www.producthunt.com/products/useful-project",
                                        "createdAt": "2026-01-02T00:00:00Z",
                                        "votesCount": 17,
                                    }
                                }
                            ],
                            "pageInfo": {
                                "hasNextPage": True,
                                "endCursor": "next-page-cursor",
                            },
                        }
                    }
                },
            )
        }
    )

    result = ProductHuntScout(client).collect(limit=1, after="previous-cursor")

    assert len(result.cards) == 1
    card = result.cards[0]
    assert card.id == "card_producthunt_12345"
    assert card.source_id == "12345"
    assert card.source == "producthunt"
    assert card.name == "Useful project"
    assert card.summary == "A workflow for small teams"
    assert card.metadata == {
        "created_at": "2026-01-02T00:00:00Z",
        "votes_count": 17,
    }
    assert result.next_cursor == "next-page-cursor"
    assert result.failures == ()
    assert client.calls == [
        (
            "producthunt",
            "posts",
            {"first": "1", "after": "previous-cursor"},
        )
    ]


def test_producthunt_scout_reports_graphql_and_bad_post_errors():
    graphql_error = StubToolClient(
        {
            ("producthunt", "posts", None): response(
                "producthunt",
                {"errors": [{"message": "API rejected the query"}]},
            )
        }
    )
    invalid_post = StubToolClient(
        {
            ("producthunt", "posts", None): response(
                "producthunt",
                {
                    "data": {
                        "posts": {
                            "edges": [{"node": {"id": 1, "name": "No public URL"}}],
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        }
                    }
                },
            )
        }
    )

    graphql_result = ProductHuntScout(graphql_error).collect()
    invalid_result = ProductHuntScout(invalid_post).collect()

    assert not graphql_result.cards
    assert "GraphQL errors" in graphql_result.failures[0].message
    assert not invalid_result.cards
    assert "invalid public URL" in invalid_result.failures[0].message


def test_http_m5_client_posts_the_fixed_fetch_contract():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "source": "hackernews",
                "url": "https://hacker-news.firebaseio.com/v0/topstories.json",
                "status_code": 200,
                "content_type": "application/json",
                "text": "[1,2]",
                "cache_hit": False,
                "fetched_at": "2026-12-02T00:00:00+00:00",
            },
        )

    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    result = client.fetch("hackernews", "topstories")

    assert requests[0].url == "http://tools:8000/fetch"
    assert requests[0].read() == b'{"source":"hackernews","resource":"topstories","parameters":{}}'
    assert result.text == "[1,2]"


def test_http_m5_client_surfaces_upstream_and_contract_failures():
    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(502, json={"detail": "upstream failed"})
            )
        ),
    )
    with pytest.raises(ScoutClientError, match="M5 fetch request failed"):
        client.fetch("github", "search_repositories", {"q": "test"})

    invalid_contract = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[]))
        ),
    )
    with pytest.raises(ScoutClientError, match="does not match the fetch contract"):
        invalid_contract.fetch("github", "search_repositories", {"q": "test"})


def test_http_m5_client_preserves_safe_policy_error_details():
    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    503,
                    json={"detail": "Product Hunt API access token is not configured"},
                )
            )
        ),
    )

    with pytest.raises(
        ScoutClientError,
        match="HTTP 503: Product Hunt API access token is not configured",
    ):
        client.fetch("producthunt", "posts", {"first": "1"})


def test_http_m5_client_retries_rate_limit_after_server_reset(monkeypatch):
    requests = []
    delays = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "3"},
                json={"detail": "Upstream rate limit exceeded"},
            )
        return httpx.Response(
            200,
            json={
                "source": "producthunt",
                "url": "https://api.producthunt.com/v2/api/graphql",
                "status_code": 200,
                "content_type": "application/json",
                "text": '{"data":{"posts":{"edges":[]}}}',
                "cache_hit": False,
                "fetched_at": "2026-12-05T00:00:00+00:00",
            },
        )

    monkeypatch.setattr("services.scouts.src.connectors.time.sleep", delays.append)
    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    result = client.fetch("producthunt", "posts", {"first": "1"})

    assert len(requests) == 2
    assert delays == [3]
    assert result.source == "producthunt"


def test_http_m5_client_does_not_exceed_rate_limit_wait_cap(monkeypatch):
    delays = []
    monkeypatch.setattr("services.scouts.src.connectors.time.sleep", delays.append)
    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    429,
                    headers={"Retry-After": "901"},
                    json={"detail": "Upstream rate limit exceeded"},
                )
            )
        ),
    )

    with pytest.raises(ScoutClientError, match="HTTP 429"):
        client.fetch("producthunt", "posts", {"first": "1"})

    assert delays == []


def test_http_m5_client_rejects_response_from_a_different_source():
    client = HTTPM5Client(
        "http://tools:8000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    json={
                        "source": "hackernews",
                        "url": "https://example.test/data",
                        "text": "[]",
                        "fetched_at": "2026-12-02T00:00:00+00:00",
                    },
                )
            )
        ),
    )

    with pytest.raises(ScoutClientError, match="source does not match"):
        client.fetch("github", "search_repositories", {"q": "test"})
