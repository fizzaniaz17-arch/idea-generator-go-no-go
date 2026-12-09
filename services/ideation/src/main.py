import re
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
DEFEATING_STAGES = frozenset({"saturated", "sunset", "archived"})
DEFEATING_TERMS = (
    "saturated",
    "crowded",
    "overcrowded",
    "shut down",
    "discontinued",
    "abandoned",
    "no demand",
    "failed",
)
DEFEATING_TERM_PATTERN = re.compile(
    r"(?<![a-z0-9])("
    + "|".join(re.escape(term) for term in DEFEATING_TERMS)
    + r")(?![a-z0-9])",
    re.IGNORECASE,
)


class GenerateRequest(BaseModel):
    niches: list[str] = Field(default_factory=list, max_length=20)
    min_support: int = Field(default=2, ge=2, le=100)
    max_ideas: int = Field(default=5, ge=1, le=10)
    max_rounds: int = Field(default=3, ge=1, le=MAX_DEBATE_ROUNDS)
    strict_skeptic: bool = False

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


def _find_defeating_signals(
    evidence_cards: Iterable[CardRecord],
) -> list[tuple[CardRecord, list[str]]]:
    """Identify evidence cards containing saturation, shutdown, or failure signals."""
    findings: list[tuple[CardRecord, list[str]]] = []
    for card in evidence_cards:
        signals: list[str] = []
        stage = card.stage.casefold().strip()
        if stage in DEFEATING_STAGES:
            signals.append(f"stage={stage}")
        combined = f"{card.text} {card.problem} {card.summary}"
        seen_terms: set[str] = set()
        for match in DEFEATING_TERM_PATTERN.findall(combined):
            term = match.casefold()
            if term not in seen_terms:
                seen_terms.add(term)
                signals.append(f"term={term}")
        if signals:
            findings.append((card, signals))
    return findings


def evaluate_skeptic_objection(
    idea: dict[str, object],
    objection: dict[str, object],
    evidence_cards: Iterable[CardRecord],
) -> dict[str, object]:
    """Validate a skeptic objection against evidence cards; ignore unsupported objections."""
    valid_evidence_ids = {f"{card.id}#c0" for card in evidence_cards}
    raw_ids = objection.get("evidence_ids")
    matched_ids: list[str] = []
    if isinstance(raw_ids, (list, tuple, set)):
        for evidence_id in raw_ids:
            if (
                isinstance(evidence_id, str)
                and evidence_id in valid_evidence_ids
                and evidence_id not in matched_ids
            ):
                matched_ids.append(evidence_id)

    current_status = str(idea.get("status") or "retained")
    if not matched_ids:
        return {
            "accepted": False,
            "ignored": True,
            "action": "ignored",
            "resulting_status": current_status,
            "valid_evidence_ids": [],
            "reason": "Ignored skeptic objection without valid matching evidence_ids.",
        }

    requested_action = str(objection.get("action") or "reject").strip().lower()
    resulting_status = "revised" if requested_action == "revise" else "rejected"
    reason = str(objection.get("reason") or "Evidence-backed skeptic objection.").strip()
    return {
        "accepted": True,
        "ignored": False,
        "action": requested_action,
        "resulting_status": resulting_status,
        "valid_evidence_ids": matched_ids,
        "reason": reason,
    }


