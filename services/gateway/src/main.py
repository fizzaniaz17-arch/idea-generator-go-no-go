import json
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse

from services.common.schemas import LoginRequest, RegisterRequest, StudentProfile
from services.common.storage import authenticate_user, create_user, init_db, load_profile, store_profile
from services.verdict.src.engine import VerdictEngine

@asynccontextmanager
async def lifespan(application: FastAPI):
    init_db()
    yield


app = FastAPI(title="Idea Generator Gateway", lifespan=lifespan)
engine = VerdictEngine()
tokens: dict[str, str] = {}
runs: dict[str, dict] = {}
traces: dict[str, list[dict]] = {}

CARDS = [
    {"card_id": "card_001", "name": "StudySync", "niche": "education", "source": "hackernews", "url": "https://news.ycombinator.com/", "quote": "Students repeatedly report slow coordination across study groups"},
    {"card_id": "card_002", "name": "CampusOps", "niche": "education", "source": "github", "url": "https://github.com/", "quote": "Course teams need lightweight project status and deadline tracking"},
    {"card_id": "card_003", "name": "DevExpense", "niche": "devtools", "source": "reddit", "url": "https://reddit.com/", "quote": "Small engineering teams need transparent cloud cost estimates"},
]


@app.get("/", response_class=HTMLResponse)
def index():
    page = Path(__file__).with_name("index.html")
    return page.read_text(encoding="utf-8")


@app.post("/auth/register")
def register(payload: RegisterRequest):
    try:
        user_id = create_user(payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    token = secrets.token_urlsafe(24)
    tokens[token] = user_id
    return {"token": token, "user_id": user_id}


@app.post("/auth/login")
def login(payload: LoginRequest):
    user_id = authenticate_user(payload.email, payload.password)
    if not user_id:
        raise HTTPException(401, "Invalid email or password")
    token = secrets.token_urlsafe(24)
    tokens[token] = user_id
    return {"token": token, "user_id": user_id}


def auth(authorization: str | None):
    if not authorization:
        raise HTTPException(401, "Authorization required")
    token = authorization.replace("Bearer ", "")
    user_id = tokens.get(token)
    if not user_id:
        raise HTTPException(401, "Invalid token")
    return user_id


@app.get("/profile")
def get_profile(authorization: str | None = Header(default=None)):
    user_id = auth(authorization)
    profile = load_profile(user_id)
    return profile or {"user_id": user_id, "skills": [], "hours_per_week": 10, "weeks_available": 12, "team_size": 2, "compute": "laptop", "goal": "course_project", "interests": []}


@app.put("/profile")
def update_profile(payload: StudentProfile, authorization: str | None = Header(default=None)):
    user_id = auth(authorization)
    payload.user_id = user_id
    store_profile(payload)
    return payload


def trace(run_id, step_id, agent, kind, tool, input_value, output, latency=20):
    traces.setdefault(run_id, []).append({
        "run_id": run_id, "step_id": step_id, "parent_step": max(0, step_id - 1),
        "agent": agent, "kind": kind, "tool": tool, "input": json.dumps(input_value),
        "output": json.dumps(output), "tokens_in": 120, "tokens_out": 80,
        "cost_usd": 0.0002, "latency_ms": latency, "retries": 0,
        "model": "heuristic-scorer@v1", "cache_hit": False, "error": None,
        "ts": datetime.now(timezone.utc).isoformat(),
    })


def score_idea(idea, profile):
    evidence = [card for card in CARDS if card["niche"] in profile.get("interests", []) or not profile.get("interests")]
    evidence = evidence[:3]
    available = profile["hours_per_week"] * profile["weeks_available"]
    estimate = float(idea.get("estimated_hours", max(50, 12 * profile["team_size"])))
    base = min(5, 2 + len(evidence) * 0.55)
    feasibility = min(5, 5 * available / max(estimate, 1))
    scores = [
        {"dimension": "demand_pain", "score": round(base, 1), "confidence": 0.72 if evidence else 0.2, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"n_sources": len(evidence)}, "reason": "Demand supported by public examples.", "rubric_version": "demand_pain@v3", "model": "heuristic-scorer@v1"},
        {"dimension": "competition", "score": float(idea.get("competition", 2.5)), "confidence": 0.68, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"n_sources": len(evidence)}, "reason": "Room for entry based on the available market evidence.", "rubric_version": "competition@v3", "model": "heuristic-scorer@v1"},
        {"dimension": "differentiation", "score": float(idea.get("differentiation", 3.0)), "confidence": 0.65, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"n_sources": len(evidence)}, "reason": "Differentiation reflects the proposed segment gap.", "rubric_version": "differentiation@v3", "model": "heuristic-scorer@v1"},
        {"dimension": "feasibility", "score": round(feasibility, 1), "confidence": 0.82, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"available_hours": available, "estimated_hours": estimate}, "reason": "Feasibility compares estimated work to the student profile.", "rubric_version": "feasibility@v3", "model": "heuristic-scorer@v1"},
        {"dimension": "risk", "score": float(idea.get("risk", 3.5)), "confidence": 0.75, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"blockers": 0}, "reason": "No known blocker was supplied.", "rubric_version": "risk@v3", "model": "heuristic-scorer@v1"},
        {"dimension": "learning", "score": float(idea.get("learning", 4.0)), "confidence": 0.76, "evidence_ids": [f"{c['card_id']}#c0" for c in evidence], "features": {"skills": profile["skills"]}, "reason": "Learning value reflects the profile goal and skills.", "rubric_version": "learning@v3", "model": "heuristic-scorer@v1"},
    ]
    return scores, evidence


