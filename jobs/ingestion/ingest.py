import json
from pathlib import Path


def ingest_cards(cards):
    seen = set()
    accepted = []
    for card in cards:
        key = card.get("url") or card["name"].lower()
        if key not in seen:
            seen.add(key)
            accepted.append(card)
    output = Path("eval/cards.snapshot.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(accepted, indent=2), encoding="utf-8")
    return accepted
