import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from jobs.ingestion.ingest import ingest_cards
from services.scouts.src.connectors import (
    GitHubScout,
    HackerNewsScout,
    HTTPM5Client,
    IdeaCard,
    ProductHuntScout,
    ScoutResult,
    ToolClient,
)

DEFAULT_TARGET_CARDS = 1500
PRODUCT_HUNT_PAGE_SIZE = 20
MAX_INITIAL_SOURCE_CARDS = 100
DEFAULT_GITHUB_QUERY = "stars:>=1"
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parents[2] / "eval" / "cards.snapshot.json"
CHECKPOINT_VERSION = 1
CHECKPOINT_STAGES = {"producthunt_initial", "hackernews", "github"}


@dataclass
class CollectionProgress:
    target_cards: int
    github_query: str
    cards: dict[str, IdeaCard] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    completed_stages: set[str] = field(default_factory=set)
    producthunt_cursor: str | None = None
    seen_cursors: set[str] = field(default_factory=set)


def _checkpoint_data(progress: CollectionProgress) -> dict[str, object]:
    return {
        "version": CHECKPOINT_VERSION,
        "target_cards": progress.target_cards,
        "github_query": progress.github_query,
        "cards": [card.model_dump(mode="json") for card in progress.cards.values()],
        "warnings": progress.warnings,
        "completed_stages": sorted(progress.completed_stages),
        "producthunt_cursor": progress.producthunt_cursor,
        "seen_cursors": sorted(progress.seen_cursors),
    }


def _write_checkpoint(path: Path, progress: CollectionProgress) -> None:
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
            temporary_file.write(json.dumps(_checkpoint_data(progress), indent=2))
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _load_checkpoint(
    path: Path,
    *,
    target_cards: int,
    github_query: str,
) -> CollectionProgress:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read collection checkpoint at {path}: {error}") from error
    if not isinstance(data, dict) or data.get("version") != CHECKPOINT_VERSION:
        raise ValueError(f"Unsupported collection checkpoint at {path}")
    if data.get("target_cards") != target_cards or data.get("github_query") != github_query:
        raise ValueError(
            "Collection checkpoint settings do not match this run; "
            "use the original target and GitHub query."
        )

    raw_cards = data.get("cards")
    raw_warnings = data.get("warnings")
    raw_stages = data.get("completed_stages")
    raw_cursor = data.get("producthunt_cursor")
    raw_seen_cursors = data.get("seen_cursors")
    if (
        not isinstance(raw_cards, list)
        or not isinstance(raw_warnings, list)
        or not all(isinstance(warning, str) for warning in raw_warnings)
        or not isinstance(raw_stages, list)
        or not all(
            isinstance(stage, str) and stage in CHECKPOINT_STAGES
            for stage in raw_stages
        )
        or (
            raw_cursor is not None
            and (not isinstance(raw_cursor, str) or not raw_cursor.strip())
        )
        or not isinstance(raw_seen_cursors, list)
        or not all(
            isinstance(cursor, str) and cursor.strip()
            for cursor in raw_seen_cursors
        )
    ):
        raise ValueError(f"Invalid collection checkpoint data at {path}")

    cards: dict[str, IdeaCard] = {}
    try:
        for raw_card in raw_cards:
            card = IdeaCard.model_validate(raw_card)
            key = card.url or card.name.lower()
            cards.setdefault(key, card)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid card in collection checkpoint at {path}: {error}") from error

    completed_stages = set(raw_stages)
    for source, stage in (("hackernews", "hackernews"), ("github", "github")):
        if not any(card.source == source for card in cards.values()):
            completed_stages.discard(stage)
            raw_warnings = [
                warning
                for warning in raw_warnings
                if not warning.startswith(f"{source}/")
            ]
    if (
        "producthunt_initial" in completed_stages
        and not any(card.source == "producthunt" for card in cards.values())
        and raw_cursor is None
    ):
        completed_stages.discard("producthunt_initial")
        raw_warnings = [
            warning
            for warning in raw_warnings
            if not warning.startswith("producthunt/")
        ]

    return CollectionProgress(
        target_cards=target_cards,
        github_query=github_query,
        cards=cards,
        warnings=raw_warnings,
        completed_stages=completed_stages,
        producthunt_cursor=raw_cursor,
        seen_cursors=set(raw_seen_cursors),
    )


class SnapshotCollectionError(RuntimeError):
    pass