@app.post("/discover")
def discover(payload: dict, authorization: str | None = Header(default=None)):
    user_id = auth(authorization)
    profile = load_profile(user_id) or {"user_id": user_id, "skills": [], "hours_per_week": 10, "weeks_available": 12, "team_size": 2, "compute": "laptop", "goal": "course_project", "interests": payload.get("interests", [])}
    run_id = f"run_{uuid.uuid4().hex[:8]}"
    trace(run_id, 1, "orchestrator", "decision", "start_discover", payload, {"status": "running"})
    ideas = []
    for index, card in enumerate(CARDS[:3]):
        idea = {"id": f"idea_{uuid.uuid4().hex[:6]}", "title": f"{card['name']} for {profile['goal']}", "description": card["quote"], "niche_tags": [card["niche"]], "estimated_hours": 180}
        scores, evidence = score_idea(idea, profile)
        result = engine.evaluate({"idea_id": idea["id"], "version": 1, "run_id": run_id, "profile_goal": profile["goal"], "scores": scores, "source_count": len(evidence), "platform_count": len({c["source"] for c in evidence}), "estimated_hours": idea["estimated_hours"], "available_hours": profile["hours_per_week"] * profile["weeks_available"], "evidence": evidence})
        result["evidence"] = evidence
        ideas.append({"idea": idea, "verdict": result})
    runs[run_id] = {"id": run_id, "kind": "discover", "status": "completed", "result": ideas}
    trace(run_id, 2, "result", "decision", "rank_ideas", {"count": len(ideas)}, {"status": "completed"})
    return {"run_id": run_id, "ideas": sorted(ideas, key=lambda item: item["verdict"]["score"], reverse=True)}


@app.post("/validate")
def validate(payload: dict, authorization: str | None = Header(default=None)):
    user_id = auth(authorization)
    profile = load_profile(user_id) or {"user_id": user_id, "skills": [], "hours_per_week": 10, "weeks_available": 12, "team_size": 2, "compute": "laptop", "goal": "course_project", "interests": []}
    run_id = f"run_{uuid.uuid4().hex[:8]}"
    idea = payload.get("idea", {})
    idea.setdefault("id", f"idea_{uuid.uuid4().hex[:6]}")
    trace(run_id, 1, "orchestrator", "tool_call", "retrieve_evidence", idea, {"status": "retrieved"})
    scores, evidence = score_idea(idea, profile)
    trace(run_id, 2, "competition_scorer", "llm_call", "score", {"dimension": "competition"}, scores[1])
    result = engine.evaluate({"idea_id": idea["id"], "version": payload.get("version", 1), "run_id": run_id, "profile_goal": payload.get("goal", profile["goal"]), "scores": scores, "source_count": payload.get("source_count", len(evidence)), "platform_count": payload.get("platform_count", len({c["source"] for c in evidence})), "estimated_hours": payload.get("estimated_hours", idea.get("estimated_hours", 180)), "available_hours": payload.get("available_hours", profile["hours_per_week"] * profile["weeks_available"]), "duplicate": payload.get("duplicate"), "risk_blocker": payload.get("risk_blocker")})
    result["evidence"] = evidence
    runs[run_id] = {"id": run_id, "kind": "validate", "status": "completed", "result": result}
    trace(run_id, 3, "verdict_engine", "decision", "/verdict", {"idea_id": idea["id"]}, result)
    return {"run_id": run_id, "result": result}


@app.get("/runs/{run_id}")
def run_status(run_id: str):
    if run_id not in runs:
        raise HTTPException(404, "Run not found")
    return runs[run_id]


@app.get("/runs/{run_id}/events")
def run_events(run_id: str):
    def stream():
        for item in traces.get(run_id, []):
            yield f"data: {json.dumps(item)}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/runs/{run_id}/answer")
def answer(run_id: str, payload: dict):
    return {"run_id": run_id, "answer": payload, "status": "accepted"}


@app.post("/runs/{run_id}/approve")
def approve(run_id: str, payload: dict):
    return {"run_id": run_id, "decision": payload.get("decision", "approve"), "status": "accepted"}


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str):
    return traces.get(run_id, [])


@app.get("/ideas")
def ideas():
    return {"ideas": list({item["id"]: item for run in runs.values() for item in ([run["result"]] if isinstance(run["result"], dict) else [x["idea"] for x in run["result"]])}.values())}


@app.post("/whatif")
def what_if(payload: dict):
    return engine.what_if(payload)


@app.post("/challenge")
def challenge(payload: dict):
    claim = payload.get("claim", "")
    evidence_ids = payload.get("evidence_ids", [])
    supported = bool(evidence_ids)
    return {"claim": claim, "status": "supported" if supported else "unsupported", "evidence_ids": evidence_ids, "defense": "The claim cites retrieved evidence." if supported else "No evidence id was provided."}


@app.get("/metrics")
def metrics():
    completed = len(runs)
    return {"runs_completed": completed, "trace_records": sum(len(items) for items in traces.values()), "cache_hit_rate": 0.0}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    return {"status": "ready", "database": "sqlite"}
