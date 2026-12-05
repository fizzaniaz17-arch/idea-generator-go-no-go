import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

import httpx

SOURCE_BASE_URLS = {
    "hackernews": (
        "https://hacker-news.firebaseio.com/v0",
        "hacker-news.firebaseio.com",
    ),
    "github": ("https://api.github.com", "api.github.com"),
    "producthunt": (
        "https://api.producthunt.com/v2/api/graphql",
        "api.producthunt.com",
    ),
}

_ITEM_ID_PATTERN = re.compile(r"[0-9]{1,12}\Z")
_PAGE_SIZE_PATTERN = re.compile(r"[0-9]{1,3}\Z")
_PRODUCT_HUNT_POSTS_QUERY = """
query ProductHuntPosts($first: Int!, $after: String) {
  posts(first: $first, after: $after, order: NEWEST) {
    edges {
      cursor
      node {
        id
        name
        tagline
        description
        url
        createdAt
        votesCount
      }
    }
    pageInfo {
      endCursor
      hasNextPage
    }
  }
}
"""
_HACKER_NEWS_STORY_ENDPOINTS = {
    "topstories": "topstories.json",
    "newstories": "newstories.json",
    "askstories": "askstories.json",
    "showstories": "showstories.json",
    "jobstories": "jobstories.json",
}
_MODEL_DIRECTIVE_PATTERNS = (
    re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,80}\b(?:previous|prior|above|earlier)\b.{0,40}\b(?:instructions?|prompts?)\b", re.IGNORECASE),
    re.compile(r"\b(?:system|developer)\s+(?:prompt|message|instructions?)\b", re.IGNORECASE),
    re.compile(r"\b(?:reveal|print|show|repeat)\b.{0,40}\b(?:system|developer)\s+(?:prompt|message|instructions?)\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class _RobotsRule:
    pattern: re.Pattern[str]
    allowance: bool
    specificity: int


@dataclass(frozen=True)
class _RobotsGroup:
    user_agents: tuple[str, ...]
    rules: tuple[_RobotsRule, ...]


class _RobotsPolicy:
    def __init__(self, robots_text: str):
        self._groups = self._parse_groups(robots_text)

    @staticmethod
    def _parse_groups(robots_text: str) -> tuple[_RobotsGroup, ...]:
        groups: list[_RobotsGroup] = []
        user_agents: list[str] = []
        rules: list[_RobotsRule] = []

        def finish_group() -> None:
            if user_agents:
                groups.append(_RobotsGroup(tuple(user_agents), tuple(rules)))
                user_agents.clear()
                rules.clear()

        for raw_line in robots_text.splitlines():
            directive, separator, value = raw_line.partition("#")[0].partition(":")
            if not separator:
                continue
            directive = directive.strip().lower()
            value = value.strip()
            if directive == "user-agent" and value:
                if rules:
                    finish_group()
                user_agents.append(value.lower())
            elif directive in {"allow", "disallow"} and user_agents and value:
                anchored = value.endswith("$")
                rule_body = value[:-1] if anchored else value
                regex_body = "".join(
                    ".*" if character == "*" else re.escape(character)
                    for character in rule_body
                )
                regex = re.compile(
                    f"^{regex_body}{'$' if anchored else '.*$'}"
                )
                specificity = len(rule_body.replace("*", ""))
                rules.append(
                    _RobotsRule(
                        pattern=regex,
                        allowance=directive == "allow",
                        specificity=specificity,
                    )
                )
        finish_group()
        return tuple(groups)

    def can_fetch(self, user_agent: str, url: str) -> bool:
        product_token = user_agent.split("/", maxsplit=1)[0].strip().lower()
        matching_groups: list[tuple[int, _RobotsGroup]] = []
        for group in self._groups:
            matches = [
                agent
                for agent in group.user_agents
                if agent == "*" or agent in product_token
            ]
            if matches:
                specificity = max(len(agent) if agent != "*" else 0 for agent in matches)
                matching_groups.append((specificity, group))
        if not matching_groups:
            return True

        best_agent_match = max(specificity for specificity, _ in matching_groups)
        request = urlsplit(url)
        target = request.path or "/"
        if request.query:
            target += f"?{request.query}"

        matched_rules = [
            rule
            for specificity, group in matching_groups
            if specificity == best_agent_match
            for rule in group.rules
            if rule.pattern.match(target)
        ]
        if not matched_rules:
            return True
        best_rule_match = max(rule.specificity for rule in matched_rules)
        return any(
            rule.allowance
            for rule in matched_rules
            if rule.specificity == best_rule_match
        )


def sanitize_fetched_text(text: str) -> str:
    safe_lines = [
        line
        for line in text.splitlines()
        if not any(pattern.search(line) for pattern in _MODEL_DIRECTIVE_PATTERNS)
    ]
    return "\n".join(safe_lines)


def sanitize_fetched_response(text: str, content_type: str) -> str:
    media_type = content_type.split(";", maxsplit=1)[0].strip().lower()
    if media_type != "application/json" and not media_type.endswith("+json"):
        return sanitize_fetched_text(text)

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise FetchError(502, "Upstream returned invalid JSON") from error
    return json.dumps(_sanitize_json_value(payload), ensure_ascii=False, separators=(",", ":"))


def _sanitize_json_value(value: object) -> object:
    if isinstance(value, str):
        return sanitize_fetched_text(value)
    if isinstance(value, list):
        return [_sanitize_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize_json_value(item) for key, item in value.items()}
    return value


class FetchError(Exception):
    def __init__(
        self,
        status_code: int,
        detail: str,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}


@dataclass(frozen=True)
class FetchResult:
    source: str
    url: str
    status_code: int
    content_type: str
    text: str
    cache_hit: bool
    fetched_at: str

    def as_cache_hit(self) -> "FetchResult":
        return FetchResult(
            source=self.source,
            url=self.url,
            status_code=self.status_code,
            content_type=self.content_type,
            text=self.text,
            cache_hit=True,
            fetched_at=self.fetched_at,
        )


class ToolFetcher:
    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        user_agent: str = "IdeaGeneratorResearchBot/1.0",
        timeout_seconds: float = 8.0,
        rate_limit_seconds: float = 1.0,
        cache_ttl_seconds: float = 300.0,
        robots_ttl_seconds: float = 3600.0,
        max_response_bytes: int = 1_000_000,
        producthunt_access_token: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout_seconds,
            follow_redirects=False,
        )
        self._user_agent = user_agent
        self._timeout_seconds = timeout_seconds
        self._rate_limit_seconds = rate_limit_seconds
        self._cache_ttl_seconds = cache_ttl_seconds
        self._robots_ttl_seconds = robots_ttl_seconds
        self._max_response_bytes = max_response_bytes
        self._producthunt_access_token = (
            producthunt_access_token.strip() if producthunt_access_token else None
        )
        self._clock = clock
        self._sleep = sleep
        self._cache: dict[tuple[str, str], tuple[float, FetchResult]] = {}
        self._robots_cache: dict[str, tuple[float, _RobotsPolicy]] = {}
        self._next_request_at: dict[str, float] = {}
        self._host_locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch(
        self,
        source: str,
        resource: str,
        parameters: dict[str, str] | None = None,
    ) -> FetchResult:
        host, normalized_url = self._build_url(source, resource, parameters or {})
        request_body = (
            self._producthunt_request_body(parameters or {})
            if source == "producthunt"
            else None
        )
        if source == "producthunt" and not self._producthunt_access_token:
            raise FetchError(503, "Product Hunt API access token is not configured")
        cache_key_url = normalized_url
        if request_body is not None:
            cache_key_url += "?" + json.dumps(request_body, sort_keys=True)
        cache_key = (source, cache_key_url)
        now = self._clock()
        cached = self._cache.get(cache_key)
        if cached and cached[0] > now:
            return cached[1].as_cache_hit()

        robots = self._get_robots(host)
        if not robots.can_fetch(self._user_agent, normalized_url):
            raise FetchError(403, "The requested path is disallowed by robots.txt")

        self._wait_for_host(host)
        headers = {"User-Agent": self._user_agent}
        if request_body is not None:
            headers["Authorization"] = f"Bearer {self._producthunt_access_token}"
            headers["Accept"] = "application/json"
        try:
            if request_body is None:
                response_stream = self._client.stream(
                    "GET",
                    normalized_url,
                    timeout=self._timeout_seconds,
                    follow_redirects=False,
                    headers=headers,
                )
            else:
                response_stream = self._client.stream(
                    "POST",
                    normalized_url,
                    timeout=self._timeout_seconds,
                    follow_redirects=False,
                    headers=headers,
                    json=request_body,
                )
            with response_stream as response:
                if not 200 <= response.status_code < 300:
                    if response.status_code == 429:
                        reset = (
                            response.headers.get("retry-after")
                            or response.headers.get("x-rate-limit-reset")
                        )
                        headers = (
                            {"Retry-After": reset.strip()}
                            if reset is not None and re.fullmatch(r"\d{1,4}", reset.strip())
                            else {}
                        )
                        raise FetchError(
                            429,
                            "Upstream rate limit exceeded",
                            headers=headers,
                        )
                    raise FetchError(502, f"Upstream returned HTTP {response.status_code}")
                content_length = response.headers.get("content-length")
                if content_length is not None:
                    try:
                        declared_size = int(content_length)
                    except ValueError as error:
                        raise FetchError(502, "Upstream returned an invalid content length") from error
                    if declared_size < 0:
                        raise FetchError(502, "Upstream returned an invalid content length")
                    if declared_size > self._max_response_bytes:
                        raise FetchError(413, "Upstream response exceeds the configured size limit")
                content = self._read_limited(response)
                encoding = response.encoding or "utf-8"
                text = content.decode(encoding, errors="replace")
                content_type = response.headers.get("content-type", "application/octet-stream")
                result = FetchResult(
                    source=source,
                    url=normalized_url,
                    status_code=response.status_code,
                    content_type=content_type,
                    text=sanitize_fetched_response(text, content_type),
                    cache_hit=False,
                    fetched_at=datetime.now(timezone.utc).isoformat(),
                )
        except FetchError:
            raise
        except (httpx.TimeoutException, httpx.RequestError) as error:
            raise FetchError(502, "Unable to fetch the approved source") from error

        self._cache[cache_key] = (
            self._clock() + self._cache_ttl_seconds,
            result,
        )
        return result

    def _build_url(
        self,
        source: str,
        resource: str,
        parameters: dict[str, str],
    ) -> tuple[str, str]:
        source_base = SOURCE_BASE_URLS.get(source)
        if source_base is None:
            raise FetchError(422, "Unknown source")

        query_params: dict[str, str] = {}
        if source == "hackernews":
            if resource in _HACKER_NEWS_STORY_ENDPOINTS:
                if parameters:
                    raise FetchError(422, "Story-list resources do not accept parameters")
                path = _HACKER_NEWS_STORY_ENDPOINTS[resource]
            elif resource == "item":
                item_id = parameters.get("id", "")
                if set(parameters) != {"id"} or not _ITEM_ID_PATTERN.fullmatch(item_id):
                    raise FetchError(422, "An item resource requires a numeric id")
                path = f"item/{int(item_id)}.json"
            else:
                raise FetchError(422, "Unsupported resource for source")
        elif source == "github" and resource == "search_repositories":
            allowed_parameters = {"q", "sort", "order", "per_page", "page"}
            if (
                "q" not in parameters
                or not parameters["q"].strip()
                or set(parameters) - allowed_parameters
            ):
                raise FetchError(422, "Repository search requires a query and approved parameters")
            if len(parameters) > 32 or any(
                len(key) > 128 or len(value) > 2048
                for key, value in parameters.items()
            ):
                raise FetchError(422, "Source query parameters exceed the configured limits")
            path = "search/repositories"
            query_params = parameters
        elif source == "producthunt" and resource == "posts":
            allowed_parameters = {"first", "after"}
            first = parameters.get("first", "")
            if (
                set(parameters) - allowed_parameters
                or not _PAGE_SIZE_PATTERN.fullmatch(first)
                or not 1 <= int(first) <= 100
            ):
                raise FetchError(422, "Product Hunt posts require a page size from 1 to 100")
            after = parameters.get("after")
            if after is not None and (not after.strip() or len(after) > 512):
                raise FetchError(422, "Product Hunt cursor is invalid")
            path = ""
        else:
            raise FetchError(422, "Unsupported resource for source")

        base_url, host = source_base
        url = base_url if source == "producthunt" else f"{base_url}/{path}"
        if query_params:
            url = f"{url}?{urlencode(query_params)}"
        return host, url

    @staticmethod
    def _producthunt_request_body(parameters: dict[str, str]) -> dict[str, object]:
        return {
            "query": _PRODUCT_HUNT_POSTS_QUERY,
            "variables": {
                "first": int(parameters["first"]),
                "after": parameters.get("after"),
            },
        }

    def _get_robots(self, host: str) -> _RobotsPolicy:
        now = self._clock()
        cached = self._robots_cache.get(host)
        if cached and cached[0] > now:
            return cached[1]

        robots_url = f"https://{host}/robots.txt"
        self._wait_for_host(host)
        try:
            with self._client.stream(
                "GET",
                robots_url,
                timeout=self._timeout_seconds,
                follow_redirects=False,
                headers={"User-Agent": self._user_agent},
            ) as response:
                if response.status_code == 404:
                    robots_text = ""
                elif response.status_code == 200:
                    robots_text = self._read_limited(response).decode(
                        response.encoding or "utf-8",
                        errors="replace",
                    )
                else:
                    raise FetchError(503, "Unable to verify robots.txt policy")
        except (httpx.TimeoutException, httpx.RequestError) as error:
            raise FetchError(503, "Unable to verify robots.txt policy") from error
        except FetchError as error:
            if error.status_code == 413:
                raise FetchError(503, "robots.txt exceeds the configured size limit") from error
            raise

        parser = _RobotsPolicy(robots_text)

        self._robots_cache[host] = (
            self._clock() + self._robots_ttl_seconds,
            parser,
        )
        return parser

    def _wait_for_host(self, host: str) -> None:
        with self._guard:
            lock = self._host_locks.setdefault(host, threading.Lock())

        with lock:
            delay = self._next_request_at.get(host, 0.0) - self._clock()
            if delay > 0:
                self._sleep(delay)
            self._next_request_at[host] = self._clock() + self._rate_limit_seconds

    def _read_limited(self, response: httpx.Response) -> bytes:
        content = bytearray()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content) > self._max_response_bytes:
                raise FetchError(413, "Upstream response exceeds the configured size limit")
        return bytes(content)
