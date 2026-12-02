from fastapi import FastAPI
from pydantic import BaseModel, Field

from .engine import VerdictEngine

app = FastAPI(title="Verdict Engine")
engine = VerdictEngine()


class VerdictInput(BaseModel):
    idea_id: str
    version: int = 1
    profile_goal: str = "portfolio"
    scores: list[dict]
    gates: dict[str, str] = Field(default_factory=dict)
    source_count: int = 0
    platform_count: int = 0
    estimated_hours: float = 0
    available_hours: float = 0
    duplicate: dict | None = None
    risk_blocker: str | None = None
    weights: dict[str, float] | None = None
    thresholds: dict[str, float] | None = None


@app.post("/verdict")
def verdict(payload: VerdictInput):
    return engine.evaluate(payload.model_dump())


@app.post("/whatif")
def what_if(payload: dict):
    return engine.what_if(payload)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    return {"status": "ready"}
