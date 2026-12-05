import json
from collections.abc import Iterable, Mapping
from pathlib import Path


def ingest_cards(
    cards: Iterable[Mapping[str, object]],
    output: Path | str = Path("eval/cards.snapshot.json"),
) -> list[dict[str, object]]:
    seen: set[str] = set()
    accepted: list[dict[str, object]] = []
    for card in cards:
        name = card.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each snapshot card must have a non-empty name")
        url = card.get("url")
        key = url if isinstance(url, str) and url else name.lower()
        if key not in seen:
            seen.add(key)
            accepted.append(dict(card))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(accepted, indent=2), encoding="utf-8")
    return accepted
