import argparse
import csv
import json
import math
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
DEFAULT_IDEA_COUNT = 64
DEFAULT_SEED = 42
EVIDENCE_COUNT = 5
_TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")
_STOP_WORDS = {
    "about",
    "after",
    "all",
    "also",
    "and",
    "are",
    "can",
    "for",
    "from",
    "has",
    "have",
    "into",
    "its",
    "more",
    "not",
    "our",
    "that",
    "the",
    "their",
    "this",
    "these",
    "they",
    "with",
    "you",
    "your",
}
ANNOTATION_COLUMNS = (
    "example_id",
    "idea_id",
    "idea_json",
    "profile_json",
    "evidence_json",
    "dimension",
    "rubric_version",
    "score",
    "reason",
    "evidence_ids_json",
    "human_checked",
    "suggested_split",
    "annotation_note",
    "scenario_type",
    "annotator",
)


def _tokens(text: str) -> Counter[str]:
    return Counter(
        token
        for token in _TOKEN_PATTERN.findall(text.casefold())
        if token not in _STOP_WORDS
    )


def _card_text(card: dict[str, Any]) -> str:
    parts = (
        card.get("name"),
        card.get("summary"),
        card.get("text"),
    )
    return "\n".join(part.strip() for part in parts if isinstance(part, str) and part.strip())


def _vectors(
    cards: list[dict[str, Any]],
) -> dict[str, tuple[dict[str, float], float]]:
    token_counts = {
        card["id"]: _tokens(_card_text(card))
        for card in cards
        if isinstance(card.get("id"), str) and card["id"].strip()
    }
    document_frequency: Counter[str] = Counter()
    for terms in token_counts.values():
        document_frequency.update(terms.keys())
    document_count = max(1, len(token_counts))
    vectors = {}
    for card_id, terms in token_counts.items():
        weighted = {
            term: (1 + math.log(count))
            * (math.log((document_count + 1) / (frequency + 1)) + 1)
            for term, count in terms.items()
            for frequency in [document_frequency[term]]
        }
        norm = math.sqrt(sum(weight * weight for weight in weighted.values()))
        vectors[card_id] = (weighted, norm)
    return vectors


def _similarity(
    left: tuple[dict[str, float], float],
    right: tuple[dict[str, float], float],
) -> float:
    left_terms, left_norm = left
    right_terms, right_norm = right
    if not left_norm or not right_norm:
        return 0.0
    if len(left_terms) > len(right_terms):
        left_terms, right_terms = right_terms, left_terms
    dot_product = sum(weight * right_terms.get(term, 0.0) for term, weight in left_terms.items())
    return dot_product / (left_norm * right_norm)


def _select_ideas(
    cards: list[dict[str, Any]],
    vectors: dict[str, tuple[dict[str, float], float]],
    idea_count: int,
) -> list[dict[str, Any]]:
    eligible = [
        card
        for card in cards
        if card.get("source") == "producthunt"
        and isinstance(card.get("id"), str)
        and card["id"] in vectors
        and len(_card_text(card)) >= 250
    ]
    if len(eligible) < idea_count:
        raise ValueError(
            f"Need {idea_count} descriptive Product Hunt cards; found {len(eligible)}"
        )

    eligible.sort(key=lambda card: card["id"])
    selected = [
        max(eligible, key=lambda card: (len(_card_text(card)), card["id"]))
    ]
    remaining = {
        card["id"]: card
        for card in eligible
        if card["id"] != selected[0]["id"]
    }
    max_similarity = {
        card_id: _similarity(vectors[card_id], vectors[selected[0]["id"]])
        for card_id in remaining
    }

    while len(selected) < idea_count:
        next_id = min(
            remaining,
            key=lambda card_id: (
                max_similarity[card_id],
                -len(_card_text(remaining[card_id])),
                card_id,
            ),
        )
        next_card = remaining.pop(next_id)
        selected.append(next_card)
        for card_id in remaining:
            max_similarity[card_id] = max(
                max_similarity[card_id],
                _similarity(vectors[card_id], vectors[next_id]),
            )
    return selected


def _select_evidence(
    idea_card: dict[str, Any],
    cards: list[dict[str, Any]],
    vectors: dict[str, tuple[dict[str, float], float]],
) -> list[dict[str, str]]:
    idea_id = idea_card["id"]
    ranked = []
    for card in cards:
        card_id = card.get("id")
        if (
            not isinstance(card_id, str)
            or card_id == idea_id
            or card_id not in vectors
            or not _card_text(card)
        ):
            continue
        score = _similarity(vectors[idea_id], vectors[card_id])
        if score > 0:
            ranked.append((score, card_id, card))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    selected: list[dict[str, str]] = []
    used_ids: set[str] = set()
    used_sources: set[str] = set()
    for _, card_id, card in ranked:
        source = str(card.get("source") or "unknown")
        if source in used_sources:
            continue
        selected.append(_evidence_record(card))
        used_ids.add(card_id)
        used_sources.add(source)
        if len(selected) == EVIDENCE_COUNT:
            return selected

    for _, card_id, card in ranked:
        if card_id in used_ids:
            continue
        selected.append(_evidence_record(card))
        used_ids.add(card_id)
        if len(selected) == EVIDENCE_COUNT:
            break
    return selected


