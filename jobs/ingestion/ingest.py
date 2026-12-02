import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from services.scouts.src.connectors import (
    GitHubScout,
    HackerNewsScout,
    IdeaCard,
    ToolClient,
)

DEFAULT_SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[2] / "eval" / "cards.snapshot.json"
)


class SnapshotError(RuntimeError):
    pass


@dataclass(frozen=True)
class IngestionFailure:
    source: str
    resource: str
    message: str


@dataclass(frozen=True)
class IngestionReport:
    snapshot_path: Path
    cards_by_source: dict[str, int]
    failures: tuple[IngestionFailure, ...]


def ingest_cards(
    cards: Iterable[IdeaCard | Mapping[str, object]],
    output_path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> list[dict[str, object]]:
    path = Path(output_path)
    incoming = [_normalize_card(card) for card in cards]
    existing = _read_snapshot(path)

    cards_by_id = {card.id: card for card in existing}
    for card in incoming:
        cards_by_id[card.id] = card

    seen_source_urls: set[tuple[str, str]] = set()
    accepted: list[dict[str, object]] = []
    for card in sorted(cards_by_id.values(), key=lambda item: item.id):
        source_url = (card.source, _canonical_url(card.url))
        if source_url in seen_source_urls:
            continue
        seen_source_urls.add(source_url)
        accepted.append(card.model_dump(mode="json"))

    _write_snapshot(path, accepted)
    return accepted


def run_ingestion(
    tool_client: ToolClient,
    github_query: str,
    *,
    hackernews_limit: int = 20,
    github_limit: int = 20,
    output_path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> IngestionReport:
    if not github_query.strip():
        raise ValueError("GitHub repository search query must not be empty")
    _validate_limit("Hacker News", hackernews_limit)
    _validate_limit("GitHub", github_limit)

    results = (
        HackerNewsScout(tool_client).collect(limit=hackernews_limit),
        GitHubScout(tool_client).collect(github_query, limit=github_limit),
    )
    cards = (
        card
        for result in results
        for card in result.cards
    )
    accepted = ingest_cards(cards, output_path)
    failures = tuple(
        IngestionFailure(result.source, failure.resource, failure.message)
        for result in results
        for failure in result.failures
    )
    cards_by_source: dict[str, int] = {}
    for card in accepted:
        source = card["source"]
        if not isinstance(source, str):
            raise SnapshotError("Validated card has an invalid source")
        cards_by_source[source] = cards_by_source.get(source, 0) + 1
    return IngestionReport(Path(output_path), cards_by_source, failures)


def _normalize_card(card: IdeaCard | Mapping[str, object]) -> IdeaCard:
    validated = card if isinstance(card, IdeaCard) else IdeaCard.model_validate(card)
    _canonical_url(validated.url)
    return validated


def _read_snapshot(path: Path) -> list[IdeaCard]:
    if not path.exists():
        return []
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as error:
        raise SnapshotError(f"Unable to read card snapshot: {path}") from error
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        raise SnapshotError(f"Card snapshot is not valid JSON: {path}") from error
    if not isinstance(payload, list):
        raise SnapshotError(f"Card snapshot must contain a JSON array: {path}")

    cards: list[IdeaCard] = []
    for index, item in enumerate(payload):
        if not isinstance(item, Mapping):
            raise SnapshotError(f"Card snapshot entry {index} must be an object: {path}")
        try:
            cards.append(_normalize_card(item))
        except (TypeError, ValidationError, ValueError) as error:
            raise SnapshotError(
                f"Card snapshot entry {index} does not match the card schema: {path}"
            ) from error
    return cards


def _canonical_url(url: str) -> str:
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError("Card URL is invalid") from error
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Card URL must be a public HTTP(S) URL")

    scheme = parsed.scheme.lower()
    host = hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if port is None or (scheme == "https" and port == 443) or (scheme == "http" and port == 80):
        netloc = host
    else:
        netloc = f"{host}:{port}"
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit(
        (
            scheme,
            netloc,
            path,
            parsed.query,
            "",
        )
    )


def _validate_limit(source: str, limit: int) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError(f"{source} limit must be between 1 and 100")


def _write_snapshot(path: Path, cards: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(cards, temporary_file, ensure_ascii=False, indent=2, sort_keys=True)
            temporary_file.write("\n")
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
