from collections import Counter
from collections.abc import Iterable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator

from services.kb.src.main import CardRecord, SearchError, load_cards
from services.niche.src.main import NicheAnalysisError, analyze
from services.niche.src.main import health as niche_health
from services.niche.src.main import ready as niche_ready

MAX_DEBATE_ROUNDS = 3
DEBATE_ROUND_NUMBERS = tuple(range(1, MAX_DEBATE_ROUNDS + 1))


class GenerateRequest(BaseModel):
    niches: list[str] = Field(default_factory=list, max_length=20)
    min_support: int = Field(default=2, ge=2, le=100)
    max_ideas: int = Field(default=5, ge=1, le=10)
    max_rounds: int = Field(default=3, ge=1, le=MAX_DEBATE_ROUNDS)

    @model_validator(mode="after")
    def validate_niches(self) -> "GenerateRequest":
        if any(not niche.strip() for niche in self.niches):
            raise ValueError("niche filters must not be blank")
        if len({niche.casefold().strip() for niche in self.niches}) != len(self.niches):
            raise ValueError("niche filters must not contain duplicates")
        return self


class IdeationError(RuntimeError):
    pass


app = FastAPI(title="Evidence-Backed Ideation")


def _idea_from_gap(
    candidate: dict[str, object],
    cards_by_id: dict[str, CardRecord],
    max_rounds: int,
) -> dict[str, object]:
    niche = str(candidate["niche"])
    phrase = str(candidate["phrase"])
    raw_evidence = candidate["evidence"]
    if not isinstance(raw_evidence, list):
        raise IdeationError("Gap analysis returned invalid evidence")

    evidence_cards = [
        cards_by_id[item["card_id"]]
        for item in raw_evidence
        if isinstance(item, dict)
        and isinstance(item.get("card_id"), str)
        and item["card_id"] in cards_by_id
    ]
    if not evidence_cards:
        raise IdeationError("Gap candidate has no matching source cards")

    evidence = [
        {
            "evidence_id": f"{card.id}#c0",
            "card_id": card.id,
            "source": card.source,
            "url": card.url,
            "title": card.name,
            "quote": card.problem or card.summary,
        }
        for card in evidence_cards
    ]
    sources = sorted({card.source for card in evidence_cards})
    customers = Counter(
        card.customer.strip()
        for card in evidence_cards
        if card.customer.strip()
    )
    target_users = (
        customers.most_common(1)[0][0]
        if customers
        else f"people working in {niche.replace('-', ' ')}"
    )
    readable_niche = niche.replace("-", " ")
    title = f"{readable_niche.title()} {phrase.title()} Helper"
    hypothesis = (
        f"A small workflow tool for {target_users} focused on the recurring "
        f"theme '{phrase}'. This is a product hypothesis, not a validated demand claim."
    )
    skeptic_concerns = [
        "Repeated wording does not prove that the underlying need is unmet.",
        "The snapshot does not establish market size, willingness to pay, or competitor coverage.",
    ]
    if len(sources) < 2:
        skeptic_concerns.append(
            "The supporting cards come from only one source, limiting independent corroboration."
        )

    debate = []
    for round_number in DEBATE_ROUND_NUMBERS:
        if round_number > max_rounds:
            break
        if round_number == 1:
            proposal = f"Propose validating a focused workflow around '{phrase}' for {target_users}."
        else:
            proposal = (
                f"Narrow the MVP to one user workflow related to '{phrase}', then test "
                "the assumption with interviews before expanding."
            )
        debate.extend(
            [
                {
                    "round": round_number,
                    "agent": "ideator",
                    "message": proposal,
                    "evidence_ids": [item["evidence_id"] for item in evidence],
                },
                {
                    "round": round_number,
                    "agent": "gap_analyst",
                    "message": (
                        f"The phrase appears across {candidate['card_count']} distinct cards "
                        f"from {len(sources)} source(s); this is a recurring-text signal only."
                    ),
                    "evidence_ids": [item["evidence_id"] for item in evidence],
                },
                {
                    "round": round_number,
                    "agent": "skeptic",
                    "message": " ".join(skeptic_concerns),
                    "evidence_ids": [item["evidence_id"] for item in evidence],
                },
            ]
        )

    return {
        "title": title,
        "niche": niche,
        "problem_signal": phrase,
        "hypothesis": hypothesis,
        "target_users": target_users,
        "validation_step": (
            f"Interview target users about '{phrase}' and test a minimal workflow before building further."
        ),
        "gap_analysis": {
            "supporting_card_count": candidate["card_count"],
            "source_count": len(sources),
            "sources": sources,
            "basis": candidate["basis"],
        },
        "skeptic_review": {
            "concerns": skeptic_concerns,
            "conclusion": "Evidence is insufficient to claim a validated market gap.",
        },
        "evidence": evidence,
        "debate": debate,
    }


def generate(
    payload: GenerateRequest | dict[str, object] | None = None,
    *,
    cards: Iterable[CardRecord | dict[str, object]] | None = None,
) -> dict[str, object]:
    request = (
        payload
        if isinstance(payload, GenerateRequest)
        else GenerateRequest.model_validate(payload or {})
    )
    try:
        records = (
            [
                item if isinstance(item, CardRecord) else CardRecord.model_validate(item)
                for item in cards
            ]
            if cards is not None
            else load_cards()
        )
        report = analyze(
            {
                "niches": request.niches,
                "min_support": request.min_support,
            },
            cards=records,
        )
    except (TypeError, ValidationError, SearchError, NicheAnalysisError) as error:
        raise IdeationError("Unable to generate ideas from valid evidence cards") from error

    cards_by_id = {card.id: card for card in records}
    candidates = report["gap_candidates"]
    if not isinstance(candidates, list):
        raise IdeationError("Gap analysis returned an invalid candidate list")
    ideas = [
        _idea_from_gap(candidate, cards_by_id, request.max_rounds)
        for candidate in candidates[: request.max_ideas]
        if isinstance(candidate, dict)
    ]
    return {
        "ideas": ideas,
        "cards_analyzed": len(records),
        "max_rounds": request.max_rounds,
        "debate_round_limit": MAX_DEBATE_ROUNDS,
        "agent_implementation": "deterministic_baseline",
        "reason": (
            None
            if ideas
            else "No recurring problem signals met the minimum evidence threshold."
        ),
        "limitations": [
            "Recurring text is a candidate signal, not proof of unmet demand.",
            "Debate roles use deterministic templates; they are not independent language models.",
        ],
    }


@app.post(
    "/generate",
    responses={503: {"description": "Knowledge-base snapshot could not be loaded."}},
)
def generate_endpoint(payload: GenerateRequest) -> dict[str, object]:
    try:
        return generate(payload)
    except IdeationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


app.add_api_route("/health", niche_health, methods=["GET"])
app.add_api_route(
    "/ready",
    niche_ready,
    methods=["GET"],
    responses={503: {"description": "Knowledge-base snapshot could not be loaded."}},
)
