import os
import time
from datetime import datetime
from typing import Callable, Literal, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from services.verdict.src.engine import DIMENSIONS


Source = Literal["hackernews", "github", "reddit", "producthunt"]
Dimension = Literal[
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
]
ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


class UpstreamError(RuntimeError):
    pass


class UpstreamContractError(UpstreamError):
    pass


class SearchItem(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=300)
    card_id: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1)
    source: Source
    url: str = Field(min_length=1)
    retrieved_at: datetime
    fetched_at: datetime
    score: float = Field(ge=0, allow_inf_nan=False)
    niche_tags: list[str] = Field(default_factory=list)
    verified: bool = True

    @field_validator("url")
    @classmethod
    def validate_public_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Evidence URL must use HTTP or HTTPS")
        return value


class SearchResponse(BaseModel):
    items: list[SearchItem]
    total: int = Field(ge=0)


class IdeationEvidence(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=300)
    card_id: str = Field(min_length=1, max_length=200)
    source: Source
    url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    quote: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def validate_public_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Evidence URL must use HTTP or HTTPS")
        return value


class GeneratedIdea(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    niche: str = Field(min_length=1, max_length=100)
    problem_signal: str = Field(min_length=1)
    hypothesis: str = Field(min_length=1)
    target_users: str = Field(min_length=1)
    validation_step: str = Field(min_length=1)
    gap_analysis: dict
    skeptic_review: dict
    evidence: list[IdeationEvidence]
    debate: list[dict]


class IdeationResponse(BaseModel):
    ideas: list[GeneratedIdea]
    cards_analyzed: int = Field(ge=0)
    max_rounds: int = Field(ge=1, le=3)
    debate_round_limit: int = Field(ge=1, le=3)
    agent_implementation: str
    reason: str | None
    limitations: list[str]


class ScoreItem(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    features: dict
    reason: str
    rubric_version: str
    model: str


class ScoreResponse(BaseModel):
    scores: list[ScoreItem]
    parallel: bool
    model: str


def validate_service_configuration(*, required=False):
    urls = {
        "KB_URL": os.getenv("KB_URL"),
        "SCORER_URL": os.getenv("SCORER_URL"),
    }
    configured = [bool(value) for value in urls.values()]
    if any(configured) and not all(configured):
        raise RuntimeError("KB_URL and SCORER_URL must be configured together")
    if required and not all(configured):
        raise RuntimeError("KB_URL and SCORER_URL are required for integrated workflows")
    for name, value in urls.items():
        if not value:
            continue
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError(f"{name} must be a valid HTTP(S) service base URL")
    _retry_settings()
    return all(configured)


def validate_ideation_configuration(*, required=False):
    value = os.getenv("IDEATION_URL")
    if required and not value:
        raise RuntimeError("IDEATION_URL is required for integrated discovery")
    if value:
        if not validate_service_configuration(required=True):
            raise RuntimeError("IDEATION_URL requires KB_URL and SCORER_URL")
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError("IDEATION_URL must be a valid HTTP(S) service base URL")
    return bool(value)


def _retry_settings():
    try:
        timeout = float(os.getenv("UPSTREAM_TIMEOUT_SECONDS", "5"))
        retries = int(os.getenv("UPSTREAM_MAX_RETRIES", "2"))
        backoff = float(os.getenv("UPSTREAM_RETRY_BACKOFF_SECONDS", "0.1"))
    except ValueError as exc:
        raise RuntimeError("Upstream timeout and retry settings must be numeric") from exc
    if not 0 < timeout <= 60:
        raise RuntimeError("UPSTREAM_TIMEOUT_SECONDS must be between 0 and 60")
    if not 0 <= retries <= 5:
        raise RuntimeError("UPSTREAM_MAX_RETRIES must be between 0 and 5")
    if not 0 <= backoff <= 5:
        raise RuntimeError("UPSTREAM_RETRY_BACKOFF_SECONDS must be between 0 and 5")
    return timeout, retries, backoff


def _post_json(service, base_url, path, payload, response_model, retry_callback=None):
    timeout, retries, backoff = _retry_settings()
    url = f"{base_url.rstrip('/')}{path}"
    for attempt in range(retries + 1):
        try:
            response = httpx.post(url, json=payload, timeout=timeout)
        except httpx.RequestError as exc:
            if attempt < retries:
                if retry_callback:
                    retry_callback()
                time.sleep(backoff * (2 ** attempt))
                continue
            raise UpstreamError(
                f"{service} request failed after {attempt + 1} attempts"
            ) from exc

        if response.status_code >= 500:
            if attempt < retries:
                if retry_callback:
                    retry_callback()
                time.sleep(backoff * (2 ** attempt))
                continue
            raise UpstreamError(
                f"{service} returned HTTP {response.status_code} after {attempt + 1} attempts"
            )
        if response.status_code >= 400:
            raise UpstreamError(f"{service} returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise UpstreamContractError(f"{service} returned invalid JSON") from exc
        try:
            return response_model.model_validate(body)
        except ValidationError as exc:
            raise UpstreamContractError(f"{service} returned an invalid response") from exc

    raise UpstreamError(f"{service} request exhausted retries")


def search_evidence(query, niches, limit=10, retry_callback: Callable[[], None] | None = None):
    validate_service_configuration(required=True)
    response = _post_json(
        "Knowledge base",
        os.environ["KB_URL"],
        "/search",
        {
            "query": query,
            "sources": [],
            "niches": niches,
            "limit": min(100, max(1, int(limit))),
        },
        SearchResponse,
        retry_callback,
    )
    return [item.model_dump(mode="json") for item in response.items]


def generate_ideas(niches, max_ideas=5, max_rounds=3, retry_callback=None):
    validate_service_configuration(required=True)
    validate_ideation_configuration(required=True)
    response = _post_json(
        "Ideation service",
        os.environ["IDEATION_URL"],
        "/generate",
        {
            "niches": niches,
            "min_support": 2,
            "max_ideas": min(10, max(1, int(max_ideas))),
            "max_rounds": min(3, max(1, int(max_rounds))),
        },
        IdeationResponse,
        retry_callback,
    )
    return response.model_dump(mode="json")


def score_idea(idea, profile, evidence, retry_callback: Callable[[], None] | None = None):
    validate_service_configuration(required=True)
    accepted_evidence = [item for item in evidence if item.get("verified") is True]
    profile_payload = {
        key: profile[key]
        for key in (
            "hours_per_week",
            "weeks_available",
            "team_size",
            "learning_priorities",
            "skills",
            "skill_levels",
            "available_technology",
        )
        if profile.get(key) is not None
    }
    idea_payload = {
        key: idea[key]
        for key in (
            "title",
            "description",
            "estimated_hours",
            "direct_competitor_count",
            "market_saturated",
            "underserved_segment",
            "target_segment",
            "differentiators",
            "unaddressed_gap",
            "risk_blocker",
            "risk_flags",
            "mitigations",
            "skills_to_learn",
        )
        if idea.get(key) is not None
    }
    idea_payload["problem"] = idea_payload.pop("description", "")
    request = {
        "idea": idea_payload,
        "evidence": [
            {
                "evidence_id": item["evidence_id"],
                "card_id": item["card_id"],
                "source": item["source"],
                "text": item["quote"],
            }
            for item in accepted_evidence
        ],
        "profile": profile_payload,
    }
    response = _post_json(
        "Scoring service",
        os.environ["SCORER_URL"],
        "/score-all",
        request,
        ScoreResponse,
        retry_callback,
    )
    dimensions = [item.dimension for item in response.scores]
    if len(dimensions) != len(DIMENSIONS) or set(dimensions) != set(DIMENSIONS):
        raise UpstreamContractError("Scoring service must return all six dimensions")
    evidence_ids = {item["evidence_id"] for item in accepted_evidence}
    if any(not set(item.evidence_ids).issubset(evidence_ids) for item in response.scores):
        raise UpstreamContractError("Scoring service returned unknown evidence IDs")
    return [item.model_dump() for item in response.scores]
