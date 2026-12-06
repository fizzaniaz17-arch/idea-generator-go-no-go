from typing import Literal
from pydantic import BaseModel, Field
from pydantic import field_validator


def _normalize_email(value):
    value = value.strip().lower()
    local, separator, domain = value.partition("@")
    domain_labels = domain.split(".")
    if (
        not separator
        or "@" in domain
        or not local
        or any(character.isspace() for character in value)
        or len(domain_labels) < 2
        or any(not label for label in domain_labels)
    ):
        raise ValueError("A valid email address is required")
    return value


class StudentProfile(BaseModel):
    user_id: str
    name: str | None = Field(default=None, max_length=120)
    degree: str | None = Field(default=None, max_length=120)
    university: str | None = Field(default=None, max_length=160)
    campus: str | None = Field(default=None, max_length=120)
    skills: list[str] = Field(default_factory=list, max_length=50)
    skill_levels: dict[str, Literal["beginner", "intermediate", "advanced"]] = Field(
        default_factory=dict,
    )
    learning_priorities: list[str] = Field(default_factory=list, max_length=50)
    career_priorities: list[str] = Field(default_factory=list, max_length=30)
    hours_per_week: float | None = Field(default=None, ge=1, le=168)
    weeks_available: int | None = Field(default=None, ge=1, le=52)
    team_size: int | None = Field(default=None, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] | None = None
    goal: Literal["startup", "portfolio", "course_project"] | None = None
    project_budget_usd: float | None = Field(default=None, ge=0, le=100_000)
    available_technology: list[str] = Field(default_factory=list, max_length=50)
    interests: list[str] = Field(default_factory=list, max_length=30)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        return _normalize_email(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        return _normalize_email(value)


class IdeaInput(BaseModel):
    id: str | None = None
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=10, max_length=5000)
    niche_tags: list[str] = Field(default_factory=list, max_length=20)
    estimated_hours: float | None = Field(default=None, ge=1, le=100_000)


class DiscoverRequest(BaseModel):
    niche: str | None = Field(default=None, max_length=100)
    interests: list[str] = Field(default_factory=list, max_length=30)
    deep_search: bool = False
    budget_usd: float = Field(default=1.0, ge=0, le=1000)
    token_ceiling: int | None = Field(default=None, ge=1, le=1_000_000)
    page_ceiling: int | None = Field(default=None, ge=1, le=10_000)


class ValidateRequest(BaseModel):
    idea: IdeaInput
    deep_search: bool = False
    budget_usd: float = Field(default=1.0, ge=0, le=1000)
    token_ceiling: int | None = Field(default=None, ge=1, le=1_000_000)
    page_ceiling: int | None = Field(default=None, ge=1, le=10_000)


class ApprovalRequest(BaseModel):
    decision: Literal["approve", "decline"]
    approved_budget_usd: float | None = Field(default=None, ge=0, le=5)
    approved_token_ceiling: int | None = Field(default=None, ge=1, le=1_000_000)
    approved_page_ceiling: int | None = Field(default=None, ge=1, le=10_000)


class AnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)


class WhatIfRequest(BaseModel):
    idea_id: str
    dimension: Literal[
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    score: float = Field(ge=0, le=5)


class ChallengeRequest(BaseModel):
    idea_id: str
    claim: str = Field(min_length=3, max_length=1000)
    dimension: Literal[
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)


class EvidenceItem(BaseModel):
    evidence_id: str
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str
    verified: bool = False


class CriticClaim(BaseModel):
    text: str = Field(min_length=3, max_length=1000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)


class CriticRequest(BaseModel):
    claims: list[CriticClaim] = Field(max_length=100)
    evidence: list[EvidenceItem] = Field(max_length=500)


class PublicCriticRequest(BaseModel):
    idea_id: str
    claims: list[CriticClaim] = Field(max_length=100)


class DimensionScore(BaseModel):
    dimension: Literal[
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    features: dict = Field(default_factory=dict)
    reason: str
    rubric_version: str
    model: str


class Idea(BaseModel):
    id: str
    title: str
    description: str
    niche_tags: list[str] = Field(default_factory=list)
