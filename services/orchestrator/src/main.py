from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from services.orchestrator.src.state_machine import WorkflowState, WorkflowStateMachine

DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
SCORER_GROUPS: tuple[tuple[str, ...], ...] = (
    ("demand_pain",),
    ("competition", "differentiation"),
    ("feasibility",),
    ("risk", "learning"),
)
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BACKOFF_SECONDS = 0.05

_STORE_LOCK = threading.Lock()
_IN_MEMORY_RUNS: dict[str, dict[str, Any]] = {}
_IN_MEMORY_TRACES: dict[str, list[dict[str, Any]]] = {}


class OrchestratorError(RuntimeError):
    """Base error for orchestrator upstream and workflow failures."""


class UpstreamTimeoutError(OrchestratorError):
    """Raised when an upstream call exhausts retries due to timeout."""


class UpstreamRequestError(OrchestratorError):
    """Raised when an upstream HTTP call fails."""


class UpstreamContractError(OrchestratorError):
    """Raised when an upstream service returns malformed JSON or invalid schema."""


class BudgetExceededError(OrchestratorError):
    """Raised when a workflow step would exceed the configured run budget."""

    def __init__(self, reason: str, detail: dict[str, Any]) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class BudgetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_steps: int | None = Field(default=None, ge=0, le=1000)
    max_tokens: int | None = Field(default=None, ge=0, le=10_000_000)
    max_pages: int | None = Field(default=None, ge=0, le=100_000)
    max_cost_usd: float | None = Field(default=None, ge=0.0, le=100_000.0)


class DiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    niche: str | None = Field(default=None, max_length=120)
    niches: list[str] = Field(default_factory=list, max_length=20)
    interests: list[str] = Field(default_factory=list, max_length=30)
    query: str | None = Field(default=None, max_length=500)
    profile: dict[str, Any] = Field(default_factory=dict)
    user_id: str | None = Field(default=None, max_length=128)
    deep_search: bool = False
    max_ideas: int = Field(default=5, ge=1, le=10)
    max_rounds: int = Field(default=3, ge=1, le=3)
    budget: BudgetSpec | None = None


class ValidateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    idea: dict[str, Any] | str | None = None
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    niche_tags: list[str] = Field(default_factory=list, max_length=20)
    estimated_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    profile: dict[str, Any] = Field(default_factory=dict)
    clarifications: dict[str, Any] = Field(default_factory=dict)
    user_id: str | None = Field(default=None, max_length=128)
    deep_search: bool = False
    budget: BudgetSpec | None = None


class SearchItemModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    evidence_id: str = Field(min_length=1, max_length=300)
    card_id: str = Field(min_length=1, max_length=200)
    quote: str | None = None
    text: str | None = None
    source: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1)
    verified: bool = True


class SearchResponseModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    items: list[SearchItemModel]
    total: int | None = Field(default=None, ge=0)


class IdeationResponseModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    ideas: list[dict[str, Any]]
    cards_analyzed: int = Field(default=0, ge=0)


class ScoreItemModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    dimension: Literal[
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    score: float = Field(ge=0.0, le=5.0, allow_inf_nan=False)
    confidence: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    evidence_ids: list[str] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    rubric_version: str = "v3"
    model: str = "heuristic-scorer@v1"


class VerdictResponseModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    verdict: str = Field(min_length=1)
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


@dataclass(frozen=True)
class OrchestratorSettings:
    kb_url: str | None
    ideation_url: str | None
    scorer_url: str | None
    verdict_url: str | None
    agentops_url: str | None
    timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float
    db_path: str | None


@dataclass(frozen=True)
class UpstreamCallResult:
    data: dict[str, Any]
    retry_count: int
    latency_ms: float
    attempts: int
    url: str


def _validate_base_url(name: str, raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    value = raw.strip().rstrip("/")
    parsed = urlsplit(value)
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(f"{name} must be a valid HTTP(S) base URL")
    return value


def _load_settings() -> OrchestratorSettings:
    try:
        timeout = float(os.getenv("ORCHESTRATOR_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS)))
        max_retries = int(os.getenv("ORCHESTRATOR_MAX_RETRIES", str(DEFAULT_MAX_RETRIES)))
        backoff = float(
            os.getenv("ORCHESTRATOR_RETRY_BACKOFF_SECONDS", str(DEFAULT_RETRY_BACKOFF_SECONDS))
        )
    except ValueError as exc:
        raise ValueError("Orchestrator timeout and retry settings must be numeric") from exc

    if timeout <= 0:
        raise ValueError("ORCHESTRATOR_TIMEOUT_SECONDS must be positive")
    if max_retries < 0:
        raise ValueError("ORCHESTRATOR_MAX_RETRIES must be non-negative")
    if backoff < 0:
        raise ValueError("ORCHESTRATOR_RETRY_BACKOFF_SECONDS must be non-negative")

    db_path_raw = os.getenv("ORCHESTRATOR_DB_PATH")
    db_path = db_path_raw.strip() if db_path_raw and db_path_raw.strip() else None

    return OrchestratorSettings(
        kb_url=_validate_base_url("KB_URL", os.getenv("KB_URL")),
        ideation_url=_validate_base_url("IDEATION_URL", os.getenv("IDEATION_URL")),
        scorer_url=_validate_base_url("SCORER_URL", os.getenv("SCORER_URL")),
        verdict_url=_validate_base_url("VERDICT_URL", os.getenv("VERDICT_URL")),
        agentops_url=_validate_base_url("AGENTOPS_URL", os.getenv("AGENTOPS_URL")),
        timeout_seconds=timeout,
        max_retries=max_retries,
        retry_backoff_seconds=backoff,
        db_path=db_path,
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _sqlite_connection(db_path: str):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10.0)
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS orchestrator_runs (
                run_id TEXT PRIMARY KEY,
                workflow TEXT NOT NULL,
                status TEXT NOT NULL,
                state TEXT NOT NULL,
                mode TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                step_outputs_json TEXT NOT NULL,
                budget_json TEXT NOT NULL,
                trace_summary_json TEXT NOT NULL,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orchestrator_traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step_id INTEGER NOT NULL,
                data_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_orchestrator_traces_run_id
                ON orchestrator_traces(run_id, id);
            """
        )
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _save_run(
    run_record: dict[str, Any],
    traces: list[dict[str, Any]],
    db_path: str | None,
) -> None:
    if not db_path:
        with _STORE_LOCK:
            _IN_MEMORY_RUNS[run_record["run_id"]] = json.loads(json.dumps(run_record))
            _IN_MEMORY_TRACES[run_record["run_id"]] = json.loads(json.dumps(traces))
        return

    with _STORE_LOCK, _sqlite_connection(db_path) as db:
        db.execute(
            """
            INSERT INTO orchestrator_runs (
                run_id, workflow, status, state, mode, payload_json, result_json,
                step_outputs_json, budget_json, trace_summary_json, error,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                workflow=excluded.workflow,
                status=excluded.status,
                state=excluded.state,
                mode=excluded.mode,
                payload_json=excluded.payload_json,
                result_json=excluded.result_json,
                step_outputs_json=excluded.step_outputs_json,
                budget_json=excluded.budget_json,
                trace_summary_json=excluded.trace_summary_json,
                error=excluded.error,
                updated_at=excluded.updated_at
            """,
            (
                run_record["run_id"],
                run_record["workflow"],
                run_record["status"],
                run_record["state"],
                run_record["mode"],
                json.dumps(run_record["payload"]),
                json.dumps(run_record["result"]),
                json.dumps(run_record["step_outputs"]),
                json.dumps(run_record["budget"]),
                json.dumps(run_record["trace_summary"]),
                run_record["error"],
                run_record["created_at"],
                run_record["updated_at"],
            ),
        )
        db.execute("DELETE FROM orchestrator_traces WHERE run_id = ?", (run_record["run_id"],))
        for event in traces:
            db.execute(
                "INSERT INTO orchestrator_traces (run_id, step_id, data_json) VALUES (?, ?, ?)",
                (run_record["run_id"], int(event["step_id"]), json.dumps(event)),
            )


def _load_run(run_id: str, db_path: str | None) -> dict[str, Any] | None:
    if not db_path:
        with _STORE_LOCK:
            stored = _IN_MEMORY_RUNS.get(run_id)
            return json.loads(json.dumps(stored)) if stored is not None else None

    with _STORE_LOCK, _sqlite_connection(db_path) as db:
        row = db.execute(
            "SELECT * FROM orchestrator_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "workflow": row["workflow"],
            "status": row["status"],
            "state": row["state"],
            "mode": row["mode"],
            "payload": json.loads(row["payload_json"]),
            "result": json.loads(row["result_json"]),
            "step_outputs": json.loads(row["step_outputs_json"]),
            "budget": json.loads(row["budget_json"]),
            "trace_summary": json.loads(row["trace_summary_json"]),
            "error": row["error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


def _load_traces(run_id: str, db_path: str | None) -> list[dict[str, Any]] | None:
    if not db_path:
        with _STORE_LOCK:
            if run_id not in _IN_MEMORY_RUNS:
                return None
            return json.loads(json.dumps(_IN_MEMORY_TRACES.get(run_id, [])))

    with _STORE_LOCK, _sqlite_connection(db_path) as db:
        exists = db.execute(
            "SELECT 1 FROM orchestrator_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if exists is None:
            return None
        rows = db.execute(
            "SELECT data_json FROM orchestrator_traces WHERE run_id = ? ORDER BY step_id ASC, id ASC",
            (run_id,),
        ).fetchall()
        return [json.loads(row["data_json"]) for row in rows]


def _post_json_with_retry(
    *,
    service: str,
    base_url: str,
    path: str,
    payload: dict[str, Any],
    settings: OrchestratorSettings,
) -> UpstreamCallResult:
    url = f"{base_url.rstrip('/')}{path}"
    started = time.perf_counter()
    attempts = 0

    for attempt in range(settings.max_retries + 1):
        attempts = attempt + 1
        try:
            with httpx.Client(timeout=settings.timeout_seconds) as client:
                response = client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            if attempt < settings.max_retries:
                delay = settings.retry_backoff_seconds * (2**attempt)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise UpstreamTimeoutError(
                f"{service} request timed out after {attempts} attempt(s)"
            ) from exc
        except httpx.ConnectError as exc:
            if attempt < settings.max_retries:
                delay = settings.retry_backoff_seconds * (2**attempt)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise UpstreamRequestError(
                f"{service} connection failed after {attempts} attempt(s)"
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamRequestError(f"{service} HTTP error: {exc}") from exc

        if response.status_code >= 500:
            if attempt < settings.max_retries:
                delay = settings.retry_backoff_seconds * (2**attempt)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise UpstreamRequestError(
                f"{service} returned HTTP {response.status_code} after {attempts} attempt(s)"
            )
        if response.status_code >= 400:
            raise UpstreamRequestError(f"{service} returned HTTP {response.status_code}")

        try:
            body = response.json()
        except ValueError as exc:
            raise UpstreamContractError(f"{service} returned invalid JSON") from exc

        if not isinstance(body, dict):
            raise UpstreamContractError(f"{service} returned non-object JSON payload")

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return UpstreamCallResult(
            data=body,
            retry_count=attempt,
            latency_ms=elapsed_ms,
            attempts=attempts,
            url=url,
        )

    raise UpstreamRequestError(f"{service} exhausted retries")


def _forward_traces_best_effort(
    traces: list[dict[str, Any]],
    settings: OrchestratorSettings,
) -> None:
    if not settings.agentops_url or not traces:
        return
    target = f"{settings.agentops_url}/trace"
    timeout = min(settings.timeout_seconds, 2.0)
    try:
        with httpx.Client(timeout=timeout) as client:
            for event in traces:
                try:
                    client.post(target, json=event)
                except httpx.HTTPError:
                    continue
    except httpx.HTTPError:
        return


class _RunContext:
    def __init__(
        self,
        *,
        run_id: str,
        workflow: str,
        budget: BudgetSpec,
        settings: OrchestratorSettings,
    ) -> None:
        self.run_id = run_id
        self.workflow = workflow
        self.machine = WorkflowStateMachine(workflow)
        self.settings = settings
        self.budget_limits = {
            "max_steps": budget.max_steps,
            "max_tokens": budget.max_tokens,
            "max_pages": budget.max_pages,
            "max_cost_usd": budget.max_cost_usd,
        }
        self.usage = {
            "steps": 0,
            "tokens": 0,
            "pages": 0,
            "cost_usd": 0.0,
        }
        self.traces: list[dict[str, Any]] = []
        self.step_outputs: dict[str, Any] = {}
        self.upstream_calls = 0
        self.total_retries = 0
        self.used_upstream = False
        self.used_local_fallback = False
        self.budget_exceeded_reason: str | None = None
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        if self.used_upstream and self.used_local_fallback:
            return "hybrid"
        if self.used_upstream:
            return "upstream"
        return "local_standalone"

    def record_trace(
        self,
        *,
        state: str,
        kind: str,
        tool: str | None = None,
        input_data: Any = None,
        output_data: Any = None,
        latency_ms: float | None = None,
        cost_usd: float | None = None,
        retry_count: int | None = None,
        fallback_used: bool | None = None,
        dimension: str | None = None,
        score: float | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            step_id = len(self.traces) + 1
            event: dict[str, Any] = {
                "run_id": self.run_id,
                "step_id": step_id,
                "state": state,
                "agent": "orchestrator",
                "kind": kind,
                "tool": tool,
                "input": input_data,
                "output": output_data,
                "recorded_at": _utc_now_iso(),
            }
            if latency_ms is not None:
                event["latency_ms"] = round(latency_ms, 3)
            if cost_usd is not None:
                event["cost_usd"] = round(cost_usd, 6)
            if retry_count is not None:
                event["retry_count"] = retry_count
            if fallback_used is not None:
                event["fallback_used"] = fallback_used
            if dimension is not None:
                event["dimension"] = dimension
            if score is not None:
                event["score"] = score
            if error is not None:
                event["error"] = error
            self.traces.append(event)

    def check_and_reserve_budget(
        self,
        *,
        step_name: str,
        add_steps: int = 1,
        add_tokens: int = 0,
        add_pages: int = 0,
        add_cost_usd: float = 0.0,
    ) -> None:
        projected_steps = self.usage["steps"] + add_steps
        projected_tokens = self.usage["tokens"] + add_tokens
        projected_pages = self.usage["pages"] + add_pages
        projected_cost = round(self.usage["cost_usd"] + add_cost_usd, 6)

        checks = (
            ("max_steps", projected_steps, self.budget_limits["max_steps"]),
            ("max_tokens", projected_tokens, self.budget_limits["max_tokens"]),
            ("max_pages", projected_pages, self.budget_limits["max_pages"]),
            ("max_cost_usd", projected_cost, self.budget_limits["max_cost_usd"]),
        )
        for limit_name, projected, limit_value in checks:
            if limit_value is not None and projected > limit_value:
                reason = (
                    f"Budget limit '{limit_name}' exceeded at step '{step_name}': "
                    f"projected {projected} > limit {limit_value}"
                )
                raise BudgetExceededError(
                    reason,
                    {
                        "limit": limit_name,
                        "limit_value": limit_value,
                        "projected": projected,
                        "step": step_name,
                    },
                )

        self.usage["steps"] = projected_steps
        self.usage["tokens"] = projected_tokens
        self.usage["pages"] = projected_pages
        self.usage["cost_usd"] = projected_cost

    def transition(self, next_state: WorkflowState) -> None:
        self.machine.transition(next_state)

    def budget_payload(self) -> dict[str, Any]:
        return {
            "limits": dict(self.budget_limits),
            "usage": dict(self.usage),
            "exceeded": self.budget_exceeded_reason is not None,
            "exceeded_reason": self.budget_exceeded_reason,
        }

    def trace_summary(self) -> dict[str, Any]:
        states_visited: list[str] = []
        total_latency_ms = 0.0
        for item in self.traces:
            state = str(item.get("state", ""))
            if state and (not states_visited or states_visited[-1] != state):
                states_visited.append(state)
            latency = item.get("latency_ms")
            if isinstance(latency, (int, float)):
                total_latency_ms += float(latency)
        return {
            "total_steps": len(self.traces),
            "states_visited": states_visited,
            "upstream_calls": self.upstream_calls,
            "total_retries": self.total_retries,
            "total_latency_ms": round(total_latency_ms, 3),
        }


def _extract_budget(payload: BaseModel) -> BudgetSpec:
    if getattr(payload, "budget", None) is not None:
        return payload.budget  # type: ignore[return-value]
    extra = getattr(payload, "model_extra", None) or {}
    return BudgetSpec(
        max_steps=extra.get("max_steps"),
        max_tokens=extra.get("max_tokens"),
        max_pages=extra.get("max_pages"),
        max_cost_usd=extra.get("max_cost_usd", extra.get("budget_usd")),
    )


def _normalize_idea(payload: ValidateRequest) -> dict[str, Any]:
    if isinstance(payload.idea, dict):
        idea = dict(payload.idea)
    elif isinstance(payload.idea, str) and payload.idea.strip():
        idea = {"title": payload.idea.strip(), "description": payload.idea.strip()}
    else:
        idea = {}

    if payload.title and not idea.get("title"):
        idea["title"] = payload.title
    if payload.description and not idea.get("description"):
        idea["description"] = payload.description
    if payload.niche_tags and not idea.get("niche_tags"):
        idea["niche_tags"] = list(payload.niche_tags)
    if payload.estimated_hours is not None and idea.get("estimated_hours") is None:
        idea["estimated_hours"] = payload.estimated_hours

    title = str(idea.get("title") or "Untitled Idea").strip()
    description = str(idea.get("description") or idea.get("problem") or title).strip()
    idea["id"] = str(idea.get("id") or f"idea_{uuid.uuid4().hex[:8]}")
    idea["title"] = title
    idea["description"] = description
    idea["problem"] = str(idea.get("problem") or description)
    return idea


def _retrieve_evidence(
    ctx: _RunContext,
    *,
    query: str,
    niches: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    if ctx.settings.kb_url:
        call_result = _post_json_with_retry(
            service="Knowledge base",
            base_url=ctx.settings.kb_url,
            path="/search",
            payload={
                "query": query or "startup pain points",
                "sources": [],
                "niches": niches,
                "limit": limit,
            },
            settings=ctx.settings,
        )
        ctx.upstream_calls += 1
        ctx.total_retries += call_result.retry_count
        ctx.used_upstream = True
        try:
            parsed = SearchResponseModel.model_validate(call_result.data)
        except ValidationError as exc:
            raise UpstreamContractError(f"Knowledge base returned invalid response: {exc}") from exc

        evidence = [
            {
                "evidence_id": item.evidence_id,
                "card_id": item.card_id,
                "source": item.source,
                "url": item.url,
                "quote": item.quote or item.text or "",
                "verified": item.verified,
            }
            for item in parsed.items
        ]
        ctx.record_trace(
            state=WorkflowState.EVIDENCE_RETRIEVAL.value,
            kind="tool_call",
            tool="kb.search",
            input_data={"query": query, "niches": niches, "limit": limit},
            output_data={"item_count": len(evidence), "url": call_result.url},
            latency_ms=call_result.latency_ms,
            cost_usd=0.005,
            retry_count=call_result.retry_count,
            fallback_used=False,
        )
        return evidence

    ctx.used_local_fallback = True
    niche_label = niches[0] if niches else "general"
    evidence = [
        {
            "evidence_id": f"local-ev-{niche_label}-1",
            "card_id": f"local-card-{niche_label}-1",
            "source": "github",
            "url": "https://example.invalid/local-standalone",
            "quote": f"Local standalone evidence placeholder for '{query or niche_label}'.",
            "verified": True,
            "mode": "local_standalone",
        }
    ]
    ctx.record_trace(
        state=WorkflowState.EVIDENCE_RETRIEVAL.value,
        kind="local_fallback",
        tool="kb.local_standalone",
        input_data={"query": query, "niches": niches},
        output_data={"item_count": len(evidence), "mode": "local_standalone"},
        latency_ms=0.1,
        cost_usd=0.0,
        retry_count=0,
        fallback_used=True,
    )
    return evidence


def _build_scorer_context(
    idea: dict[str, Any],
    profile: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    accepted = [item for item in evidence if item.get("verified", True) is True]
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
    idea_payload["problem"] = str(idea_payload.pop("description", idea.get("problem", "")))
    return {
        "idea": idea_payload,
        "evidence": [
            {
                "evidence_id": item["evidence_id"],
                "card_id": item["card_id"],
                "source": item["source"],
                "text": item.get("quote") or item.get("text") or "",
            }
            for item in accepted
        ],
        "profile": profile_payload,
    }


def _score_group_upstream(
    *,
    group: tuple[str, ...],
    scoring_context: dict[str, Any],
    known_evidence_ids: set[str],
    settings: OrchestratorSettings,
) -> list[tuple[dict[str, Any], UpstreamCallResult]]:
    assert settings.scorer_url is not None
    group_results: list[tuple[dict[str, Any], UpstreamCallResult]] = []
    for dimension in group:
        payload = {
            **scoring_context,
            "rubric": {
                "dimension": dimension,
                "version": 3,
                "scale": "0-5",
                "anchors": {},
            },
        }
        call_result = _post_json_with_retry(
            service=f"Scorer ({dimension})",
            base_url=settings.scorer_url,
            path="/score",
            payload=payload,
            settings=settings,
        )
        try:
            item = ScoreItemModel.model_validate(call_result.data)
        except ValidationError as exc:
            raise UpstreamContractError(
                f"Scorer returned invalid response for {dimension}: {exc}"
            ) from exc
        if item.dimension != dimension:
            raise UpstreamContractError(
                f"Scorer returned dimension '{item.dimension}' when '{dimension}' was requested"
            )
        if not set(item.evidence_ids).issubset(known_evidence_ids):
            raise UpstreamContractError(
                f"Scorer returned unknown evidence IDs for {dimension}"
            )
        group_results.append((item.model_dump(mode="json"), call_result))
    return group_results


def _score_group_local(
    *,
    group: tuple[str, ...],
    idea: dict[str, Any],
    profile: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    evidence_ids = [item["evidence_id"] for item in evidence if item.get("verified", True)]
    results: list[dict[str, Any]] = []
    for dimension in group:
        if dimension == "demand_pain":
            score = min(5.0, 2.0 + float(len(evidence_ids))) if evidence_ids else 2.5
            confidence = 0.45 if evidence_ids else 0.2
            used_ids = evidence_ids
        elif dimension == "feasibility":
            hours = idea.get("estimated_hours")
            hpw = profile.get("hours_per_week")
            weeks = profile.get("weeks_available")
            team = profile.get("team_size") or 1
            if hours and hpw and weeks:
                capacity = float(hpw) * float(weeks) * float(team)
                score = 4.0 if capacity >= float(hours) else 2.0
                confidence = 0.6
            else:
                score = 2.5
                confidence = 0.2
            used_ids = []
        else:
            score = 2.5
            confidence = 0.25
            used_ids = evidence_ids[:1] if dimension in {"competition", "differentiation"} else []

        results.append(
            {
                "dimension": dimension,
                "score": score,
                "confidence": confidence,
                "evidence_ids": used_ids,
                "features": {"mode": "local_standalone"},
                "reason": "Deterministic local standalone fallback score.",
                "rubric_version": f"{dimension}@v3",
                "model": "local-standalone@v1",
            }
        )
    return results


def _score_idea(
    ctx: _RunContext,
    *,
    idea: dict[str, Any],
    profile: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    scoring_context = _build_scorer_context(idea, profile, evidence)
    known_evidence_ids = {item["evidence_id"] for item in scoring_context["evidence"]}

    if ctx.settings.scorer_url:
        ctx.used_upstream = True
        scores_by_dim: dict[str, dict[str, Any]] = {}
        call_records: list[tuple[tuple[str, ...], dict[str, Any], UpstreamCallResult]] = []

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                group: executor.submit(
                    _score_group_upstream,
                    group=group,
                    scoring_context=scoring_context,
                    known_evidence_ids=known_evidence_ids,
                    settings=ctx.settings,
                )
                for group in SCORER_GROUPS
            }
            for group, future in futures.items():
                group_results = future.result()
                for score_dict, call_result in group_results:
                    scores_by_dim[score_dict["dimension"]] = score_dict
                    call_records.append((group, score_dict, call_result))

        for group, score_dict, call_result in call_records:
            ctx.upstream_calls += 1
            ctx.total_retries += call_result.retry_count
            ctx.record_trace(
                state=WorkflowState.SCORING.value,
                kind="tool_call",
                tool="scorer.score",
                input_data={"group": list(group), "dimension": score_dict["dimension"]},
                output_data={
                    "score": score_dict["score"],
                    "confidence": score_dict["confidence"],
                    "url": call_result.url,
                },
                latency_ms=call_result.latency_ms,
                cost_usd=0.005,
                retry_count=call_result.retry_count,
                fallback_used=False,
                dimension=score_dict["dimension"],
                score=float(score_dict["score"]),
            )
        return [scores_by_dim[dim] for dim in DIMENSIONS]

    ctx.used_local_fallback = True
    scores_by_dim = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            group: executor.submit(
                _score_group_local,
                group=group,
                idea=idea,
                profile=profile,
                evidence=evidence,
            )
            for group in SCORER_GROUPS
        }
        for group, future in futures.items():
            for score_dict in future.result():
                scores_by_dim[score_dict["dimension"]] = score_dict
                ctx.record_trace(
                    state=WorkflowState.SCORING.value,
                    kind="local_fallback",
                    tool="scorer.local_standalone",
                    input_data={"group": list(group), "dimension": score_dict["dimension"]},
                    output_data={
                        "score": score_dict["score"],
                        "mode": "local_standalone",
                    },
                    latency_ms=0.05,
                    cost_usd=0.0,
                    retry_count=0,
                    fallback_used=True,
                    dimension=score_dict["dimension"],
                    score=float(score_dict["score"]),
                )
    return [scores_by_dim[dim] for dim in DIMENSIONS]


def _draft_ideas(
    ctx: _RunContext,
    *,
    niches: list[str],
    evidence: list[dict[str, Any]],
    max_ideas: int,
    max_rounds: int,
) -> dict[str, Any]:
    if ctx.settings.ideation_url:
        call_result = _post_json_with_retry(
            service="Ideation service",
            base_url=ctx.settings.ideation_url,
            path="/generate",
            payload={
                "niches": niches,
                "min_support": 2,
                "max_ideas": max_ideas,
                "max_rounds": max_rounds,
            },
            settings=ctx.settings,
        )
        ctx.upstream_calls += 1
        ctx.total_retries += call_result.retry_count
        ctx.used_upstream = True
        try:
            parsed = IdeationResponseModel.model_validate(call_result.data)
        except ValidationError as exc:
            raise UpstreamContractError(f"Ideation service returned invalid response: {exc}") from exc

        ctx.record_trace(
            state=WorkflowState.IDEA_DRAFTING.value,
            kind="tool_call",
            tool="ideation.generate",
            input_data={"niches": niches, "max_ideas": max_ideas, "max_rounds": max_rounds},
            output_data={"idea_count": len(parsed.ideas), "url": call_result.url},
            latency_ms=call_result.latency_ms,
            cost_usd=0.015,
            retry_count=call_result.retry_count,
            fallback_used=False,
        )
        return parsed.model_dump(mode="json")

    ctx.used_local_fallback = True
    niche_label = niches[0] if niches else "general-workflow"
    local_ideas = [
        {
            "title": f"{niche_label.replace('-', ' ').title()} Workflow Assistant",
            "niche": niche_label,
            "problem_signal": (
                evidence[0]["quote"] if evidence else f"Local standalone hypothesis for {niche_label}."
            ),
            "hypothesis": f"Focused standalone MVP in {niche_label}.",
            "target_users": f"Practitioners in {niche_label}",
            "validation_step": "Run 5 user problem-discovery interviews.",
            "evidence": evidence,
            "mode": "local_standalone",
        }
    ]
    ctx.record_trace(
        state=WorkflowState.IDEA_DRAFTING.value,
        kind="local_fallback",
        tool="ideation.local_standalone",
        input_data={"niches": niches, "max_ideas": max_ideas},
        output_data={"idea_count": len(local_ideas), "mode": "local_standalone"},
        latency_ms=0.1,
        cost_usd=0.0,
        retry_count=0,
        fallback_used=True,
    )
    return {
        "ideas": local_ideas[:max_ideas],
        "cards_analyzed": len(evidence),
        "mode": "local_standalone",
    }


def _evaluate_verdict(
    ctx: _RunContext,
    *,
    idea: dict[str, Any],
    profile: dict[str, Any],
    evidence: list[dict[str, Any]],
    scores: list[dict[str, Any]],
) -> dict[str, Any]:
    source_ids = {item.get("card_id") for item in evidence if item.get("card_id")}
    platforms = {item.get("source") for item in evidence if item.get("source")}
    source_count = len(source_ids)
    platform_count = len(platforms)

    hpw = profile.get("hours_per_week")
    weeks = profile.get("weeks_available")
    team = profile.get("team_size") or 1
    available_hours = (
        float(hpw) * float(weeks) * float(team)
        if hpw is not None and weeks is not None
        else None
    )
    risk_blocker = idea.get("risk_blocker")
    risk_blocker_str = str(risk_blocker) if isinstance(risk_blocker, str) else None

    if ctx.settings.verdict_url:
        call_result = _post_json_with_retry(
            service="Verdict engine",
            base_url=ctx.settings.verdict_url,
            path="/verdict",
            payload={
                "idea_id": idea["id"],
                "version": 1,
                "profile_goal": profile.get("goal"),
                "scores": scores,
                "source_count": source_count,
                "platform_count": platform_count,
                "estimated_hours": idea.get("estimated_hours"),
                "available_hours": available_hours,
                "duplicate": idea.get("duplicate"),
                "risk_blocker": risk_blocker_str,
            },
            settings=ctx.settings,
        )
        ctx.upstream_calls += 1
        ctx.total_retries += call_result.retry_count
        ctx.used_upstream = True
        try:
            VerdictResponseModel.model_validate(call_result.data)
        except ValidationError as exc:
            raise UpstreamContractError(f"Verdict engine returned invalid response: {exc}") from exc

        ctx.record_trace(
            state=WorkflowState.VERDICT.value,
            kind="tool_call",
            tool="verdict.evaluate",
            input_data={"idea_id": idea["id"], "source_count": source_count},
            output_data={
                "verdict": call_result.data.get("verdict"),
                "score": call_result.data.get("score"),
                "url": call_result.url,
            },
            latency_ms=call_result.latency_ms,
            cost_usd=0.005,
            retry_count=call_result.retry_count,
            fallback_used=False,
        )
        return call_result.data

    ctx.used_local_fallback = True
    mean_score = sum(float(item["score"]) for item in scores) / len(scores) if scores else 0.0
    score_100 = round((mean_score / 5.0) * 100.0, 2)
    if source_count == 0:
        verdict_label = "INSUFFICIENT_EVIDENCE"
    elif score_100 >= 70.0:
        verdict_label = "GO"
    elif score_100 >= 50.0:
        verdict_label = "MAYBE"
    else:
        verdict_label = "NO_GO"

    verdict_data = {
        "idea_id": idea["id"],
        "version": 1,
        "run_id": ctx.run_id,
        "verdict": verdict_label,
        "score": score_100,
        "confidence": round(
            sum(float(item["confidence"]) for item in scores) / len(scores),
            3,
        )
        if scores
        else 0.0,
        "scores": scores,
        "mode": "local_standalone",
    }
    ctx.record_trace(
        state=WorkflowState.VERDICT.value,
        kind="local_fallback",
        tool="verdict.local_standalone",
        input_data={"idea_id": idea["id"], "source_count": source_count},
        output_data={"verdict": verdict_label, "score": score_100, "mode": "local_standalone"},
        latency_ms=0.05,
        cost_usd=0.0,
        retry_count=0,
        fallback_used=True,
    )
    return verdict_data


def _finalize_failed_run(
    *,
    ctx: _RunContext,
    payload: dict[str, Any],
    status: str,
    error_message: str,
    created_at: str,
    extra_output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if ctx.machine.state not in {WorkflowState.RESULT, WorkflowState.FAILED}:
        ctx.transition(WorkflowState.FAILED)
    ctx.record_trace(
        state=WorkflowState.FAILED.value,
        kind="budget_exceeded" if status == "budget_exceeded" else "workflow_failed",
        output_data=extra_output or {"status": status},
        error=error_message,
    )
    _forward_traces_best_effort(ctx.traces, ctx.settings)
    now = _utc_now_iso()
    run_record = {
        "run_id": ctx.run_id,
        "workflow": ctx.workflow,
        "status": status,
        "state": ctx.machine.state.value,
        "mode": ctx.mode,
        "payload": payload,
        "result": None,
        "step_outputs": ctx.step_outputs,
        "budget": ctx.budget_payload(),
        "trace_summary": ctx.trace_summary(),
        "error": error_message,
        "created_at": created_at,
        "updated_at": now,
    }
    _save_run(run_record, ctx.traces, ctx.settings.db_path)
    return _public_run_view(run_record)


def _public_run_view(run_record: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": run_record["run_id"],
        "workflow": run_record["workflow"],
        "status": run_record["status"],
        "state": run_record["state"],
        "mode": run_record["mode"],
        "result": run_record["result"],
        "error": run_record["error"],
        "budget": run_record["budget"],
        "trace_summary": run_record["trace_summary"],
        "created_at": run_record["created_at"],
        "updated_at": run_record["updated_at"],
    }


def _assemble_discover_result(step_outputs: dict[str, Any], mode: str) -> dict[str, Any]:
    scored_ideas = step_outputs.get("SCORING", {}).get("ideas", [])
    return {
        "profile": step_outputs.get("PROFILE_LOOKUP", {}),
        "evidence": step_outputs.get("EVIDENCE_RETRIEVAL", []),
        "ideas": scored_ideas,
        "scores": scored_ideas[0]["scores"] if scored_ideas else [],
        "mode": mode,
    }


def _assemble_validate_result(step_outputs: dict[str, Any], mode: str) -> dict[str, Any]:
    verdict_data = step_outputs.get("VERDICT", {})
    return {
        "idea": step_outputs.get("INTAKE", {}).get("idea", {}),
        "clarifications": step_outputs.get("CLARIFY", {}),
        "evidence": step_outputs.get("EVIDENCE_RETRIEVAL", []),
        "scores": step_outputs.get("SCORING", []),
        "verdict": verdict_data,
        "mode": mode,
    }


def _execute_discover(request: DiscoverRequest, settings: OrchestratorSettings) -> dict[str, Any]:
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    created_at = _utc_now_iso()
    budget = _extract_budget(request)
    ctx = _RunContext(run_id=run_id, workflow="discover", budget=budget, settings=settings)
    raw_payload = request.model_dump(mode="json")

    try:
        niches = [item.strip() for item in request.niches if item.strip()]
        if request.niche and request.niche.strip():
            niches = [request.niche.strip(), *[n for n in niches if n != request.niche.strip()]]
        if not niches:
            niches = [item.strip() for item in request.interests if item.strip()]
        query = (request.query or " ".join(niches) or "startup pain points").strip()

        ctx.check_and_reserve_budget(step_name=WorkflowState.INTAKE.value, add_steps=1, add_tokens=20)
        ctx.step_outputs["INTAKE"] = {"niches": niches, "query": query}
        ctx.record_trace(
            state=WorkflowState.INTAKE.value,
            kind="state_transition",
            input_data={"niches": niches, "query": query},
            output_data={"accepted": True},
        )

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.PROFILE_LOOKUP.value,
            add_steps=1,
            add_tokens=20,
        )
        ctx.transition(WorkflowState.PROFILE_LOOKUP)
        profile = dict(request.profile)
        if not niches and isinstance(profile.get("interests"), list):
            niches = [str(item).strip() for item in profile["interests"] if str(item).strip()]
        ctx.step_outputs["PROFILE_LOOKUP"] = profile
        ctx.record_trace(
            state=WorkflowState.PROFILE_LOOKUP.value,
            kind="state_transition",
            input_data={"user_id": request.user_id},
            output_data={"profile_keys": sorted(profile.keys())},
        )

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.EVIDENCE_RETRIEVAL.value,
            add_steps=1,
            add_tokens=150,
            add_pages=1,
            add_cost_usd=0.005 if settings.kb_url else 0.0,
        )
        ctx.transition(WorkflowState.EVIDENCE_RETRIEVAL)
        evidence = _retrieve_evidence(
            ctx,
            query=query,
            niches=niches,
            limit=20 if request.deep_search else 10,
        )
        ctx.step_outputs["EVIDENCE_RETRIEVAL"] = evidence

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.IDEA_DRAFTING.value,
            add_steps=1,
            add_tokens=300,
            add_cost_usd=0.015 if settings.ideation_url else 0.0,
        )
        ctx.transition(WorkflowState.IDEA_DRAFTING)
        draft_output = _draft_ideas(
            ctx,
            niches=niches,
            evidence=evidence,
            max_ideas=request.max_ideas,
            max_rounds=request.max_rounds,
        )
        ctx.step_outputs["IDEA_DRAFTING"] = draft_output

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.SCORING.value,
            add_steps=1,
            add_tokens=400,
            add_cost_usd=0.03 if settings.scorer_url else 0.0,
        )
        ctx.transition(WorkflowState.SCORING)
        scored_ideas: list[dict[str, Any]] = []
        for idea in draft_output.get("ideas", []):
            idea_copy = dict(idea)
            idea_evidence = idea_copy.get("evidence") or evidence
            scores = _score_idea(
                ctx,
                idea={
                    **idea_copy,
                    "description": idea_copy.get("problem_signal") or idea_copy.get("hypothesis") or "",
                },
                profile=profile,
                evidence=idea_evidence,
            )
            idea_copy["scores"] = scores
            scored_ideas.append(idea_copy)
        ctx.step_outputs["SCORING"] = {"ideas": scored_ideas}

        ctx.transition(WorkflowState.RESULT)
        result = _assemble_discover_result(ctx.step_outputs, ctx.mode)
        ctx.record_trace(
            state=WorkflowState.RESULT.value,
            kind="state_transition",
            output_data={"idea_count": len(scored_ideas), "mode": ctx.mode},
        )
    except BudgetExceededError as exc:
        ctx.budget_exceeded_reason = exc.reason
        return _finalize_failed_run(
            ctx=ctx,
            payload=raw_payload,
            status="budget_exceeded",
            error_message=exc.reason,
            created_at=created_at,
            extra_output=exc.detail,
        )
    except OrchestratorError as exc:
        return _finalize_failed_run(
            ctx=ctx,
            payload=raw_payload,
            status="failed",
            error_message=str(exc),
            created_at=created_at,
        )

    _forward_traces_best_effort(ctx.traces, settings)
    now = _utc_now_iso()
    run_record = {
        "run_id": run_id,
        "workflow": "discover",
        "status": "completed",
        "state": ctx.machine.state.value,
        "mode": ctx.mode,
        "payload": raw_payload,
        "result": result,
        "step_outputs": ctx.step_outputs,
        "budget": ctx.budget_payload(),
        "trace_summary": ctx.trace_summary(),
        "error": None,
        "created_at": created_at,
        "updated_at": now,
    }
    _save_run(run_record, ctx.traces, settings.db_path)
    return _public_run_view(run_record)


def _execute_validate(request: ValidateRequest, settings: OrchestratorSettings) -> dict[str, Any]:
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    created_at = _utc_now_iso()
    budget = _extract_budget(request)
    ctx = _RunContext(run_id=run_id, workflow="validate", budget=budget, settings=settings)
    raw_payload = request.model_dump(mode="json")

    try:
        idea = _normalize_idea(request)
        profile = dict(request.profile)

        ctx.check_and_reserve_budget(step_name=WorkflowState.INTAKE.value, add_steps=1, add_tokens=20)
        ctx.step_outputs["INTAKE"] = {"idea": idea, "profile": profile}
        ctx.record_trace(
            state=WorkflowState.INTAKE.value,
            kind="state_transition",
            input_data={"idea_id": idea["id"], "title": idea["title"]},
            output_data={"accepted": True},
        )

        ctx.check_and_reserve_budget(step_name=WorkflowState.CLARIFY.value, add_steps=1, add_tokens=30)
        ctx.transition(WorkflowState.CLARIFY)
        clarifications = {
            "target_segment": request.clarifications.get("target_segment")
            or idea.get("target_segment")
            or "general_users",
            "answers": dict(request.clarifications),
            "query": f"{idea['title']} {idea['description']}".strip()[:200],
        }
        ctx.step_outputs["CLARIFY"] = clarifications
        ctx.record_trace(
            state=WorkflowState.CLARIFY.value,
            kind="state_transition",
            input_data={"idea_id": idea["id"]},
            output_data={"target_segment": clarifications["target_segment"]},
        )

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.EVIDENCE_RETRIEVAL.value,
            add_steps=1,
            add_tokens=150,
            add_pages=1,
            add_cost_usd=0.005 if settings.kb_url else 0.0,
        )
        ctx.transition(WorkflowState.EVIDENCE_RETRIEVAL)
        niches = [str(tag).strip() for tag in idea.get("niche_tags", []) if str(tag).strip()]
        evidence = _retrieve_evidence(
            ctx,
            query=clarifications["query"],
            niches=niches,
            limit=20 if request.deep_search else 10,
        )
        ctx.step_outputs["EVIDENCE_RETRIEVAL"] = evidence

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.SCORING.value,
            add_steps=1,
            add_tokens=400,
            add_cost_usd=0.03 if settings.scorer_url else 0.0,
        )
        ctx.transition(WorkflowState.SCORING)
        scores = _score_idea(ctx, idea=idea, profile=profile, evidence=evidence)
        ctx.step_outputs["SCORING"] = scores

        ctx.check_and_reserve_budget(
            step_name=WorkflowState.VERDICT.value,
            add_steps=1,
            add_tokens=100,
            add_cost_usd=0.005 if settings.verdict_url else 0.0,
        )
        ctx.transition(WorkflowState.VERDICT)
        verdict_data = _evaluate_verdict(
            ctx,
            idea=idea,
            profile=profile,
            evidence=evidence,
            scores=scores,
        )
        ctx.step_outputs["VERDICT"] = verdict_data

        ctx.transition(WorkflowState.RESULT)
        result = _assemble_validate_result(ctx.step_outputs, ctx.mode)
        ctx.record_trace(
            state=WorkflowState.RESULT.value,
            kind="state_transition",
            output_data={"verdict": verdict_data.get("verdict"), "mode": ctx.mode},
        )
    except BudgetExceededError as exc:
        ctx.budget_exceeded_reason = exc.reason
        return _finalize_failed_run(
            ctx=ctx,
            payload=raw_payload,
            status="budget_exceeded",
            error_message=exc.reason,
            created_at=created_at,
            extra_output=exc.detail,
        )
    except OrchestratorError as exc:
        return _finalize_failed_run(
            ctx=ctx,
            payload=raw_payload,
            status="failed",
            error_message=str(exc),
            created_at=created_at,
        )

    _forward_traces_best_effort(ctx.traces, settings)
    now = _utc_now_iso()
    run_record = {
        "run_id": run_id,
        "workflow": "validate",
        "status": "completed",
        "state": ctx.machine.state.value,
        "mode": ctx.mode,
        "payload": raw_payload,
        "result": result,
        "step_outputs": ctx.step_outputs,
        "budget": ctx.budget_payload(),
        "trace_summary": ctx.trace_summary(),
        "error": None,
        "created_at": created_at,
        "updated_at": now,
    }
    _save_run(run_record, ctx.traces, settings.db_path)
    return _public_run_view(run_record)


def _replay_stored_run(run_record: dict[str, Any]) -> dict[str, Any]:
    workflow = run_record["workflow"]
    step_outputs = run_record["step_outputs"]
    machine = WorkflowStateMachine(workflow)

    if run_record["status"] != "completed":
        machine.transition(WorkflowState.FAILED)
        return {
            "run_id": run_record["run_id"],
            "workflow": workflow,
            "status": run_record["status"],
            "state": machine.state.value,
            "mode": run_record["mode"],
            "replay": True,
            "upstream_calls_made": 0,
            "result": run_record["result"],
            "error": run_record["error"],
            "budget": run_record["budget"],
            "trace_summary": run_record["trace_summary"],
        }

    if workflow == "discover":
        for next_state in (
            WorkflowState.PROFILE_LOOKUP,
            WorkflowState.EVIDENCE_RETRIEVAL,
            WorkflowState.IDEA_DRAFTING,
            WorkflowState.SCORING,
            WorkflowState.RESULT,
        ):
            machine.transition(next_state)
        replayed_result = _assemble_discover_result(step_outputs, run_record["mode"])
    elif workflow == "validate":
        for next_state in (
            WorkflowState.CLARIFY,
            WorkflowState.EVIDENCE_RETRIEVAL,
            WorkflowState.SCORING,
            WorkflowState.VERDICT,
            WorkflowState.RESULT,
        ):
            machine.transition(next_state)
        replayed_result = _assemble_validate_result(step_outputs, run_record["mode"])
    else:
        raise HTTPException(status_code=500, detail=f"Unsupported stored workflow: {workflow}")

    return {
        "run_id": run_record["run_id"],
        "workflow": workflow,
        "status": run_record["status"],
        "state": machine.state.value,
        "mode": run_record["mode"],
        "replay": True,
        "upstream_calls_made": 0,
        "result": replayed_result,
        "error": run_record["error"],
        "budget": run_record["budget"],
        "trace_summary": run_record["trace_summary"],
    }


app = FastAPI(title="Orchestrator")


@app.post("/discover")
def discover(payload: DiscoverRequest) -> dict[str, Any]:
    try:
        settings = _load_settings()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return _execute_discover(payload, settings)


@app.post("/validate")
def validate(payload: ValidateRequest) -> dict[str, Any]:
    try:
        settings = _load_settings()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return _execute_validate(payload, settings)


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    settings = _load_settings()
    run_record = _load_run(run_id, settings.db_path)
    if run_record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return _public_run_view(run_record)


@app.get("/runs/{run_id}/trace")
def get_run_trace(run_id: str) -> list[dict[str, Any]]:
    settings = _load_settings()
    traces = _load_traces(run_id, settings.db_path)
    if traces is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return traces


@app.post("/runs/{run_id}/replay")
def replay_run(run_id: str) -> dict[str, Any]:
    settings = _load_settings()
    run_record = _load_run(run_id, settings.db_path)
    if run_record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return _replay_stored_run(run_record)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    try:
        settings = _load_settings()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if settings.db_path:
        try:
            with _sqlite_connection(settings.db_path) as db:
                db.execute("SELECT 1").fetchone()
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail="Orchestrator storage unavailable") from exc
    return {"status": "ready"}
