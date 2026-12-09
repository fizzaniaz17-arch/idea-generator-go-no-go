import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.scorer.src.model_backend import (
    HostedFallbackScorer,
    ModelOutputError,
    QLoRAScorer,
    load_configured_fallback_scorer,
    load_configured_scorer,
)

Dimension = Literal[
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
]
DIMENSIONS: tuple[Dimension, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
MODEL_NAME = "heuristic-scorer@v1"
RUBRIC_VERSION = 3
logger = logging.getLogger(__name__)


class RubricInput(BaseModel):
    dimension: Dimension = "demand_pain"
    version: Literal[3, 4] = RUBRIC_VERSION
    scale: str = "0-5"
    anchors: dict[int, str] = Field(default_factory=dict)


class IdeaFeatures(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    problem: str | None = Field(default=None, max_length=5_000)
    estimated_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    direct_competitor_count: int | None = Field(default=None, ge=0, le=1_000_000)
    market_saturated: bool | None = None
    underserved_segment: bool | None = None
    target_segment: str | None = Field(default=None, max_length=300)
    differentiators: list[str] | None = Field(default=None, max_length=50)
    unaddressed_gap: bool | None = None
    risk_blocker: bool | None = None
    risk_flags: list[str] | None = Field(default=None, max_length=50)
    mitigations: list[str] | None = Field(default=None, max_length=50)
    skills_to_learn: list[str] | None = Field(default=None, max_length=50)


class ScoringProfile(BaseModel):
    hours_per_week: float | None = Field(default=None, ge=0, le=168)
    weeks_available: int | None = Field(default=None, ge=1, le=520)
    team_size: int | None = Field(default=None, ge=1, le=100)
    learning_priorities: list[str] | None = Field(default=None, max_length=50)
    skills: list[str] | None = Field(default=None, max_length=50)
    skill_levels: dict[str, Literal["beginner", "intermediate", "advanced"]] | None = (
        None
    )
    available_technology: list[str] | None = Field(default=None, max_length=50)


class EvidenceInput(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=300)
    card_id: str | None = Field(default=None, min_length=1, max_length=200)
    source: str = Field(default="unknown", min_length=1, max_length=100)
    text: str | None = Field(default=None, max_length=3_000)


class ScoringContext(BaseModel):
    idea: IdeaFeatures
    evidence: list[EvidenceInput] = Field(default_factory=list, max_length=500)
    profile: ScoringProfile = Field(default_factory=ScoringProfile)


class ScoreInput(ScoringContext):
    rubric: RubricInput


class DemandPainFeatures(BaseModel):
    independent_card_count: int
    platform_count: int
    evidence_count: int


class CompetitionFeatures(BaseModel):
    direct_competitor_count: int | None
    underserved_segment: bool | None
    market_saturated: bool | None


class DifferentiationFeatures(BaseModel):
    differentiator_count: int | None
    has_target_segment: bool
    unaddressed_gap: bool | None


class FeasibilityFeatures(BaseModel):
    available_hours: float | None
    estimated_hours: float | None
    capacity_ratio: float | None


class RiskFeatures(BaseModel):
    risk_blocker: bool | None
    risk_flag_count: int | None
    mitigation_count: int | None


class LearningFeatures(BaseModel):
    target_skill_count: int | None
    matched_priority_count: int | None
    priority_coverage: float | None


class ScoreFields(BaseModel):
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    reason: str
    rubric_version: str
    model: str = MODEL_NAME


class DemandPainScore(ScoreFields):
    dimension: Literal["demand_pain"]
    features: DemandPainFeatures


class CompetitionScore(ScoreFields):
    dimension: Literal["competition"]
    features: CompetitionFeatures


class DifferentiationScore(ScoreFields):
    dimension: Literal["differentiation"]
    features: DifferentiationFeatures


class FeasibilityScore(ScoreFields):
    dimension: Literal["feasibility"]
    features: FeasibilityFeatures


class RiskScore(ScoreFields):
    dimension: Literal["risk"]
    features: RiskFeatures


class LearningScore(ScoreFields):
    dimension: Literal["learning"]
    features: LearningFeatures


ScoreResult = Annotated[
    DemandPainScore
    | CompetitionScore
    | DifferentiationScore
    | FeasibilityScore
    | RiskScore
    | LearningScore,
    Field(discriminator="dimension"),
]


class ScoringFailure(BaseModel):
    dimension: Dimension
    error_type: str
    fallback: Literal["neutral", "hosted_failed"] = "neutral"
    message: str = "Scoring failed; a low-confidence neutral fallback was returned."


class ScoreBatch(BaseModel):
    scores: list[ScoreResult]
    parallel: bool = True
    model: str = MODEL_NAME
    failures: list[ScoringFailure] = Field(default_factory=list)
    fallback_used: bool = False


_model_runtime: QLoRAScorer | None = None
_fallback_runtime: HostedFallbackScorer | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _model_runtime, _fallback_runtime
    _model_runtime = await asyncio.to_thread(load_configured_scorer)
    _fallback_runtime = await asyncio.to_thread(load_configured_fallback_scorer)
    try:
        yield
    finally:
        _model_runtime = None
        if _fallback_runtime is not None:
            _fallback_runtime.close()
        _fallback_runtime = None


app = FastAPI(title="Scoring Model", lifespan=lifespan)


def _score_demand_pain(
    payload: ScoringContext,
) -> tuple[float, float, DemandPainFeatures, str]:
    card_ids = {
        item.card_id or item.evidence_id.split("#", maxsplit=1)[0]
        for item in payload.evidence
    }
    platforms = {
        item.source.casefold()
        for item in payload.evidence
        if item.source.casefold() != "unknown"
    }
    independent_card_count = len(card_ids)
    platform_count = len(platforms)

    if independent_card_count >= 5 and platform_count >= 2:
        score, confidence = 5.0, 0.9
        reason = "Five or more independent cards across two or more platforms support recurring pain."
    elif independent_card_count >= 2:
        score, confidence = 3.0, 0.65
        reason = "Multiple cards support the problem, but the strongest evidence anchor is not met."
    elif independent_card_count == 1:
        score, confidence = 1.0, 0.4
        reason = "Only one independent card supports the problem."
    else:
        score, confidence = 0.0, 0.2
        reason = "No evidence cards support the problem."

    features = DemandPainFeatures(
        independent_card_count=independent_card_count,
        platform_count=platform_count,
        evidence_count=len(payload.evidence),
    )
    return score, confidence, features, reason


def _score_competition(
    payload: ScoringContext,
) -> tuple[float, float, CompetitionFeatures, str]:
    idea = payload.idea
    count = idea.direct_competitor_count
    underserved = idea.underserved_segment
    saturated = idea.market_saturated
    features = CompetitionFeatures(
        direct_competitor_count=count,
        underserved_segment=underserved,
        market_saturated=saturated,
    )

    if count is None:
        if saturated is True:
            return 0.0, 0.85, features, "The supplied market assessment marks the market as saturated."
        return (
            2.5,
            0.15,
            features,
            "Competitor evidence was not supplied; the neutral score has low confidence.",
        )
    if saturated is True:
        return 0.0, 0.85, features, "The supplied market assessment marks the market as saturated."
    if count == 0:
        score = 5.0 if underserved is True else 4.0
        return score, 0.65, features, "No direct competitors were supplied."
    if underserved is True:
        return 3.0, 0.65, features, "Competitors exist, with a stated underserved segment."
    if count is not None and count <= 2:
        return 2.0, 0.55, features, "Some direct competitors are present."
    if count is not None and count <= 5:
        return 1.0, 0.65, features, "Several direct competitors are present."
    return 0.0, 0.75, features, "The supplied competitor count indicates a crowded market."


def _score_differentiation(
    payload: ScoringContext,
) -> tuple[float, float, DifferentiationFeatures, str]:
    idea = payload.idea
    differentiators = idea.differentiators
    has_segment = bool(idea.target_segment and idea.target_segment.strip())
    count = len(
        {
            item.casefold().strip()
            for item in differentiators or []
            if item.strip()
        }
    )
    features = DifferentiationFeatures(
        differentiator_count=count if differentiators is not None else None,
        has_target_segment=has_segment,
        unaddressed_gap=idea.unaddressed_gap,
    )

    if differentiators is None:
        return (
            2.5,
            0.15,
            features,
            "Differentiation details were not supplied; the neutral score has low confidence.",
        )
    if not count:
        return 0.0, 0.5, features, "No meaningful differentiators were supplied."
    if idea.unaddressed_gap is True and has_segment:
        return 5.0, 0.75, features, "A distinct feature and a stated unaddressed segment gap were supplied."
    if has_segment:
        return 3.0, 0.65, features, "Differentiators are tied to a named target segment."
    return 1.0, 0.45, features, "Differentiators are listed without a named target segment."


def _score_feasibility(
    payload: ScoringContext,
) -> tuple[float, float, FeasibilityFeatures, str]:
    idea = payload.idea
    profile = payload.profile
    estimated = idea.estimated_hours
    hours_per_week = profile.hours_per_week
    weeks_available = profile.weeks_available
    team_size = profile.team_size
    if (
        estimated is None
        or hours_per_week is None
        or weeks_available is None
        or team_size is None
    ):
        features = FeasibilityFeatures(
            available_hours=None,
            estimated_hours=estimated,
            capacity_ratio=None,
        )
        return (
            2.5,
            0.15,
            features,
            "Build estimate or available capacity was not supplied; the neutral score has low confidence.",
        )

    available = hours_per_week * weeks_available * team_size
    ratio = available / estimated if estimated > 0 else None
    if estimated == 0 or (ratio is not None and ratio >= 1.5):
        score, reason = 5.0, "Available capacity has a substantial margin over the build estimate."
    elif ratio is not None and ratio >= 1:
        score, reason = 3.0, "The idea fits available capacity with scope control."
    elif ratio is not None and ratio >= 0.5:
        score, reason = 1.0, "The build estimate is close to or beyond available capacity."
    else:
        score, reason = 0.0, "The estimated work exceeds available capacity."
    features = FeasibilityFeatures(
        available_hours=available,
        estimated_hours=estimated,
        capacity_ratio=ratio,
    )
    return score, 0.85, features, reason


def _score_risk(
    payload: ScoringContext,
) -> tuple[float, float, RiskFeatures, str]:
    idea = payload.idea
    flags = idea.risk_flags
    mitigations = idea.mitigations
    features = RiskFeatures(
        risk_blocker=idea.risk_blocker,
        risk_flag_count=len(flags) if flags is not None else None,
        mitigation_count=len(mitigations) if mitigations is not None else None,
    )

    if idea.risk_blocker is True:
        return 0.0, 0.9, features, "A blocking risk was explicitly supplied."
    if flags is None and idea.risk_blocker is None:
        return (
            2.5,
            0.15,
            features,
            "Risk information was not supplied; the neutral score has low confidence.",
        )
    if flags == [] and idea.risk_blocker is False:
        return 5.0, 0.65, features, "No known blocker or unresolved risk was supplied."
    if flags and mitigations and len(mitigations) >= len(flags):
        return 3.0, 0.6, features, "Supplied risks have a corresponding mitigation."
    if flags:
        return 1.0, 0.55, features, "One or more supplied risks lack a corresponding mitigation."
    return 3.0, 0.4, features, "Some risk details are available, but coverage is incomplete."


def _score_learning(
    payload: ScoringContext,
) -> tuple[float, float, LearningFeatures, str]:
    target_skills = payload.idea.skills_to_learn
    priorities = payload.profile.learning_priorities
    if target_skills is None or priorities is None:
        features = LearningFeatures(
            target_skill_count=len(target_skills) if target_skills is not None else None,
            matched_priority_count=None,
            priority_coverage=None,
        )
        return (
            2.5,
            0.15,
            features,
            "Target skills or learning priorities were not supplied; the neutral score has low confidence.",
        )

    normalized_targets = {skill.casefold().strip() for skill in target_skills if skill.strip()}
    normalized_priorities = {
        skill.casefold().strip()
        for skill in priorities
        if skill.strip()
    }
    matches = len(normalized_targets & normalized_priorities)
    coverage = matches / len(normalized_targets) if normalized_targets else 0.0
    if matches >= 2 and coverage >= 0.75:
        score, reason = 5.0, "Learning outcomes align with multiple stated skill priorities."
    elif matches:
        score, reason = 3.0, "At least one learning outcome matches a stated skill priority."
    elif normalized_targets:
        score, reason = 1.0, "No stated learning priority matches the target skills."
    else:
        score, reason = 0.0, "No target skills to learn were supplied."
    features = LearningFeatures(
        target_skill_count=len(normalized_targets),
        matched_priority_count=matches,
        priority_coverage=coverage,
    )
    return score, 0.7, features, reason


SCORERS = {
    "demand_pain": _score_demand_pain,
    "competition": _score_competition,
    "differentiation": _score_differentiation,
    "feasibility": _score_feasibility,
    "risk": _score_risk,
    "learning": _score_learning,
}
SCORE_MODELS = {
    "demand_pain": DemandPainScore,
    "competition": CompetitionScore,
    "differentiation": DifferentiationScore,
    "feasibility": FeasibilityScore,
    "risk": RiskScore,
    "learning": LearningScore,
}


class _HostedFallbackFailedError(RuntimeError):
    def __init__(self, cause: Exception) -> None:
        super().__init__(type(cause).__name__)
        self.cause = cause


def _score_with_model_and_fallback(
    runtime: QLoRAScorer,
    payload: ScoringContext,
    dimension: Dimension,
    *,
    rubric_version: int,
) -> tuple[dict[str, Any], str, bool]:
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            prediction = runtime.score(
                payload,
                dimension,
                rubric_version=rubric_version,
            )
            return prediction, runtime.model_name, False
        except ModelOutputError as exc:
            last_error = exc
            if attempt == 0:
                logger.warning(
                    "Fine-tuned scorer output invalid for %s (%s); retrying once.",
                    dimension,
                    type(exc).__name__,
                )
                continue
            break
        except (ArithmeticError, RuntimeError, TypeError, ValueError) as exc:
            last_error = exc
            break

    fallback_runtime = _fallback_runtime
    if fallback_runtime is not None:
        try:
            prediction = fallback_runtime.score(
                payload,
                dimension,
                rubric_version=rubric_version,
            )
            return prediction, fallback_runtime.model_name, True
        except (
            ModelOutputError,
            ArithmeticError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as fallback_exc:
            raise _HostedFallbackFailedError(fallback_exc) from fallback_exc

    assert last_error is not None
    raise last_error


def _score_dimension_with_metadata(
    payload: ScoringContext,
    dimension: Dimension,
    *,
    rubric_version: int = RUBRIC_VERSION,
) -> tuple[ScoreResult, bool]:
    score_value, confidence, features, reason = SCORERS[dimension](payload)
    model_name = MODEL_NAME
    evidence_ids = list(dict.fromkeys(item.evidence_id for item in payload.evidence))
    used_fallback = False
    runtime = _model_runtime
    if runtime is not None:
        prediction, model_name, used_fallback = _score_with_model_and_fallback(
            runtime,
            payload,
            dimension,
            rubric_version=rubric_version,
        )
        score_value = prediction["score"]
        reason = prediction["reason"]
        evidence_ids = prediction["evidence_ids"]
    result_model = SCORE_MODELS[dimension]
    result = result_model(
        dimension=dimension,
        score=score_value,
        confidence=confidence,
        evidence_ids=evidence_ids,
        features=features,
        reason=reason,
        rubric_version=f"{dimension}@v{rubric_version}",
        model=model_name,
    )
    return result, used_fallback


def score_dimension(
    payload: ScoringContext,
    dimension: Dimension,
    *,
    rubric_version: int = RUBRIC_VERSION,
) -> ScoreResult:
    result, _ = _score_dimension_with_metadata(
        payload,
        dimension,
        rubric_version=rubric_version,
    )
    return result


def _fallback_score(dimension: Dimension, payload: ScoringContext) -> ScoreResult:
    idea = payload.idea
    profile = payload.profile
    card_ids = {
        item.card_id or item.evidence_id.split("#", maxsplit=1)[0]
        for item in payload.evidence
    }
    platforms = {
        item.source.casefold()
        for item in payload.evidence
        if item.source.casefold() != "unknown"
    }
    differentiators = idea.differentiators
    differentiator_count = (
        len({item.casefold().strip() for item in differentiators if item.strip()})
        if differentiators is not None
        else None
    )
    available_hours = None
    if (
        profile.hours_per_week is not None
        and profile.weeks_available is not None
        and profile.team_size is not None
    ):
        available_hours = (
            profile.hours_per_week * profile.weeks_available * profile.team_size
        )
    capacity_ratio = (
        available_hours / idea.estimated_hours
        if available_hours is not None and idea.estimated_hours
        else None
    )
    fallback_features = {
        "demand_pain": DemandPainFeatures(
            independent_card_count=len(card_ids),
            platform_count=len(platforms),
            evidence_count=len(payload.evidence),
        ),
        "competition": CompetitionFeatures(
            direct_competitor_count=idea.direct_competitor_count,
            underserved_segment=idea.underserved_segment,
            market_saturated=idea.market_saturated,
        ),
        "differentiation": DifferentiationFeatures(
            differentiator_count=differentiator_count,
            has_target_segment=bool(idea.target_segment and idea.target_segment.strip()),
            unaddressed_gap=idea.unaddressed_gap,
        ),
        "feasibility": FeasibilityFeatures(
            available_hours=available_hours,
            estimated_hours=payload.idea.estimated_hours,
            capacity_ratio=capacity_ratio,
        ),
        "risk": RiskFeatures(
            risk_blocker=idea.risk_blocker,
            risk_flag_count=len(idea.risk_flags) if idea.risk_flags is not None else None,
            mitigation_count=len(idea.mitigations) if idea.mitigations is not None else None,
        ),
        "learning": LearningFeatures(
            target_skill_count=(
                len(idea.skills_to_learn) if idea.skills_to_learn is not None else None
            ),
            matched_priority_count=None,
            priority_coverage=None,
        ),
    }[dimension]
    return SCORE_MODELS[dimension](
        dimension=dimension,
        score=2.5,
        confidence=0.0,
        evidence_ids=[],
        features=fallback_features,
        reason="Scoring failed; a low-confidence neutral fallback was returned.",
        rubric_version=f"{dimension}@v{RUBRIC_VERSION}",
        model=f"{MODEL_NAME}:fallback",
    )


@app.post("/score", response_model=ScoreResult)
def score(payload: ScoreInput) -> ScoreResult:
    if payload.rubric.version != RUBRIC_VERSION:
        if _model_runtime is None:
            raise HTTPException(
                status_code=422,
                detail="Rubric v4 requires an officially trained QLoRA adapter.",
            )
        if payload.rubric.version not in _model_runtime.rubric_versions:
            raise HTTPException(
                status_code=422,
                detail="Configured QLoRA adapter does not support the requested rubric version.",
            )
    return score_dimension(
        payload,
        payload.rubric.dimension,
        rubric_version=payload.rubric.version,
    )


@app.post("/score-all", response_model=ScoreBatch)
def score_all(payload: ScoringContext) -> ScoreBatch:
    if _model_runtime is not None:
        rubric_version = (
            RUBRIC_VERSION
            if RUBRIC_VERSION in _model_runtime.rubric_versions
            else max(_model_runtime.rubric_versions)
        )
        scores = []
        failures = []
        fallback_used = False
        for dimension in DIMENSIONS:
            try:
                result, used_hosted_fallback = _score_dimension_with_metadata(
                    payload,
                    dimension,
                    rubric_version=rubric_version,
                )
                scores.append(result)
                fallback_used = fallback_used or used_hosted_fallback
            except _HostedFallbackFailedError as exc:
                logger.error(
                    "Hosted fallback scoring dimension %s failed with %s; "
                    "returning a neutral fallback.",
                    dimension,
                    type(exc.cause).__name__,
                )
                fallback_used = True
                scores.append(_fallback_score(dimension, payload))
                failures.append(
                    ScoringFailure(
                        dimension=dimension,
                        error_type=type(exc.cause).__name__,
                        fallback="hosted_failed",
                    )
                )
            except (ArithmeticError, RuntimeError, TypeError, ValueError) as exc:
                logger.error(
                    "Fine-tuned scoring dimension %s failed with %s; "
                    "returning a neutral fallback.",
                    dimension,
                    type(exc).__name__,
                )
                fallback_used = True
                scores.append(_fallback_score(dimension, payload))
                failures.append(
                    ScoringFailure(
                        dimension=dimension,
                        error_type=type(exc).__name__,
                        fallback="neutral",
                    )
                )
        return ScoreBatch(
            scores=scores,
            parallel=False,
            model=_model_runtime.model_name,
            failures=failures,
            fallback_used=fallback_used,
        )

    with ThreadPoolExecutor(max_workers=len(DIMENSIONS)) as executor:
        futures = {
            dimension: executor.submit(score_dimension, payload, dimension)
            for dimension in DIMENSIONS
        }
        results = []
        failures = []
        for dimension, future in futures.items():
            try:
                results.append(future.result())
            except (ArithmeticError, TypeError, ValueError) as exc:
                logger.error(
                    "Scoring dimension %s failed with %s; returning a neutral fallback.",
                    dimension,
                    type(exc).__name__,
                )
                results.append(_fallback_score(dimension, payload))
                failures.append(
                    ScoringFailure(dimension=dimension, error_type=type(exc).__name__)
                )
    return ScoreBatch(
        scores=results,
        failures=failures,
        fallback_used=bool(failures),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str | bool]:
    backend = os.getenv("SCORER_MODEL_BACKEND", "heuristic").casefold()
    if backend == "qlora" and _model_runtime is None:
        raise HTTPException(status_code=503, detail="Fine-tuned scorer is not loaded")
    if backend not in {"heuristic", "qlora"}:
        raise HTTPException(status_code=503, detail="Scorer backend configuration is invalid")
    response: dict[str, str | bool] = {
        "status": "ready",
        "model": _model_runtime.model_name if _model_runtime is not None else MODEL_NAME,
    }
    if _fallback_runtime is not None:
        response["fallback_configured"] = True
    return response
