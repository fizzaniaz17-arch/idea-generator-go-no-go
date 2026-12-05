import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal, Protocol
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, Field

MAX_ITEMS_PER_SOURCE = 100
MAX_M5_RETRY_AFTER_SECONDS = 900
MAX_M5_RATE_LIMIT_RETRIES = 1


class FetchResponse(Protocol):
    @property
    def source(self) -> str: ...

    @property
    def url(self) -> str: ...

    @property
    def text(self) -> str: ...

    @property
    def fetched_at(self) -> str: ...


class ToolClient(Protocol):
    def fetch(
        self,
        source: str,
        resource: str,
        parameters: dict[str, str] | None = None,
    ) -> FetchResponse: ...


class ScoutClientError(Exception):
    pass


class HTTPM5Client:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 10.0,
        client: httpx.Client | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch(
        self,
        source: str,
        resource: str,
        parameters: dict[str, str] | None = None,
    ) -> FetchResponse:
        rate_limit_retries = 0
        try:
            while True:
                response = self._client.post(
                    f"{self._base_url}/fetch",
                    json={
                        "source": source,
                        "resource": resource,
                        "parameters": parameters or {},
                    },
                )
                if (
                    response.status_code == 429
                    and rate_limit_retries < MAX_M5_RATE_LIMIT_RETRIES
                ):
                    retry_after = response.headers.get("retry-after")
                    try:
                        delay = int(retry_after) if retry_after is not None else -1
                    except ValueError:
                        delay = -1
                    if 0 <= delay <= MAX_M5_RETRY_AFTER_SECONDS:
                        time.sleep(delay)
                        rate_limit_retries += 1
                        continue
                response.raise_for_status()
                payload = response.json()
                break
        except httpx.HTTPStatusError as error:
            detail = f"M5 fetch request failed with HTTP {error.response.status_code}"
            try:
                error_payload = error.response.json()
            except ValueError:
                error_payload = None
            if (
                isinstance(error_payload, dict)
                and isinstance(error_payload.get("detail"), str)
            ):
                detail += f": {error_payload['detail']}"
            raise ScoutClientError(detail) from error
        except httpx.HTTPError as error:
            raise ScoutClientError("M5 fetch request failed") from error
        except ValueError as error:
            raise ScoutClientError("M5 returned an invalid response") from error

        if not isinstance(payload, dict) or not all(
            isinstance(payload.get(key), str)
            for key in ("source", "url", "text", "fetched_at")
        ):
            raise ScoutClientError("M5 response does not match the fetch contract")
        if payload["source"] != source:
            raise ScoutClientError("M5 response source does not match the request")
        return FetchPayload(
            source=payload["source"],
            url=payload["url"],
            text=payload["text"],
            fetched_at=payload["fetched_at"],
        )


@dataclass(frozen=True)
class FetchPayload:
    source: str
    url: str
    text: str
    fetched_at: str


class IdeaCard(BaseModel):
    id: str
    source_id: str
    name: str = Field(min_length=1)
    summary: str
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list)
    stage: str
    source: Literal["hackernews", "github", "producthunt"]
    url: str
    text: str
    fetched_at: str
    metadata: dict[str, str | int | bool | None] = Field(default_factory=dict)


@dataclass(frozen=True)
class ScoutFailure:
    resource: str
    message: str


@dataclass(frozen=True)
class ScoutResult:
    source: Literal["hackernews", "github", "producthunt"]
    cards: tuple[IdeaCard, ...]
    failures: tuple[ScoutFailure, ...]
    next_cursor: str | None = None
    has_more: bool = False


class _VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._hidden_depth = 0
        self._parts: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.lower() in {"script", "style"}:
            self._hidden_depth += 1
        elif tag.lower() == "p" and self._parts:
            self._parts.append("\n")
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._hidden_depth:
            self._hidden_depth -= 1
        elif tag.lower() == "p" and self._parts:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self._parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self._parts).split())


def _decode_json(response: FetchResponse, resource: str) -> object:
    try:
        return json.loads(response.text)
    except json.JSONDecodeError as error:
        raise ScoutClientError(f"M5 returned invalid JSON for {resource}") from error


