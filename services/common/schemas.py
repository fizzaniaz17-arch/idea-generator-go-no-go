from typing import Literal
from pydantic import BaseModel, Field


class StudentProfile(BaseModel):
    user_id: str
    skills: list[str] = Field(default_factory=list)
    hours_per_week: float = Field(default=10, ge=1, le=168)
    weeks_available: int = Field(default=12, ge=1, le=52)
    team_size: int = Field(default=2, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Literal["startup", "portfolio", "course_project"] = "course_project"
    interests: list[str] = Field(default_factory=list)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class EvidenceItem(BaseModel):
    evidence_id: str
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str


class DimensionScore(BaseModel):
    dimension: str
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