def _evidence_record(card: dict[str, Any]) -> dict[str, str]:
    source = str(card.get("source") or "unknown")
    url = str(card.get("url") or "")
    text = (
        f"Product: {card.get('name', '')}\n"
        f"Summary: {card.get('summary', '')}\n"
        f"Description: {card.get('text', '')}\n"
        f"Source: {source}\n"
        f"URL: {url}"
    )
    return {
        "evidence_id": str(card["id"]),
        "text": text.strip(),
        "source": source,
        "source_type": "market_reference",
        "url": url,
    }


def _suggested_test_ideas(idea_ids: list[str], seed: int) -> set[str]:
    shuffled_ids = sorted(idea_ids)
    random.Random(seed).shuffle(shuffled_ids)
    test_idea_count = min(
        len(shuffled_ids) - 1,
        max(1, math.ceil(len(shuffled_ids) * 0.2)),
    )
    return set(shuffled_ids[:test_idea_count])


def build_annotation_sheet(
    input_path: str | Path,
    output_path: str | Path,
    *,
    idea_count: int = DEFAULT_IDEA_COUNT,
    seed: int = DEFAULT_SEED,
) -> dict[str, int]:
    cards = json.loads(Path(input_path).read_text(encoding="utf-8"))
    if not isinstance(cards, list) or not all(isinstance(card, dict) for card in cards):
        raise ValueError("The snapshot must contain a JSON array of card objects")
    if idea_count < 2:
        raise ValueError("idea_count must be at least 2")

    vectors = _vectors(cards)
    ideas = _select_ideas(cards, vectors, idea_count)
    idea_ids = [card["id"] for card in ideas]
    if len(set(idea_ids)) != idea_count:
        raise ValueError("The selected source cards must have distinct IDs")
    test_idea_ids = _suggested_test_ideas(idea_ids, seed)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    row_count = 0
    with output.open("w", encoding="utf-8-sig", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=ANNOTATION_COLUMNS)
        writer.writeheader()
        for card in ideas:
            idea_id = card["id"]
            idea = {
                "title": card.get("name", ""),
                "summary": card.get("summary", ""),
                "description": card.get("text", ""),
                "source": card.get("source", ""),
                "source_type": "market_reference",
                "scenario_type": "producthunt_market_reference",
                "source_url": card.get("url", ""),
                "stage": card.get("stage", ""),
            }
            evidence = _select_evidence(card, cards, vectors)
            for dimension in DIMENSIONS:
                writer.writerow(
                    {
                        "example_id": f"{idea_id}::{dimension}",
                        "idea_id": idea_id,
                        "idea_json": json.dumps(idea, ensure_ascii=False, sort_keys=True),
                        "profile_json": "{}",
                        "evidence_json": json.dumps(
                            evidence,
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        "dimension": dimension,
                        "rubric_version": f"{dimension}@v3",
                        "score": "",
                        "reason": "",
                        "evidence_ids_json": "",
                        "human_checked": "false",
                        "suggested_split": (
                            "test" if idea_id in test_idea_ids else "train"
                        ),
                        "annotation_note": (
                            "Launched-product example; no student profile was supplied. "
                            "Similarity-selected cards are leads to inspect, not proof "
                            "of demand or direct competition."
                        ),
                        "scenario_type": "producthunt_market_reference",
                        "annotator": "",
                    }
                )
                row_count += 1

    return {
        "ideas": len(ideas),
        "examples": row_count,
        "train_examples": row_count - len(test_idea_ids) * len(DIMENSIONS),
        "test_examples": len(test_idea_ids) * len(DIMENSIONS),
        "test_ideas": len(test_idea_ids),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a blank scorer-label annotation sheet from the card snapshot."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("eval/cards.snapshot.json"),
        help="Card snapshot JSON path",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("eval/scorer-annotation.csv"),
        help="Annotation CSV destination",
    )
    parser.add_argument("--idea-count", type=int, default=DEFAULT_IDEA_COUNT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    arguments = parser.parse_args()
    input_path = (PROJECT_ROOT / arguments.input).resolve()
    output_path = (PROJECT_ROOT / arguments.output).resolve()
    if not input_path.is_relative_to(PROJECT_ROOT) or not output_path.is_relative_to(
        PROJECT_ROOT
    ):
        parser.error("Input and output paths must resolve inside the workspace root")
    try:
        manifest = build_annotation_sheet(
            input_path,
            output_path,
            idea_count=arguments.idea_count,
            seed=arguments.seed,
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