def collect_snapshot(
    tool_client: ToolClient,
    target_cards: int = DEFAULT_TARGET_CARDS,
    github_query: str = DEFAULT_GITHUB_QUERY,
    *,
    checkpoint_path: Path | None = None,
    resume: bool = False,
) -> tuple[list[IdeaCard], list[str]]:
    if target_cards < 3:
        raise ValueError("target_cards must be at least 3 to include all sources")
    if not github_query.strip():
        raise ValueError("github_query must not be empty")

    if resume:
        if checkpoint_path is None:
            raise ValueError("A checkpoint path is required to resume collection")
        if not checkpoint_path.exists():
            raise ValueError(f"No collection checkpoint exists at {checkpoint_path}")
        progress = _load_checkpoint(
            checkpoint_path,
            target_cards=target_cards,
            github_query=github_query,
        )
    else:
        if checkpoint_path is not None and checkpoint_path.exists():
            raise ValueError(
                f"Collection checkpoint already exists at {checkpoint_path}; "
                "use --resume to continue it."
            )
        progress = CollectionProgress(
            target_cards=target_cards,
            github_query=github_query,
        )
        if checkpoint_path is not None:
            _write_checkpoint(checkpoint_path, progress)

    def save_progress() -> None:
        if checkpoint_path is not None:
            _write_checkpoint(checkpoint_path, progress)

    def add_result(result: ScoutResult) -> None:
        for failure in result.failures:
            if result.source == "producthunt" and failure.resource == "posts":
                raise SnapshotCollectionError(
                    f"Product Hunt collection failed: {failure.message}"
                )
            progress.warnings.append(
                f"{result.source}/{failure.resource}: {failure.message}"
            )
        for card in result.cards:
            key = card.url or card.name.lower()
            progress.cards.setdefault(key, card)

    product_hunt = ProductHuntScout(tool_client)
    if "producthunt_initial" not in progress.completed_stages:
        first_page = product_hunt.collect(limit=PRODUCT_HUNT_PAGE_SIZE)
        add_result(first_page)
        progress.producthunt_cursor = first_page.next_cursor
        progress.completed_stages.add("producthunt_initial")
        save_progress()

    initial_limit = min(
        MAX_INITIAL_SOURCE_CARDS,
        max(1, target_cards - len(progress.cards)),
    )
    if "hackernews" not in progress.completed_stages:
        result = HackerNewsScout(tool_client).collect(limit=initial_limit)
        add_result(result)
        if result.cards:
            progress.completed_stages.add("hackernews")
        save_progress()
    if "github" not in progress.completed_stages:
        result = GitHubScout(tool_client).collect(github_query, limit=initial_limit)
        add_result(result)
        if result.cards:
            progress.completed_stages.add("github")
        save_progress()

    cursor = progress.producthunt_cursor
    while len(progress.cards) < target_cards and cursor is not None:
        if cursor in progress.seen_cursors:
            raise SnapshotCollectionError("Product Hunt repeated a pagination cursor")
        page = product_hunt.collect(
            limit=min(PRODUCT_HUNT_PAGE_SIZE, target_cards - len(progress.cards)),
            after=cursor,
        )
        add_result(page)
        progress.seen_cursors.add(cursor)
        if page.next_cursor in progress.seen_cursors:
            progress.producthunt_cursor = page.next_cursor
            save_progress()
            raise SnapshotCollectionError("Product Hunt repeated a pagination cursor")
        progress.producthunt_cursor = page.next_cursor
        save_progress()
        cursor = progress.producthunt_cursor

    source_counts = Counter(card.source for card in progress.cards.values())
    if len(source_counts) < 3 or len(progress.cards) < target_cards:
        counts = ", ".join(
            f"{source}={count}" for source, count in sorted(source_counts.items())
        )
        raise SnapshotCollectionError(
            f"Collected {len(progress.cards)} unique cards (target {target_cards}); "
            f"source counts: {counts or 'none'}"
        )
    return list(progress.cards.values()), progress.warnings


def write_snapshot(cards: list[IdeaCard], output_path: Path) -> int:
    serialized_cards = [card.model_dump(mode="json") for card in cards]
    return len(ingest_cards(serialized_cards, output_path=output_path))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Collect a deduplicated real-card snapshot through the M5 fetch API."
    )
    parser.add_argument("--target-cards", type=int, default=DEFAULT_TARGET_CARDS)
    parser.add_argument("--github-query", default=DEFAULT_GITHUB_QUERY)
    parser.add_argument("--m5-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from the checkpoint created by an earlier interrupted collection.",
    )
    arguments = parser.parse_args()

    if arguments.output.exists() and not arguments.overwrite:
        print(
            f"Snapshot already exists at {arguments.output}; use --overwrite to replace it.",
            file=sys.stderr,
        )
        return 2

    checkpoint_path = arguments.output.with_name(
        f"{arguments.output.stem}.checkpoint.json"
    )
    client = HTTPM5Client(arguments.m5_url)
    try:
        cards, warnings = collect_snapshot(
            client,
            target_cards=arguments.target_cards,
            github_query=arguments.github_query,
            checkpoint_path=checkpoint_path,
            resume=arguments.resume,
        )
        written = write_snapshot(cards, arguments.output)
        if checkpoint_path.exists():
            try:
                checkpoint_path.unlink()
            except OSError as error:
                warnings.append(
                    f"Could not remove completed collection checkpoint: {error}"
                )
    except (OSError, SnapshotCollectionError, ValueError) as error:
        print(f"Snapshot collection failed: {error}", file=sys.stderr)
        return 1
    finally:
        client.close()

    counts = Counter(card.source for card in cards)
    print(
        f"Saved {written} unique cards to {arguments.output} "
        f"({', '.join(f'{source}={count}' for source, count in sorted(counts.items()))})"
    )
    for warning in warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