def _valid_external_url(value: object, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    try:
        parsed = urlsplit(value)
    except ValueError:
        return fallback
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return fallback
    return value


def _stable_id(source: str, source_id: str) -> str:
    if not source_id:
        raise ValueError("Source record has no usable stable identifier")
    return f"card_{source}_{quote(source_id, safe='')}"


class HackerNewsScout:
    def __init__(self, tool_client: ToolClient):
        self._tool_client = tool_client

    def collect(self, limit: int = 20, offset: int = 0) -> ScoutResult:
        _validate_limit(limit)
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be a non-negative integer")
        failures: list[ScoutFailure] = []
        cards: list[IdeaCard] = []
        try:
            stories_response = self._tool_client.fetch("hackernews", "topstories")
            story_ids = _decode_json(stories_response, "topstories")
            if not isinstance(story_ids, list) or not all(
                isinstance(story_id, int) and not isinstance(story_id, bool) and story_id > 0
                for story_id in story_ids
            ):
                raise ScoutClientError("Hacker News returned an invalid story ID list")
        except ScoutClientError as error:
            return ScoutResult(
                source="hackernews",
                cards=(),
                failures=(ScoutFailure("topstories", str(error)),),
            )

        unique_story_ids = list(dict.fromkeys(story_ids))
        story_ids_to_fetch = unique_story_ids[offset : offset + limit]
        has_more = offset + len(story_ids_to_fetch) < len(unique_story_ids)
        for story_id in story_ids_to_fetch:
            resource = f"item:{story_id}"
            try:
                item_response = self._tool_client.fetch(
                    "hackernews",
                    "item",
                    {"id": str(story_id)},
                )
                item = _decode_json(item_response, resource)
                if not isinstance(item, dict) or item.get("id") != story_id:
                    raise ScoutClientError("Hacker News item does not match requested ID")
                card = self._card_from_item(item, item_response.fetched_at)
                if card is not None:
                    cards.append(card)
            except ScoutClientError as error:
                failures.append(ScoutFailure(resource, str(error)))
            except ValueError as error:
                failures.append(ScoutFailure(resource, str(error)))

        return ScoutResult(
            "hackernews",
            tuple(cards),
            tuple(failures),
            has_more=has_more,
        )

    @staticmethod
    def _card_from_item(item: object, fetched_at: str) -> IdeaCard | None:
        if not isinstance(item, dict):
            raise ScoutClientError("Hacker News returned an invalid item")
        if item.get("deleted") or item.get("dead") or item.get("type") != "story":
            return None

        story_id = item.get("id")
        title = item.get("title")
        if not isinstance(story_id, int) or isinstance(story_id, bool) or story_id <= 0:
            raise ScoutClientError("Hacker News story has an invalid ID")
        if not isinstance(title, str) or not title.strip():
            raise ScoutClientError("Hacker News story has no title")

        html_text = item.get("text", "")
        if not isinstance(html_text, str):
            html_text = ""
        parser = _VisibleTextParser()
        parser.feed(html_text)
        description = parser.text()
        text = "\n".join(part for part in (title.strip(), description) if part)
        story_url = _valid_external_url(
            item.get("url"),
            f"https://news.ycombinator.com/item?id={story_id}",
        )
        return IdeaCard(
            id=_stable_id("hackernews", str(story_id)),
            source_id=str(story_id),
            name=title.strip(),
            summary=description or title.strip(),
            stage="discussion",
            source="hackernews",
            url=story_url,
            text=text,
            fetched_at=fetched_at,
            metadata={
                "score": _int_or_none(item.get("score")),
                "descendants": _int_or_none(item.get("descendants")),
                "by": _str_or_none(item.get("by")),
            },
        )


class GitHubScout:
    def __init__(self, tool_client: ToolClient):
        self._tool_client = tool_client

    def collect(self, query: str, limit: int = 20, page: int = 1) -> ScoutResult:
        _validate_limit(limit)
        if not query.strip():
            raise ValueError("GitHub repository search query must not be empty")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValueError("page must be a positive integer")

        try:
            response = self._tool_client.fetch(
                "github",
                "search_repositories",
                {"q": query, "per_page": str(limit), "page": str(page)},
            )
            payload = _decode_json(response, "search_repositories")
        except ScoutClientError as error:
            return ScoutResult(
                source="github",
                cards=(),
                failures=(ScoutFailure("search_repositories", str(error)),),
            )

        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            return ScoutResult(
                source="github",
                cards=(),
                failures=(
                    ScoutFailure("search_repositories", "GitHub returned an invalid repository list"),
                ),
            )

        cards: list[IdeaCard] = []
        failures: list[ScoutFailure] = []
        for index, repository in enumerate(payload["items"][:limit]):
            try:
                card = self._card_from_repository(repository, response.fetched_at)
                cards.append(card)
            except (ScoutClientError, ValueError) as error:
                failures.append(ScoutFailure(f"repository:{index}", str(error)))
        return ScoutResult(
            "github",
            tuple(cards),
            tuple(failures),
            has_more=len(payload["items"]) >= limit,
        )

    @staticmethod
    def _card_from_repository(repository: object, fetched_at: str) -> IdeaCard:
        if not isinstance(repository, Mapping):
            raise ScoutClientError("GitHub returned an invalid repository")

        full_name = repository.get("full_name")
        if not isinstance(full_name, str) or not full_name.strip():
            raise ScoutClientError("GitHub repository has no full name")
        name = repository.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ScoutClientError("GitHub repository has no name")
        description = repository.get("description")
        if description is not None and not isinstance(description, str):
            raise ScoutClientError("GitHub repository has an invalid description")
        html_url = _valid_external_url(repository.get("html_url"), "")
        if not html_url:
            raise ScoutClientError("GitHub repository has an invalid public URL")

        description = (description or "").strip()
        return IdeaCard(
            id=_stable_id("github", full_name),
            source_id=full_name,
            name=name.strip(),
            summary=description or name.strip(),
            stage="archived" if repository.get("archived") is True else "active",
            source="github",
            url=html_url,
            text="\n".join(part for part in (full_name, description) if part),
            fetched_at=fetched_at,
            metadata={
                "language": _str_or_none(repository.get("language")),
                "stargazers_count": _int_or_none(repository.get("stargazers_count")),
                "forks_count": _int_or_none(repository.get("forks_count")),
                "archived": repository.get("archived") is True,
            },
        )


class ProductHuntScout:
    def __init__(self, tool_client: ToolClient):
        self._tool_client = tool_client

    def collect(self, limit: int = 20, after: str | None = None) -> ScoutResult:
        _validate_limit(limit)
        if after is not None and not after.strip():
            raise ValueError("Product Hunt cursor must not be empty")

        parameters = {"first": str(limit)}
        if after is not None:
            parameters["after"] = after
        try:
            response = self._tool_client.fetch("producthunt", "posts", parameters)
            payload = _decode_json(response, "posts")
        except ScoutClientError as error:
            return ScoutResult(
                source="producthunt",
                cards=(),
                failures=(ScoutFailure("posts", str(error)),),
            )

        if isinstance(payload, dict) and payload.get("errors"):
            return ScoutResult(
                source="producthunt",
                cards=(),
                failures=(ScoutFailure("posts", "Product Hunt returned GraphQL errors"),),
            )
        posts = self._posts_from_payload(payload)
        if posts is None:
            return ScoutResult(
                source="producthunt",
                cards=(),
                failures=(ScoutFailure("posts", "Product Hunt returned an invalid posts page"),),
            )

        edges, next_cursor = posts
        cards: list[IdeaCard] = []
        failures: list[ScoutFailure] = []
        for index, edge in enumerate(edges):
            try:
                if not isinstance(edge, Mapping):
                    raise ScoutClientError("Product Hunt returned an invalid post edge")
                card = self._card_from_post(edge.get("node"), response.fetched_at)
                cards.append(card)
            except (ScoutClientError, ValueError) as error:
                failures.append(ScoutFailure(f"post:{index}", str(error)))
        return ScoutResult(
            "producthunt",
            tuple(cards),
            tuple(failures),
            next_cursor=next_cursor,
        )

    @staticmethod
    def _posts_from_payload(
        payload: object,
    ) -> tuple[list[object], str | None] | None:
        if not isinstance(payload, dict) or payload.get("errors"):
            return None
        data = payload.get("data")
        posts = data.get("posts") if isinstance(data, dict) else None
        if not isinstance(posts, dict) or not isinstance(posts.get("edges"), list):
            return None
        page_info = posts.get("pageInfo")
        if not isinstance(page_info, dict) or not isinstance(
            page_info.get("hasNextPage"),
            bool,
        ):
            return None
        has_next_page = page_info["hasNextPage"]
        end_cursor = page_info.get("endCursor")
        if has_next_page and (
            not isinstance(end_cursor, str) or not end_cursor.strip()
        ):
            return None
        return posts["edges"], end_cursor if has_next_page else None

    @staticmethod
    def _card_from_post(post: object, fetched_at: str) -> IdeaCard:
        if not isinstance(post, Mapping):
            raise ScoutClientError("Product Hunt returned an invalid post")
        post_id = post.get("id")
        if (
            isinstance(post_id, bool)
            or not isinstance(post_id, (int, str))
            or not str(post_id).strip()
        ):
            raise ScoutClientError("Product Hunt post has no stable ID")
        name = post.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ScoutClientError("Product Hunt post has no name")
        tagline = post.get("tagline")
        description = post.get("description")
        if tagline is not None and not isinstance(tagline, str):
            raise ScoutClientError("Product Hunt post has an invalid tagline")
        if description is not None and not isinstance(description, str):
            raise ScoutClientError("Product Hunt post has an invalid description")
        post_url = _valid_external_url(post.get("url"), "")
        try:
            hostname = urlsplit(post_url).hostname
        except ValueError:
            hostname = None
        if not hostname or not (
            hostname == "producthunt.com" or hostname.endswith(".producthunt.com")
        ):
            raise ScoutClientError("Product Hunt post has an invalid public URL")

        clean_name = name.strip()
        clean_tagline = (tagline or "").strip()
        clean_description = (description or "").strip()
        return IdeaCard(
            id=_stable_id("producthunt", str(post_id)),
            source_id=str(post_id),
            name=clean_name,
            summary=clean_tagline or clean_description or clean_name,
            stage="launched",
            source="producthunt",
            url=post_url,
            text="\n".join(
                part for part in (clean_name, clean_tagline, clean_description) if part
            ),
            fetched_at=fetched_at,
            metadata={
                "created_at": _str_or_none(post.get("createdAt")),
                "votes_count": _int_or_none(post.get("votesCount")),
            },
        )


def _validate_limit(limit: int) -> None:
    if isinstance(limit, bool) or not 1 <= limit <= MAX_ITEMS_PER_SOURCE:
        raise ValueError(f"limit must be between 1 and {MAX_ITEMS_PER_SOURCE}")


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None
