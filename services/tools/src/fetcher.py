import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

SOURCE_HOSTS = {
    "hackernews": frozenset({"hacker-news.firebaseio.com"}),
    "github": frozenset({"api.github.com"}),
}

_MODEL_DIRECTIVE_PATTERNS = (
    re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,80}\b(?:previous|prior|above|earlier)\b.{0,40}\b(?:instructions?|prompts?)\b", re.IGNORECASE),
    re.compile(r"\b(?:system|developer)\s+(?:prompt|message|instructions?)\b", re.IGNORECASE),
    re.compile(r"\b(?:reveal|print|show|repeat)\b.{0,40}\b(?:system|developer)\s+(?:prompt|message|instructions?)\b", re.IGNORECASE),
)


def sanitize_fetched_text(text: str) -> str:
    safe_lines = [
        line
        for line in text.splitlines()
        if not any(pattern.search(line) for pattern in _MODEL_DIRECTIVE_PATTERNS)
    ]
    return "\n".join(safe_lines)


class FetchError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class FetchResult:
    source: str
    url: str
    status_code: int
    content_type: str
    text: str
    cache_hit: bool
    fetched_at: str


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
        self._clock = clock
        self._sleep = sleep
        self._cache: dict[tuple[str, str], tuple[float, FetchResult]] = {}
        self._robots_cache: dict[str, tuple[float, RobotFileParser]] = {}
        self._next_request_at: dict[str, float] = {}
        self._host_locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch(self, source: str, url: str) -> FetchResult:
        host, normalized_url = self._validate_url(source, url)
        cache_key = (source, normalized_url)
        now = self._clock()
        cached = self._cache.get(cache_key)
        if cached and cached[0] > now:
            return replace(cached[1], cache_hit=True)

        robots = self._get_robots(host)
        if not robots.can_fetch(self._user_agent, normalized_url):
            raise FetchError(403, "The requested path is disallowed by robots.txt")

        self._wait_for_host(host)
        try:
            with self._client.stream(
                "GET",
                normalized_url,
                timeout=self._timeout_seconds,
                follow_redirects=False,
                headers={"User-Agent": self._user_agent},
            ) as response:
                if not 200 <= response.status_code < 300:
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
                result = FetchResult(
                    source=source,
                    url=normalized_url,
                    status_code=response.status_code,
                    content_type=response.headers.get("content-type", "application/octet-stream"),
                    text=sanitize_fetched_text(text),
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

    def _validate_url(self, source: str, url: str) -> tuple[str, str]:
        allowed_hosts = SOURCE_HOSTS.get(source)
        if allowed_hosts is None:
            raise FetchError(422, "Unknown source")

        try:
            parts = urlsplit(url)
            host = parts.hostname
            port = parts.port
        except ValueError as error:
            raise FetchError(422, "Invalid URL") from error

        if (
            parts.scheme.lower() != "https"
            or not host
            or parts.username is not None
            or parts.password is not None
            or port not in (None, 443)
            or host.lower() not in allowed_hosts
        ):
            raise FetchError(403, "URL is outside the source allow-list")

        normalized = urlunsplit(
            (parts.scheme.lower(), host.lower(), parts.path or "/", parts.query, "")
        )
        return host.lower(), normalized

    def _get_robots(self, host: str) -> RobotFileParser:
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

        parser = RobotFileParser(robots_url)
        if not robots_text:
            parser.parse([])
        else:
            parser.parse(robots_text.splitlines())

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
