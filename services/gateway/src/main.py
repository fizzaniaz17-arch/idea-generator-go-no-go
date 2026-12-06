import asyncio
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, perf_counter

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse

from services.common.cache import (
    cache_configured,
    cache_ready,
    cache_verdict,
    get_cached_verdict,
    versioned_verdict_key,
)
from services.common.schemas import (
    AnswerRequest,
    ApprovalRequest,
    ChallengeRequest,
    DiscoverRequest,
    ValidateRequest,
)
from services.common.storage import (
    database_ready,
    init_db,
    list_idea_versions,
    list_ideas,
    list_runs,
    list_traces,
    load_idea,
    load_run,
    save_idea_version,
    save_run,
    store_trace,
)
from services.critic.src.guardrails import check_claim
from services.gateway.src.routes.ideas import IdeaRouteServices, create_idea_router
from services.gateway.src.routes.accounts import router as account_router
from services.gateway.src.services.accounts import authenticated_user_id, get_profile
from services.gateway.src.services.upstream import (
    generate_ideas,
    score_idea as score_idea_upstream,
    search_evidence,
    validate_ideation_configuration,
    validate_service_configuration,
)
from services.orchestrator.src.state_machine import WorkflowState, WorkflowStateMachine
from services.verdict.src.engine import DIMENSIONS, VerdictEngine

logger = logging.getLogger(__name__)
engine = VerdictEngine()
request_windows: dict[str, list[float]] = {}
rate_limit = int(os.getenv("RATE_LIMIT_REQUESTS", "120"))
rate_window = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
max_run_cost = float(os.getenv("MAX_RUN_COST_USD", "5"))
approval_cost_threshold = float(os.getenv("APPROVAL_COST_THRESHOLD_USD", "0.05"))
max_run_steps = int(os.getenv("MAX_RUN_STEPS", "20"))
max_payload_bytes = int(os.getenv("MAX_PAYLOAD_BYTES", "1048576"))
max_run_tokens = int(os.getenv("MAX_RUN_TOKENS", "20000"))
max_run_pages = int(os.getenv("MAX_RUN_PAGES", "50"))

