from fastapi import FastAPI, HTTPException
from typing import Literal
from pydantic import BaseModel

from services.common.schemas import DimensionScore
from .engine import VerdictEngine

app = FastAPI(title="Verdict Engine")
engine = VerdictEngine()


class VerdictInput(BaseModel):
    idea_id: str
    version: int = 1
    profile_goal: Literal["startup", "portfolio", "course_project"] | None = None
    scores: list[DimensionScore]
    source_count: int
    platform_count: int
    estimated_hours: float | None = None
    available_hours: float | None = None
    duplicate: dict | None = None
    risk_blocker: str | None = None
    weights: dict[str, float] | None = None
    thresholds: dict[str, float] | None = None


@app.post("/verdict")
def verdict(payload: VerdictInput):
    try:
        return engine.evaluate(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/whatif")
def what_if(payload: dict):
    try:
        return engine.what_if(payload)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    return {"status": "ready"}