def _idea_from_gap(
    candidate: dict[str, object],
    cards_by_id: dict[str, CardRecord],
    max_rounds: int,
    *,
    strict_skeptic: bool = False,
    extra_objections: Iterable[dict[str, object]] | None = None,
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
    all_evidence_ids = [str(item["evidence_id"]) for item in evidence]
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
    validation_step = (
        f"Interview target users about '{phrase}' and test a minimal workflow before building further."
    )
    skeptic_concerns = [
        "Repeated wording does not prove that the underlying need is unmet.",
        "The snapshot does not establish market size, willingness to pay, or competitor coverage.",
    ]
    if len(sources) < 2:
        skeptic_concerns.append(
            "The supporting cards come from only one source, limiting independent corroboration."
        )

    idea_state: dict[str, object] = {
        "title": title,
        "status": "retained",
        "evidence": evidence,
    }
    defeating_findings = _find_defeating_signals(evidence_cards)
    candidate_objections: list[dict[str, object]] = []
    if defeating_findings:
        defeating_ids = [f"{card.id}#c0" for card, _ in defeating_findings]
        detail = "; ".join(
            f"{card.id} ({', '.join(signals)})"
            for card, signals in defeating_findings
        )
        candidate_objections.append(
            {
                "action": "reject",
                "reason": f"Skeptic rejected candidate due to defeating evidence: {detail}.",
                "evidence_ids": defeating_ids,
            }
        )
    elif strict_skeptic and len(sources) < 2:
        candidate_objections.append(
            {
                "action": "reject",
                "reason": (
                    f"Strict skeptic rejected single-source candidate "
                    f"({sources[0]} only; requires >= 2 independent sources)."
                ),
                "evidence_ids": all_evidence_ids,
            }
        )
    elif len(sources) == 1 and len(evidence_cards) >= 2 and max_rounds >= 2:
        candidate_objections.append(
            {
                "action": "revise",
                "reason": (
                    f"Narrowed MVP scope and required cross-source corroboration because all "
                    f"{len(evidence_cards)} supporting cards came from one source ({sources[0]})."
                ),
                "evidence_ids": all_evidence_ids,
            }
        )

    if extra_objections is not None:
        candidate_objections.extend(extra_objections)

    status = "retained"
    rejection_reason: str | None = None
    revision_reason: str | None = None
    defeating_evidence_ids: list[str] = []
    ignored_unsupported_objections: list[dict[str, object]] = []

    for objection in candidate_objections:
        evaluation = evaluate_skeptic_objection(idea_state, objection, evidence_cards)
        if evaluation["ignored"]:
            ignored_unsupported_objections.append(
                {
                    "reason": str(objection.get("reason") or ""),
                    "evidence_ids": list(objection.get("evidence_ids") or [])
                    if isinstance(objection.get("evidence_ids"), (list, tuple, set))
                    else [],
                    "ignore_reason": str(evaluation["reason"]),
                }
            )
            continue
        if evaluation["resulting_status"] == "rejected":
            status = "rejected"
            rejection_reason = str(evaluation["reason"])
            defeating_evidence_ids = list(evaluation["valid_evidence_ids"])
            idea_state["status"] = "rejected"
            break
        if evaluation["resulting_status"] == "revised" and status != "rejected":
            status = "revised"
            revision_reason = str(evaluation["reason"])
            idea_state["status"] = "revised"

    if status == "rejected" and rejection_reason is not None:
        skeptic_concerns.append(rejection_reason)
    elif status == "revised" and revision_reason is not None:
        hypothesis = (
            f"A narrowed-scope workflow prototype for {target_users} focused on '{phrase}', "
            f"contingent on cross-source corroboration beyond {sources[0]}."
        )
        validation_step = (
            f"Validate '{phrase}' with target users from independent channels outside "
            f"{sources[0]} before expanding scope."
        )

    debate: list[dict[str, object]] = []
    for round_number in DEBATE_ROUND_NUMBERS:
        if round_number > max_rounds:
            break
        if status == "rejected" and round_number == 1:
            debate.extend(
                [
                    {
                        "round": 1,
                        "agent": "ideator",
                        "message": f"Propose validating a focused workflow around '{phrase}' for {target_users}.",
                        "evidence_ids": all_evidence_ids,
                    },
                    {
                        "round": 1,
                        "agent": "gap_analyst",
                        "message": (
                            f"The phrase appears across {candidate['card_count']} distinct cards "
                            f"from {len(sources)} source(s); this is a recurring-text signal only."
                        ),
                        "evidence_ids": all_evidence_ids,
                    },
                    {
                        "round": 1,
                        "agent": "skeptic",
                        "message": rejection_reason,
                        "evidence_ids": defeating_evidence_ids,
                    },
                ]
            )
            break

        if round_number == 1:
            proposal = f"Propose validating a focused workflow around '{phrase}' for {target_users}."
            gap_message = (
                f"The phrase appears across {candidate['card_count']} distinct cards "
                f"from {len(sources)} source(s); this is a recurring-text signal only."
            )
            skeptic_message = " ".join(skeptic_concerns)
        elif status == "revised" and round_number == 2:
            proposal = (
                f"Revise '{title}' to narrow the MVP workflow around '{phrase}' and "
                f"require independent corroboration beyond {sources[0]} before building."
            )
            gap_message = (
                f"All {candidate['card_count']} supporting cards originate from {sources[0]}; "
                "cross-source corroboration remains unverified."
            )
            skeptic_message = (
                f"Single-source concern acknowledged; retaining as revised pending "
                f"corroboration outside {sources[0]}."
            )
        else:
            proposal = (
                f"Narrow the MVP to one user workflow related to '{phrase}', then test "
                "the assumption with interviews before expanding."
            )
            gap_message = (
                f"The phrase appears across {candidate['card_count']} distinct cards "
                f"from {len(sources)} source(s); this is a recurring-text signal only."
            )
            skeptic_message = " ".join(skeptic_concerns)

        debate.extend(
            [
                {
                    "round": round_number,
                    "agent": "ideator",
                    "message": proposal,
                    "evidence_ids": all_evidence_ids,
                },
                {
                    "round": round_number,
                    "agent": "gap_analyst",
                    "message": gap_message,
                    "evidence_ids": all_evidence_ids,
                },
                {
                    "round": round_number,
                    "agent": "skeptic",
                    "message": skeptic_message,
                    "evidence_ids": all_evidence_ids,
                },
            ]
        )

    skeptic_review: dict[str, object] = {
        "status": status,
        "concerns": skeptic_concerns,
        "conclusion": (
            rejection_reason
            if status == "rejected" and rejection_reason is not None
            else revision_reason
            if status == "revised" and revision_reason is not None
            else "Evidence is insufficient to claim a validated market gap."
        ),
    }
    if status == "rejected":
        skeptic_review["defeating_evidence_ids"] = defeating_evidence_ids

    result: dict[str, object] = {
        "title": title,
        "niche": niche,
        "status": status,
        "problem_signal": phrase,
        "hypothesis": hypothesis,
        "target_users": target_users,
        "validation_step": validation_step,
        "gap_analysis": {
            "supporting_card_count": candidate["card_count"],
            "source_count": len(sources),
            "sources": sources,
            "basis": candidate["basis"],
        },
        "skeptic_review": skeptic_review,
        "evidence": evidence,
        "debate": debate,
        "ignored_unsupported_objections": ignored_unsupported_objections,
    }
    if status == "rejected":
        result["rejection_reason"] = rejection_reason
        result["rejected_by"] = "skeptic"
        result["defeating_evidence_ids"] = defeating_evidence_ids
    elif status == "revised":
        result["revision_reason"] = revision_reason
    return result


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

    surviving_ideas: list[dict[str, object]] = []
    rejected_ideas: list[dict[str, object]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        evaluated = _idea_from_gap(
            candidate,
            cards_by_id,
            request.max_rounds,
            strict_skeptic=request.strict_skeptic,
        )
        if evaluated["status"] == "rejected":
            rejected_ideas.append(evaluated)
        else:
            surviving_ideas.append(evaluated)

    ideas = surviving_ideas[: request.max_ideas]
    if ideas:
        reason = None
    elif rejected_ideas:
        reason = "All candidate signals were rejected by the skeptic based on defeating evidence."
    else:
        reason = "No recurring problem signals met the minimum evidence threshold."

    return {
        "ideas": ideas,
        "rejected_ideas": rejected_ideas,
        "cards_analyzed": len(records),
        "max_rounds": request.max_rounds,
        "debate_round_limit": MAX_DEBATE_ROUNDS,
        "agent_implementation": "deterministic_baseline",
        "reason": reason,
        "limitations": [
            "Recurring text is a candidate signal, not proof of unmet demand.",
            "Debate roles and skeptic checks use deterministic rules and templates, not independent language models.",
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