# Synthetic cards are fixtures, not market evidence. They are never counted by the evidence gate.
CARDS = [
    {
        "card_id": "fixture_001",
        "name": "StudySync",
        "niche": "education",
        "source": "fixture",
        "url": "https://example.com/fixture/studysync",
        "quote": "Sample fixture: students coordinate study groups.",
        "verified": False,
    },
    {
        "card_id": "fixture_002",
        "name": "CampusOps",
        "niche": "education",
        "source": "fixture",
        "url": "https://example.com/fixture/campusops",
        "quote": "Sample fixture: course teams track project status.",
        "verified": False,
    },
    {
        "card_id": "fixture_003",
        "name": "DevExpense",
        "niche": "devtools",
        "source": "fixture",
        "url": "https://example.com/fixture/devexpense",
        "quote": "Sample fixture: small teams estimate cloud costs.",
        "verified": False,
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_startup_environment()
    init_db()
    yield


app = FastAPI(title="Idea Generator Gateway", lifespan=lifespan)
app.include_router(account_router)


def validate_startup_environment():
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    if app_env not in {"development", "compose", "production", "test"}:
        raise RuntimeError("APP_ENV must be development, compose, production, or test")
    database_url = os.getenv("DATABASE_URL")
    if app_env in {"compose", "production"}:
        if not database_url:
            raise RuntimeError("DATABASE_URL is required")
        if "replace-with" in database_url:
            raise RuntimeError("DATABASE_URL contains a placeholder password")
    if database_url and not database_url.startswith(("postgres://", "postgresql://", "sqlite:///")):
        raise RuntimeError("DATABASE_URL uses an unsupported database scheme")
    validate_service_configuration(required=app_env in {"compose", "production"})
    validate_ideation_configuration()


@app.middleware("http")
async def apply_rate_limit(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_payload_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Payload exceeds the configured size limit."},
                )
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
    limited_paths = {"/auth/register", "/auth/login", "/discover", "/validate"}
    if request.url.path in limited_paths:
        now = monotonic()
        client = request.client.host if request.client else "unknown"
        request_times = [
            stamp
            for stamp in request_windows.get(client, [])
            if now - stamp < rate_window
        ]
        if len(request_times) >= rate_limit:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded; retry shortly."},
                headers={"Retry-After": str(rate_window)},
            )
        request_times.append(now)
        request_windows[client] = request_times
    return await call_next(request)


def _trace(
    run_id,
    step_id,
    agent,
    kind,
    tool,
    input_value,
    output,
    cache_hit=False,
    latency_ms=0,
    retries=0,
    model=None,
):
    existing = list_traces(run_id)
    if len(existing) >= max_run_steps:
        raise HTTPException(status_code=429, detail="Run step budget reached")
    previous_step = max((record["step_id"] for record in existing), default=0)
    step_id = max(step_id, previous_step + 1)
    record = {
        "run_id": run_id,
        "step_id": step_id,
        "parent_step": previous_step,
        "agent": agent,
        "kind": kind,
        "tool": tool,
        "input": json.dumps(input_value, sort_keys=True),
        "output": json.dumps(output, sort_keys=True),
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "latency_ms": round(latency_ms, 2),
        "retries": retries,
        "model": model or output.get("model", "deterministic-rules@v1"),
        "cache_hit": cache_hit,
        "error": None,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    store_trace(run_id, record)
    return record


def _profile(user_id, interests=None):
    return get_profile(user_id, interests)


def _auth(authorization):
    return authenticated_user_id(authorization)


def _niche_list(niche):
    if isinstance(niche, str):
        return [item.strip() for item in niche.split(",") if item.strip()]
    return [str(item).strip() for item in (niche or []) if str(item).strip()]


def _evidence_for(profile, niche=None, query=None, limit=10, retry_callback=None):
    if validate_service_configuration():
        niches = _niche_list(niche)
        if not niches:
            niches = profile.get("interests", [])
        search_query = query or " ".join(niches or [profile.get("goal") or "student project"])
        return search_evidence(search_query, niches, limit, retry_callback)

    selected = {item.strip().casefold() for item in (niche or "").split(",") if item.strip()}
    interests = {item.casefold() for item in profile.get("interests", [])}
    return [
        {
            "evidence_id": f"{card['card_id']}#c0",
            "card_id": card["card_id"],
            "quote": card["quote"],
            "source": card["source"],
            "url": card["url"],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "verified": card["verified"],
        }
        for card in CARDS
        if (
            card["niche"].casefold() in selected
            if selected
            else (card["niche"].casefold() in interests if interests else True)
        )
    ]


def _score_idea(idea, profile, evidence, retry_callback=None):
    if validate_service_configuration():
        return score_idea_upstream(idea, profile, evidence, retry_callback)

    verified = [item for item in evidence if item.get("verified")]
    source_count = len({item["card_id"] for item in verified})
    platform_count = len({item["source"] for item in verified})
    hours_per_week = profile.get("hours_per_week")
    weeks_available = profile.get("weeks_available")
    team_size = profile.get("team_size")
    available_hours = (
        hours_per_week * weeks_available * team_size
        if hours_per_week is not None
        and weeks_available is not None
        and team_size is not None
        else None
    )
    estimate_value = idea.get("estimated_hours")
    estimated_hours = float(estimate_value) if estimate_value is not None else None
    feasibility_known = (
        available_hours is not None
        and estimated_hours is not None
    )
    feasibility_score = (
        round(min(5.0, 5 * available_hours / max(estimated_hours, 1)), 1)
        if feasibility_known
        else 2.5
    )
    learning_priorities = profile.get("learning_priorities") or []
    evidence_ids = [item["evidence_id"] for item in verified]
    demand_score = min(5.0, 1.0 + source_count * 0.6)
    confidence = 0.2 if not verified else min(0.9, 0.5 + source_count * 0.08)
    return [
        {
            "dimension": "demand_pain",
            "score": demand_score,
            "confidence": confidence,
            "evidence_ids": evidence_ids,
            "features": {"n_sources": source_count, "n_platforms": platform_count},
            "reason": "Synthetic fixtures are excluded from demand scoring.",
            "rubric_version": "demand_pain@v3",
            "model": "deterministic-fixture@v1",
        },
        {
            "dimension": "competition",
            "score": float(idea.get("competition", 2.5)),
            "confidence": confidence,
            "evidence_ids": evidence_ids,
            "features": {"n_sources": source_count},
            "reason": "Competition requires verified knowledge-base evidence.",
            "rubric_version": "competition@v3",
            "model": "deterministic-fixture@v1",
        },
        {
            "dimension": "differentiation",
            "score": float(idea.get("differentiation", 3.0)),
            "confidence": confidence,
            "evidence_ids": evidence_ids,
            "features": {"n_sources": source_count},
            "reason": "Differentiation requires verified competitor evidence.",
            "rubric_version": "differentiation@v3",
            "model": "deterministic-fixture@v1",
        },
        {
            "dimension": "feasibility",
            "score": feasibility_score,
            "confidence": 0.8 if feasibility_known else 0.15,
            "evidence_ids": evidence_ids,
            "features": {
                "available_hours": available_hours,
                "estimated_hours": estimated_hours,
                "team_size": team_size,
            },
            "reason": (
                "Compared estimated work with the saved student profile."
                if feasibility_known
                else "Feasibility is unknown until build estimate and student capacity are provided."
            ),
            "rubric_version": "feasibility@v3",
            "model": "deterministic-profile@v1",
        },
        {
            "dimension": "risk",
            "score": float(idea.get("risk", 3.5)),
            "confidence": confidence,
            "evidence_ids": evidence_ids,
            "features": {"blockers": 0},
            "reason": "No specific blocker was supplied; verified risk evidence is pending.",
            "rubric_version": "risk@v3",
            "model": "deterministic-fixture@v1",
        },
        {
            "dimension": "learning",
            "score": float(idea.get("learning", 2.5)) if learning_priorities else 2.5,
            "confidence": 0.7 if learning_priorities else 0.15,
            "evidence_ids": evidence_ids,
            "features": {"learning_priorities": learning_priorities},
            "reason": (
                "Learning fit uses the submitted learning priorities."
                if learning_priorities
                else "Learning fit is unknown until learning priorities are provided."
            ),
            "rubric_version": "learning@v3",
            "model": "deterministic-profile@v1",
        },
    ]


def _evaluation_input(idea, profile, evidence, scores, run_id, version=1, **overrides):
    verified = [item for item in evidence if item.get("verified")]
    hours_per_week = profile.get("hours_per_week")
    weeks_available = profile.get("weeks_available")
    team_size = profile.get("team_size")
    available_hours = (
        hours_per_week * weeks_available * team_size
        if hours_per_week is not None
        and weeks_available is not None
        and team_size is not None
        else None
    )
    evaluation = {
        "idea_id": idea["id"],
        "version": version,
        "run_id": run_id,
        "scores": scores,
        "source_count": len({item["card_id"] for item in verified}),
        "platform_count": len({item["source"] for item in verified}),
        "estimated_hours": (
            float(idea["estimated_hours"])
            if idea.get("estimated_hours") is not None
            else None
        ),
        "available_hours": available_hours,
        "evidence": evidence,
    }
    if profile.get("goal") is not None:
        evaluation["profile_goal"] = profile["goal"]
    evaluation.update(overrides)
    return evaluation


def _evaluate(idea, profile, evidence, evaluation, run_id, step_id):
    started = perf_counter()
    rubric_version = "r5"
    key = versioned_verdict_key(idea, profile, rubric_version, evidence)
    result = get_cached_verdict(key)
    cache_hit = result is not None
    if cache_hit:
        result["run_id"] = run_id
        result["version"] = evaluation["version"]
        result["cache_hit"] = True
    else:
        result = engine.evaluate(evaluation)
        result["cache_hit"] = False
        result["evidence"] = evidence
        cache_verdict(key, result)
    _trace(
        run_id,
        step_id,
        "verdict_engine",
        "decision",
        "cache_hit" if cache_hit else "evaluate",
        {"idea_id": idea["id"], "rubric_version": rubric_version},
        {"verdict": result["verdict"], "cache_hit": cache_hit},
        cache_hit=cache_hit,
        latency_ms=(perf_counter() - started) * 1000,
    )
    return result


def _run_response(run_id, status, **values):
    return {"run_id": run_id, "status": status, **values}


def _apply_run_ceilings(payload):
    token_ceiling = payload.get("token_ceiling") or max_run_tokens
    page_ceiling = payload.get("page_ceiling") or max_run_pages
    if token_ceiling > max_run_tokens:
        raise HTTPException(status_code=422, detail="Token ceiling exceeds the configured per-run maximum")
    if page_ceiling > max_run_pages:
        raise HTTPException(status_code=422, detail="Page ceiling exceeds the configured per-run maximum")
    payload["token_ceiling"] = token_ceiling
    payload["page_ceiling"] = page_ceiling
    return payload


def _new_run(user_id, kind, payload, status, **data):
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    save_run(run_id, user_id, kind, status, {"request": payload, **data})
    _trace(run_id, 1, "orchestrator", "decision", "start_run", {"kind": kind}, {"status": status})
    return run_id


def _maybe_approval(user_id, run_id, kind, payload):
    _apply_run_ceilings(payload)
    expected_cost = 0.35 if payload.get("deep_search") else 0.01
    budget = float(payload.get("budget_usd", 1.0))
    approval_required = payload.get("deep_search", False) or expected_cost > min(budget, approval_cost_threshold)
    if expected_cost > max_run_cost:
        raise HTTPException(status_code=422, detail="Estimated cost exceeds the configured per-run maximum")
    if approval_required:
        data = {
            "request": payload,
            "estimated_cost_usd": expected_cost,
            "requested_budget_usd": budget,
            "token_ceiling": payload["token_ceiling"],
            "page_ceiling": payload["page_ceiling"],
            "approval": "pending",
        }
        save_run(run_id, user_id, kind, "awaiting_approval", data)
        _trace(
            run_id,
            2,
            "orchestrator",
            "decision",
            "request_approval",
            {
                "expected_cost_usd": expected_cost,
                "budget_usd": budget,
                "token_ceiling": payload["token_ceiling"],
                "page_ceiling": payload["page_ceiling"],
            },
            {"status": "awaiting_approval"},
        )
        return _run_response(
            run_id,
            "awaiting_approval",
            approval={
                "expected_cost_usd": expected_cost,
                "requested_budget_usd": budget,
                "token_ceiling": payload["token_ceiling"],
                "page_ceiling": payload["page_ceiling"],
            },
        )
    return None


def _execute_discover(user_id, run_id, payload, transition):
    started = perf_counter()
    transition(WorkflowState.PROFILE_LOOKUP)
    profile = _profile(user_id, payload.get("interests"))
    transition(WorkflowState.EVIDENCE_RETRIEVAL)
    integrated = validate_service_configuration()
    if integrated:
        ideation_retries = 0

        def note_ideation_retry():
            nonlocal ideation_retries
            ideation_retries += 1

        ideation_started = perf_counter()
        niches = (
            _niche_list(payload.get("niche"))
            or payload.get("interests")
            or profile.get("interests")
            or []
        )
        discovery = generate_ideas(
            niches,
            max_ideas=5,
            max_rounds=3,
            retry_callback=note_ideation_retry,
        )
        _trace(
            run_id,
            3,
            "ideation_agents",
            "agent",
            "generate_ideas",
            {"niches": niches},
            {
                "ideas": discovery["ideas"],
                "reason": discovery["reason"],
                "cards_analyzed": discovery["cards_analyzed"],
                "model": discovery["agent_implementation"],
            },
            latency_ms=(perf_counter() - ideation_started) * 1000,
            retries=ideation_retries,
            model=discovery["agent_implementation"],
        )
        candidates = discovery["ideas"]
        evidence_retries = 0

        def note_evidence_retry():
            nonlocal evidence_retries
            evidence_retries += 1

        evidence_query = " ".join(
            candidate["problem_signal"] for candidate in candidates
        ) or " ".join(niches or [profile.get("goal", "student project")])
        evidence_query = evidence_query[:500]
        evidence_started = perf_counter()
        evidence = _evidence_for(
            profile,
            niches,
            query=evidence_query,
            limit=100,
            retry_callback=note_evidence_retry,
        )
        _trace(
            run_id,
            4,
            "knowledge_retriever",
            "tool_call",
            "search_kb",
            {"niches": niches, "query": evidence_query},
            {"items": len(evidence), "evidence": evidence},
            latency_ms=(perf_counter() - evidence_started) * 1000,
            retries=evidence_retries,
            model="knowledge-base",
        )
        evidence_by_id = {item["evidence_id"]: item for item in evidence}
        transition(WorkflowState.IDEA_DRAFTING)
    else:
        evidence = _evidence_for(profile, payload.get("niche"))
        _trace(
            run_id,
            3,
            "knowledge_retriever",
            "tool_call",
            "search_kb",
            payload,
            {"items": len(evidence), "evidence": evidence},
        )
        transition(WorkflowState.IDEA_DRAFTING)
        candidates = CARDS
        evidence_by_id = {}

    transition(WorkflowState.SCORING)
    ideas = []
    recorded_evaluations = []
    for candidate in candidates:
        if integrated:
            idea = {
                "id": f"idea_{uuid.uuid4().hex[:10]}",
                "title": candidate["title"],
                "description": (
                    f"{candidate['hypothesis']} {candidate['validation_step']}"
                ),
                "niche_tags": [candidate["niche"]],
            }
            idea_evidence = []
            for item in candidate["evidence"]:
                kb_item = evidence_by_id.get(item["evidence_id"])
                if kb_item and kb_item["card_id"] == item["card_id"]:
                    idea_evidence.append(kb_item)
                else:
                    idea_evidence.append(
                        {
                            **item,
                            "verified": False,
                        }
                    )
        else:
            card = candidate
            if evidence and card["card_id"] not in {item["card_id"] for item in evidence}:
                continue
            idea = {
                "id": f"idea_{uuid.uuid4().hex[:10]}",
                "title": f"{card['name']} for {profile.get('goal') or 'student project'}",
                "description": card["quote"],
                "niche_tags": [card["niche"]],
            }
            idea_evidence = [item for item in evidence if item["card_id"] == card["card_id"]]

        scoring_retries = 0

        def note_scoring_retry():
            nonlocal scoring_retries
            scoring_retries += 1

        scoring_started = perf_counter()
        scores = _score_idea(
            idea,
            profile,
            idea_evidence,
            note_scoring_retry if integrated else None,
        )
        evaluation = _evaluation_input(idea, profile, idea_evidence, scores, run_id)
        _trace(
            run_id,
            4 + len(ideas),
            "scorer",
            "agent",
            "score_idea",
            {"idea_id": idea["id"]},
            {"scores": scores, "model": scores[0]["model"] if scores else None},
            latency_ms=(perf_counter() - scoring_started) * 1000,
            retries=scoring_retries,
        )
        result = _evaluate(idea, profile, idea_evidence, evaluation, run_id, 4 + len(ideas))
        save_idea_version(user_id, idea, result, evaluation)
        ideas.append({"idea": idea, "verdict": result})
        recorded_evaluations.append({"idea": idea, "input": evaluation})
    ideas.sort(key=lambda item: item["verdict"]["score"], reverse=True)
    response = {"ideas": ideas}
    if integrated:
        response.update(
            {
                "reason": discovery["reason"],
                "limitations": discovery["limitations"],
            }
        )
    save_run(
        run_id,
        user_id,
        "discover",
        "completed",
        {
            "result": response,
            "request": payload,
            "recorded_evaluations": recorded_evaluations,
            "budget": {
                "cost_limit_usd": payload["budget_usd"],
                "estimated_cost_usd": 0.35 if payload["deep_search"] else 0.01,
                "actual_cost_usd": 0.0,
                "tokens_used": 0,
                "token_ceiling": payload["token_ceiling"],
                "pages_used": 0,
                "page_ceiling": payload["page_ceiling"],
                "steps_used": len(list_traces(run_id)) + 1,
            },
        },
    )
    transition(WorkflowState.RESULT)
    _trace(
        run_id,
        4 + len(ideas),
        "orchestrator",
        "decision",
        "complete_discover",
        {"ideas": len(ideas)},
        {"status": "completed"},
        latency_ms=(perf_counter() - started) * 1000,
    )
    return _run_response(run_id, "completed", **response)


def _execute_validate(user_id, run_id, payload, transition):
    started = perf_counter()
    transition(WorkflowState.CLARIFY)
    profile = _profile(user_id)
    idea = dict(payload["idea"])
    idea["id"] = idea.get("id") or f"idea_{uuid.uuid4().hex[:10]}"
    transition(WorkflowState.EVIDENCE_RETRIEVAL)
    retrieval_retries = 0

    def note_retrieval_retry():
        nonlocal retrieval_retries
        retrieval_retries += 1

    retrieval_started = perf_counter()
    retrieval_query = " ".join(
        [idea["title"], idea["description"], *idea.get("niche_tags", [])]
    )
    evidence = _evidence_for(
        profile,
        ", ".join(idea.get("niche_tags", [])),
        query=retrieval_query,
        retry_callback=note_retrieval_retry,
    )
    _trace(
        run_id,
        3,
        "knowledge_retriever",
        "tool_call",
        "search_kb",
        {"niche_tags": idea.get("niche_tags", [])},
        {"items": len(evidence), "evidence": evidence},
        latency_ms=(perf_counter() - retrieval_started) * 1000,
        retries=retrieval_retries,
        model="knowledge-base",
    )
    transition(WorkflowState.SCORING)
    scoring_retries = 0

    def note_scoring_retry():
        nonlocal scoring_retries
        scoring_retries += 1

    scoring_started = perf_counter()
    scores = _score_idea(idea, profile, evidence, note_scoring_retry)
    evaluation = _evaluation_input(idea, profile, evidence, scores, run_id)
    _trace(
        run_id,
        4,
        "scorer",
        "agent",
        "score_idea",
        {"idea_id": idea["id"]},
        {"scores": scores, "model": scores[0]["model"] if scores else None},
        latency_ms=(perf_counter() - scoring_started) * 1000,
        retries=scoring_retries,
    )
    result = _evaluate(idea, profile, evidence, evaluation, run_id, 4)
    transition(WorkflowState.VERDICT)
    save_idea_version(user_id, idea, result, evaluation)
    save_run(
        run_id,
        user_id,
        "validate",
        "completed",
        {
            "result": result,
            "request": payload,
            "recorded_evaluations": [{"idea": idea, "input": evaluation}],
            "budget": {
                "cost_limit_usd": payload["budget_usd"],
                "estimated_cost_usd": 0.35 if payload["deep_search"] else 0.01,
                "actual_cost_usd": 0.0,
                "tokens_used": 0,
                "token_ceiling": payload["token_ceiling"],
                "pages_used": 0,
                "page_ceiling": payload["page_ceiling"],
                "steps_used": len(list_traces(run_id)) + 1,
            },
        },
    )
    transition(WorkflowState.RESULT)
    _trace(
        run_id,
        5,
        "verdict_engine",
        "decision",
        "complete_validate",
        {"idea_id": idea["id"]},
        {"status": "completed"},
        latency_ms=(perf_counter() - started) * 1000,
    )
    return _run_response(run_id, "completed", result=result)


def _run_workflow(user_id, run_id, kind, payload):
    save_run(run_id, user_id, kind, "running", {"request": payload})
    _trace(
        run_id,
        2,
        "orchestrator",
        "decision",
        "workflow_started",
        {"kind": kind},
        {"status": "running", "state": WorkflowState.INTAKE.value},
    )
    machine = WorkflowStateMachine(kind)

    def transition(next_state):
        previous = machine.state
        state = machine.transition(next_state)
        _trace(
            run_id,
            len(list_traces(run_id)) + 1,
            "orchestrator",
            "decision",
            "state_transition",
            {"from": previous.value},
            {"to": state.value},
        )

    try:
        if kind == "discover":
            return _execute_discover(user_id, run_id, payload, transition)
        return _execute_validate(user_id, run_id, payload, transition)
    except Exception as exc:
        if machine.state not in {WorkflowState.RESULT, WorkflowState.FAILED}:
            try:
                transition(WorkflowState.FAILED)
            except HTTPException:
                logger.exception("Could not record failure transition for run %s", run_id)
        save_run(run_id, user_id, kind, "failed", {"error": str(exc)})
        logger.exception("Workflow failed for run %s", run_id)
        raise


@app.get("/", response_class=HTMLResponse)
def index():
    return FileResponse(Path(__file__).with_name("index.html"), media_type="text/html")


@app.get("/run-stream.mjs")
def run_stream_script():
    return FileResponse(
        Path(__file__).with_name("run_stream.mjs"),
        media_type="text/javascript",
    )


@app.post("/discover", status_code=202)
def discover(
    payload: DiscoverRequest,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
):
    user_id = _auth(authorization)
    if validate_service_configuration() and not validate_ideation_configuration():
        raise HTTPException(
            status_code=503,
            detail="Discover requires IDEATION_URL while integrated services are enabled.",
        )
    request_data = _apply_run_ceilings(payload.model_dump())
    run_id = _new_run(user_id, "discover", request_data, "running")
    pending = _maybe_approval(user_id, run_id, "discover", request_data)
    if pending:
        return pending
    background_tasks.add_task(_run_workflow, user_id, run_id, "discover", request_data)
    return _run_response(run_id, "running")


@app.post("/validate", status_code=202)
def validate(
    payload: ValidateRequest,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
):
    user_id = _auth(authorization)
    request_data = _apply_run_ceilings(payload.model_dump(exclude_none=True))
    run_id = _new_run(user_id, "validate", request_data, "running")
    if not request_data["idea"].get("estimated_hours"):
        save_run(
            run_id,
            user_id,
            "validate",
            "awaiting_answer",
            {
                "request": request_data,
                "question": "How many total build hours do you estimate for this idea?",
            },
        )
        _trace(
            run_id,
            2,
            "intake",
            "decision",
            "clarify_hours",
            {"field": "estimated_hours"},
            {"status": "awaiting_answer"},
        )
        return _run_response(
            run_id,
            "awaiting_answer",
            question="How many total build hours do you estimate for this idea?",
        )
    pending = _maybe_approval(user_id, run_id, "validate", request_data)
    if pending:
        return pending
    background_tasks.add_task(_run_workflow, user_id, run_id, "validate", request_data)
    return _run_response(run_id, "running")


@app.get("/runs/{run_id}")
def run_status(run_id: str, authorization: str | None = Header(default=None)):
    user_id = _auth(authorization)
    run = load_run(run_id, user_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def _run_replay(user_id, replay_run_id, source_run):
    save_run(
        replay_run_id,
        user_id,
        "replay",
        "running",
        {"request": {"source_run_id": source_run["id"]}},
    )
    _trace(
        replay_run_id,
        2,
        "orchestrator",
        "decision",
        "replay_started",
        {"source_run_id": source_run["id"]},
        {"status": "running"},
    )
    try:
        traces = list_traces(source_run["id"])
        retrieval = next((record for record in traces if record["tool"] == "search_kb"), None)
        if retrieval is None:
            raise ValueError("Source run has no recorded evidence retrieval result")
        retrieved_evidence = json.loads(retrieval["output"]).get("evidence")
        if not isinstance(retrieved_evidence, list):
            raise ValueError("Source run has invalid recorded evidence")
        evidence_by_id = {item["evidence_id"]: item for item in retrieved_evidence}
        scores_by_idea = {
            json.loads(record["input"])["idea_id"]: json.loads(record["output"])["scores"]
            for record in traces
            if record["tool"] == "score_idea"
        }
        replayed = []
        for recorded in source_run["recorded_evaluations"]:
            idea = recorded["idea"]
            evaluation = dict(recorded["input"])
            evidence_ids = [item["evidence_id"] for item in evaluation.get("evidence", [])]
            if not set(evidence_ids).issubset(evidence_by_id):
                raise ValueError("Source run is missing evidence needed for replay")
            evaluation["evidence"] = [evidence_by_id[eid] for eid in evidence_ids]
            evaluation["scores"] = scores_by_idea[idea["id"]]
            evaluation["run_id"] = replay_run_id
            result = engine.evaluate(evaluation)
            result["evidence"] = evaluation["evidence"]
            result["cache_hit"] = False
            _trace(
                replay_run_id,
                len(list_traces(replay_run_id)) + 1,
                "orchestrator",
                "decision",
                "replay_recorded_evaluation",
                {"source_run_id": source_run["id"], "idea_id": idea["id"]},
                {"verdict": result["verdict"], "score": result["score"]},
            )
            replayed.append({"idea": idea, "verdict": result})
        response = {
            "source_run_id": source_run["id"],
            "results": replayed,
        }
        save_run(
            replay_run_id,
            user_id,
            "replay",
            "completed",
            {"request": {"source_run_id": source_run["id"]}, "result": response},
        )
        _trace(
            replay_run_id,
            len(list_traces(replay_run_id)) + 1,
            "orchestrator",
            "decision",
            "replay_completed",
            {"source_run_id": source_run["id"]},
            {"status": "completed"},
        )
    except Exception as exc:
        save_run(replay_run_id, user_id, "replay", "failed", {"error": str(exc)})
        logger.exception("Replay failed for run %s", replay_run_id)


@app.post("/runs/{run_id}/replay", status_code=202)
def replay_run(
    run_id: str,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
):
    user_id = _auth(authorization)
    source = load_run(run_id, user_id)
    if not source:
        raise HTTPException(status_code=404, detail="Run not found")
    if source["kind"] not in {"discover", "validate"} or source["status"] != "completed":
        raise HTTPException(status_code=409, detail="Only completed Discover or Validate runs can be replayed")
    if "recorded_evaluations" not in source:
        raise HTTPException(status_code=409, detail="This run does not contain replayable results")
    replay_id = _new_run(user_id, "replay", {"source_run_id": run_id}, "running")
    background_tasks.add_task(_run_replay, user_id, replay_id, source)
    return _run_response(replay_id, "running", source_run_id=run_id)


@app.get("/runs/{run_id}/events")
async def run_events(run_id: str, authorization: str | None = Header(default=None)):
    user_id = _auth(authorization)
    if not load_run(run_id, user_id):
        raise HTTPException(status_code=404, detail="Run not found")

    async def stream():
        emitted = 0
        while True:
            records = list_traces(run_id)
            for record in records[emitted:]:
                yield f"data: {json.dumps(record)}\n\n"
            emitted = len(records)
            run = load_run(run_id, user_id)
            if not run or run["status"] not in {"running"}:
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/runs/{run_id}/answer")
def answer(
    run_id: str,
    payload: AnswerRequest,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
):
    user_id = _auth(authorization)
    run = load_run(run_id, user_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    if run["status"] != "awaiting_answer":
        raise HTTPException(status_code=409, detail="Run is not waiting for an answer")
    try:
        hours = float(payload.answer.strip().lower().removesuffix("hours").strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Answer must include an estimated number of hours") from exc
    if not 1 <= hours <= 100_000:
        raise HTTPException(status_code=422, detail="Estimated hours must be between 1 and 100000")
    request_data = run["request"]
    request_data["idea"]["estimated_hours"] = hours
    pending = _maybe_approval(user_id, run_id, "validate", request_data)
    if pending:
        return pending
    background_tasks.add_task(_run_workflow, user_id, run_id, "validate", request_data)
    return _run_response(run_id, "running")


@app.post("/runs/{run_id}/approve")
def approve(
    run_id: str,
    payload: ApprovalRequest,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
):
    user_id = _auth(authorization)
    run = load_run(run_id, user_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    if run["status"] != "awaiting_approval":
        raise HTTPException(status_code=409, detail="Run is not waiting for approval")
    if payload.decision == "decline":
        save_run(run_id, user_id, run["kind"], "declined", {"request": run["request"]})
        _trace(run_id, 3, "orchestrator", "decision", "approval_declined", {}, {"status": "declined"})
        return _run_response(run_id, "declined")
    estimated = float(run["estimated_cost_usd"])
    approved_budget = (
        payload.approved_budget_usd
        if payload.approved_budget_usd is not None
        else float(run["requested_budget_usd"])
    )
    if approved_budget < estimated:
        raise HTTPException(status_code=422, detail="Approved budget is below the estimated cost")
    if approved_budget > max_run_cost:
        raise HTTPException(status_code=422, detail="Approved budget exceeds the configured per-run maximum")
    approved_tokens = payload.approved_token_ceiling or int(run["token_ceiling"])
    approved_pages = payload.approved_page_ceiling or int(run["page_ceiling"])
    if approved_tokens > int(run["token_ceiling"]):
        raise HTTPException(status_code=422, detail="Approved token ceiling exceeds the requested ceiling")
    if approved_pages > int(run["page_ceiling"]):
        raise HTTPException(status_code=422, detail="Approved page ceiling exceeds the requested ceiling")
    request_data = run["request"]
    request_data["budget_usd"] = approved_budget
    request_data["token_ceiling"] = approved_tokens
    request_data["page_ceiling"] = approved_pages
    _trace(
        run_id,
        3,
        "orchestrator",
        "decision",
        "approval_granted",
        {
            "budget_usd": approved_budget,
            "token_ceiling": approved_tokens,
            "page_ceiling": approved_pages,
        },
        {"status": "approved"},
    )
    background_tasks.add_task(_run_workflow, user_id, run_id, run["kind"], request_data)
    return _run_response(run_id, "running")


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str, authorization: str | None = Header(default=None)):
    user_id = _auth(authorization)
    if not load_run(run_id, user_id):
        raise HTTPException(status_code=404, detail="Run not found")
    return list_traces(run_id)


@app.get("/runs")
def runs(authorization: str | None = Header(default=None)):
    return {"runs": list_runs(_auth(authorization))}


def _latest_idea_version(user_id, idea_id):
    versions = list_idea_versions(user_id, idea_id)
    if not versions:
        raise HTTPException(status_code=404, detail="Idea not found")
    return versions[-1]


def _apply_whatif(user_id, idea_id, dimension, score):
    latest = _latest_idea_version(user_id, idea_id)
    evaluation = latest["input"]
    if not evaluation:
        raise HTTPException(status_code=409, detail="This idea version cannot be recalculated")
    evaluation = dict(evaluation)
    evaluation["version"] = latest["version"]
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    save_run(run_id, user_id, "whatif", "running", {"source_idea_id": idea_id})
    _trace(run_id, 1, "orchestrator", "decision", "start_whatif", {"idea_id": idea_id}, {"status": "running"})
    evaluation["run_id"] = run_id
    try:
        result = engine.what_if({**evaluation, "dimension": dimension, "score": score})
    except ValueError as exc:
        save_run(run_id, user_id, "whatif", "failed", {"error": str(exc)})
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["evidence"] = evaluation.get("evidence", [])
    updated_idea = dict(latest["idea"])
    updated_evaluation = dict(evaluation)
    updated_evaluation["version"] = result["version"]
    updated_evaluation["scores"] = result["scores"]
    save_idea_version(user_id, updated_idea, result, updated_evaluation)
    save_run(run_id, user_id, "whatif", "completed", {"result": result})
    _trace(
        run_id,
        2,
        "verdict_engine",
        "decision",
        "complete_whatif",
        {"idea_id": idea_id, "dimension": dimension, "score": score},
        {"version": result["version"], "verdict": result["verdict"]},
    )
    return result


def _apply_challenge(user_id, idea_id, payload: ChallengeRequest):
    latest = _latest_idea_version(user_id, idea_id)
    evaluation = latest["input"]
    result = check_claim(payload.claim, payload.evidence_ids, evaluation.get("evidence", []))
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    save_run(run_id, user_id, "challenge", "running", {"source_idea_id": idea_id})
    _trace(
        run_id,
        1,
        "critic",
        "decision",
        "check_claim",
        {"idea_id": idea_id, "dimension": payload.dimension, "claim": payload.claim},
        {"supported": result["supported"]},
    )
    if not result["supported"]:
        save_run(run_id, user_id, "challenge", "completed", {"result": result})
        return {"idea_id": idea_id, "run_id": run_id, "status": "unsupported", **result}

    updated_evaluation = dict(evaluation)
    updated_evaluation["run_id"] = run_id
    scores = [dict(item) for item in evaluation["scores"]]
    target = next(item for item in scores if item["dimension"] == payload.dimension)
    target["score"] = max(0.0, float(target["score"]) - 0.5)
    target["confidence"] = max(0.0, float(target["confidence"]) - 0.1)
    updated_evaluation["scores"] = scores
    updated_evaluation["version"] = latest["version"] + 1
    updated = engine.evaluate(updated_evaluation)
    updated["evidence"] = evaluation.get("evidence", [])
    updated_idea = dict(latest["idea"])
    updated_evaluation["version"] = updated["version"]
    save_idea_version(user_id, updated_idea, updated, updated_evaluation)
    save_run(run_id, user_id, "challenge", "completed", {"result": updated})
    _trace(
        run_id,
        2,
        "verdict_engine",
        "decision",
        "apply_challenge",
        {"idea_id": idea_id, "dimension": payload.dimension},
        {"version": updated["version"], "verdict": updated["verdict"]},
    )
    return {
        "idea_id": idea_id,
        "run_id": run_id,
        "status": "accepted",
        "result": result,
        "verdict": updated,
    }


@app.get("/metrics")
def metrics(authorization: str | None = Header(default=None)):
    user_id = _auth(authorization)
    return _metrics_for_user(user_id)


def _metrics_for_user(user_id):
    user_runs = list_runs(user_id)
    records = [
        record
        for run in user_runs
        for record in list_traces(run["id"])
    ]
    cache_hits = sum(bool(record.get("cache_hit")) for record in records)
    return {
        "runs_completed": sum(run["status"] == "completed" for run in user_runs),
        "trace_records": len(records),
        "cache_hit_rate": cache_hits / len(records) if records else 0.0,
        "cost_usd_total": sum(float(record.get("cost_usd", 0)) for record in records),
        "average_latency_ms": (
            sum(float(record.get("latency_ms", 0)) for record in records) / len(records)
            if records else 0.0
        ),
        "approvals_pending": sum(run["status"] == "awaiting_approval" for run in user_runs),
    }


@app.get("/metrics/prometheus", response_class=PlainTextResponse)
def prometheus_metrics(authorization: str | None = Header(default=None)):
    values = _metrics_for_user(_auth(authorization))
    metric_definitions = (
        ("runs_completed", "gauge", "Completed runs owned by the authenticated user."),
        ("trace_records", "gauge", "Trace records owned by the authenticated user."),
        ("cache_hit_rate", "gauge", "Fraction of trace records served from cache."),
        ("cost_usd_total", "gauge", "Total recorded run cost in US dollars."),
        ("average_latency_ms", "gauge", "Average recorded trace latency in milliseconds."),
        ("approvals_pending", "gauge", "Runs currently awaiting user approval."),
    )
    lines = []
    for metric, metric_type, help_text in metric_definitions:
        name = f"idea_generator_{metric}"
        lines.extend(
            (
                f"# HELP {name} {help_text}",
                f"# TYPE {name} {metric_type}",
                f"{name} {values[metric]}",
            )
        )
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        database_ready()
        if cache_configured():
            cache_ready()
    except Exception as exc:
        logger.exception("Gateway dependency readiness check failed")
        raise HTTPException(status_code=503, detail="Gateway dependency is not ready") from exc
    return {
        "status": "ready",
        "database": "reachable",
        "cache": "reachable" if cache_configured() else "disabled",
    }


app.include_router(
    create_idea_router(
        IdeaRouteServices(
            authenticate=_auth,
            list_ideas=list_ideas,
            list_idea_versions=list_idea_versions,
            load_idea=load_idea,
            latest_idea_version=_latest_idea_version,
            apply_whatif=_apply_whatif,
            apply_challenge=_apply_challenge,
            check_claim=check_claim,
            dimensions=DIMENSIONS,
        )
    )
)
