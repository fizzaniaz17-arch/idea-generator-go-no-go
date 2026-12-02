import json
from collections.abc import Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal, Protocol
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, Field

MAX_ITEMS_PER_SOURCE = 100


class FetchResponse(Protocol):
    source: str
    url: str
    text: str
    fetched_at: str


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
        try:
            response = self._client.post(
                f"{self._base_url}/fetch",
                json={
                    "source": source,
                    "resource": resource,
                    "parameters": parameters or {},
                },
            )
            response.raise_for_status()
            payload = response.json()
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
    source: Literal["hackernews", "github"]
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
    source: Literal["hackernews", "github"]
    cards: tuple[IdeaCard, ...]
    failures: tuple[ScoutFailure, ...]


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

    def collect(self, limit: int = 20) -> ScoutResult:
        _validate_limit(limit)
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

        story_ids_to_fetch = list(dict.fromkeys(story_ids))[:limit]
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

        return ScoutResult("hackernews", tuple(cards), tuple(failures))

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

    def collect(self, query: str, limit: int = 20) -> ScoutResult:
        _validate_limit(limit)
        if not query.strip():
            raise ValueError("GitHub repository search query must not be empty")

        try:
            response = self._tool_client.fetch(
                "github",
                "search_repositories",
                {"q": query, "per_page": str(limit)},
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
        return ScoutResult("github", tuple(cards), tuple(failures))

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


def _validate_limit(limit: int) -> None:
    if isinstance(limit, bool) or not 1 <= limit <= MAX_ITEMS_PER_SOURCE:
        raise ValueError(f"limit must be between 1 and {MAX_ITEMS_PER_SOURCE}")


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None
