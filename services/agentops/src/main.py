import math
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from statistics import fmean
from typing import Any

from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from services.agentops.src import store
from services.common import storage

SCORE_DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    storage.init_db()
    store.initialize()
    yield


app = FastAPI(title="AgenticOps", lifespan=lifespan)


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    run_id: str = Field(min_length=1, max_length=128)
    step_id: int | None = Field(default=None, ge=0)
    agent: str | None = None
    kind: str | None = None
    tool: str | None = None
    input: Any = None
    output: Any = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    latency_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cost_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cache_hit: bool | None = None
    retry_count: int | None = Field(default=None, ge=0)
    fallback_used: bool | None = None
    dimension: str | None = None
    score: float | None = Field(default=None, ge=0, le=5, allow_inf_nan=False)


class BudgetInput(BaseModel):
    budget_usd: float = Field(ge=0, allow_inf_nan=False)


class ReservationInput(BaseModel):
    estimated_cost_usd: float = Field(ge=0, allow_inf_nan=False)


class SettlementInput(BaseModel):
    actual_cost_usd: float = Field(ge=0, allow_inf_nan=False)


@app.post("/trace")
def add_trace(payload: TraceEvent) -> dict[str, int | bool]:
    trace_id = store.add_trace(payload.model_dump(mode="json"))
    return {"stored": True, "trace_id": trace_id, "count": store.trace_count()}


@app.get("/runs/{run_id}/trace")
def get_trace(run_id: str = Path(min_length=1, max_length=128)) -> list[dict[str, Any]]:
    return store.get_traces(run_id)


@app.get("/runs/{run_id}/replay")
def replay_run(run_id: str = Path(min_length=1, max_length=128)) -> dict[str, Any]:
    events = store.get_traces(run_id)
    return {
        "run_id": run_id,
        "event_count": len(events),
        "mode": "read_only",
        "events": events,
    }


@app.put(
    "/runs/{run_id}/budget",
    responses={
        409: {"description": "Budget cannot be reduced below spent and reserved costs."}
    },
)
def configure_budget(
    payload: BudgetInput,
    run_id: str = Path(min_length=1, max_length=128),
) -> dict[str, Any]:
    try:
        return store.set_budget(run_id, payload.budget_usd)
    except store.BudgetExceeded as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get(
    "/runs/{run_id}/budget",
    responses={404: {"description": "No budget is configured for this run."}},
)
def read_budget(run_id: str = Path(min_length=1, max_length=128)) -> dict[str, Any]:
    try:
        return store.get_budget(run_id)
    except store.BudgetNotConfigured as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.post(
    "/runs/{run_id}/budget/reservations",
    responses={
        402: {"description": "The run budget would be exceeded."},
        404: {"description": "No budget is configured for this run."},
    },
)
def reserve_budget(
    payload: ReservationInput,
    run_id: str = Path(min_length=1, max_length=128),
) -> dict[str, Any]:
    try:
        return store.reserve_budget(run_id, payload.estimated_cost_usd)
    except store.BudgetNotConfigured as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except store.BudgetExceeded as error:
        raise HTTPException(status_code=402, detail=str(error)) from error


@app.post(
    "/runs/{run_id}/budget/reservations/{reservation_id}/settle",
    responses={
        404: {"description": "The budget reservation was not found."},
        409: {"description": "The budget reservation is already finalized."},
    },
)
def settle_budget_reservation(
    payload: SettlementInput,
    run_id: str = Path(min_length=1, max_length=128),
    reservation_id: str = Path(min_length=1, max_length=64),
) -> dict[str, Any]:
    try:
        return store.settle_reservation(
            run_id,
            reservation_id,
            payload.actual_cost_usd,
        )
    except store.ReservationNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except store.ReservationFinalized as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post(
    "/runs/{run_id}/budget/reservations/{reservation_id}/release",
    responses={
        404: {"description": "The budget reservation was not found."},
        409: {"description": "The budget reservation is already finalized."},
    },
)
def release_budget_reservation(
    run_id: str = Path(min_length=1, max_length=128),
    reservation_id: str = Path(min_length=1, max_length=64),
) -> dict[str, Any]:
    try:
        return store.release_reservation(run_id, reservation_id)
    except store.ReservationNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except store.ReservationFinalized as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/metrics")
def metrics(run_id: str | None = Query(default=None, max_length=128)) -> dict[str, Any]:
    return _metrics_for_events(store.get_traces(run_id))


@app.get("/metrics/prometheus", response_class=PlainTextResponse)
def prometheus_metrics() -> PlainTextResponse:
    metrics_data = _metrics_for_events(store.get_traces())
    metric_definitions = (
        ("agentops_trace_records", "gauge", "Persisted trace records.", "trace_records"),
        ("agentops_cost_usd_total", "counter", "Observed total cost in USD.", "total_cost_usd"),
        ("agentops_cache_hit_rate", "gauge", "Observed cache hit ratio.", "cache_hit_rate"),
        ("agentops_retry_count_total", "counter", "Observed retry count.", "retry_count_total"),
        ("agentops_fallback_count_total", "counter", "Observed fallback count.", "fallback_count"),
        ("agentops_fallback_rate", "gauge", "Observed fallback ratio.", "fallback_rate"),
        ("agentops_latency_ms_average", "gauge", "Observed mean latency in milliseconds.", "mean_latency_ms"),
    )
    lines: list[str] = []
    for metric_name, metric_type, description, field in metric_definitions:
        value = metrics_data[field]
        if value is None:
            continue
        lines.extend(
            (
                f"# HELP {metric_name} {description}",
                f"# TYPE {metric_name} {metric_type}",
                f"{metric_name} {value}",
            )
        )
    return PlainTextResponse(
        content="\n".join(lines) + ("\n" if lines else ""),
        media_type="text/plain; version=0.0.4",
    )


@app.get("/drift")
def drift_report(
    window_size: int = Query(default=50, ge=2, le=5000),
    threshold: float = Query(default=0.5, ge=0, le=5, allow_inf_nan=False),
) -> dict[str, Any]:
    events = store.get_traces()
    reports: dict[str, dict[str, Any]] = {}
    detected = False
    sufficient_dimensions = 0
    for dimension in SCORE_DIMENSIONS:
        scores = [
            score
            for event in events
            if event.get("dimension") == dimension
            and (score := _finite_number(event.get("score"))) is not None
            and 0 <= score <= 5
        ]
        if len(scores) < 2 * window_size:
            reports[dimension] = {
                "status": "insufficient_data",
                "observations": len(scores),
                "required_observations": 2 * window_size,
                "baseline_mean": None,
                "recent_mean": None,
                "mean_delta": None,
                "drift_detected": None,
            }
            continue
        sufficient_dimensions += 1
        baseline_mean = fmean(scores[-2 * window_size : -window_size])
        recent_mean = fmean(scores[-window_size:])
        mean_delta = recent_mean - baseline_mean
        dimension_drift = abs(mean_delta) > threshold
        detected = detected or dimension_drift
        reports[dimension] = {
            "status": "drift_detected" if dimension_drift else "stable",
            "observations": len(scores),
            "required_observations": 2 * window_size,
            "baseline_mean": round(baseline_mean, 4),
            "recent_mean": round(recent_mean, 4),
            "mean_delta": round(mean_delta, 4),
            "drift_detected": dimension_drift,
        }
    if detected:
        status = "drift_detected"
    elif sufficient_dimensions == len(SCORE_DIMENSIONS):
        status = "stable"
    elif sufficient_dimensions:
        status = "partial"
    else:
        status = "insufficient_data"
    return {
        "status": status,
        "window_size": window_size,
        "threshold": threshold,
        "dimensions": reports,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/ready",
    responses={503: {"description": "Trace storage is unavailable."}},
)
def ready() -> dict[str, str]:
    try:
        store.trace_count()
    except sqlite3.Error as error:
        raise HTTPException(status_code=503, detail="Trace storage is unavailable") from error
    return {"status": "ready"}


def _finite_number(value: object) -> float | None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    return float(value)


def _metrics_for_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    costs = [
        value
        for event in events
        if (value := _finite_number(event.get("cost_usd"))) is not None and value >= 0
    ]
    cache_observations = [
        event["cache_hit"]
        for event in events
        if isinstance(event.get("cache_hit"), bool)
    ]
    retries = [
        event["retry_count"]
        for event in events
        if (
            isinstance(event.get("retry_count"), int)
            and not isinstance(event["retry_count"], bool)
            and event["retry_count"] >= 0
        )
    ]
    fallback_observations = [
        event["fallback_used"]
        for event in events
        if isinstance(event.get("fallback_used"), bool)
    ]
    latencies = [
        value
        for event in events
        if (value := _finite_number(event.get("latency_ms"))) is not None and value >= 0
    ]
    return {
        "trace_records": len(events),
        "run_count": len({event["run_id"] for event in events}),
        "total_cost_usd": round(sum(costs), 8) if costs else None,
        "cost_observations": len(costs),
        "cache_hit_rate": (
            sum(cache_observations) / len(cache_observations)
            if cache_observations
            else None
        ),
        "cache_observations": len(cache_observations),
        "retry_count_total": sum(retries) if retries else None,
        "retry_observations": len(retries),
        "fallback_count": sum(fallback_observations) if fallback_observations else None,
        "fallback_rate": (
            sum(fallback_observations) / len(fallback_observations)
            if fallback_observations
            else None
        ),
        "fallback_observations": len(fallback_observations),
        "mean_latency_ms": round(fmean(latencies), 4) if latencies else None,
        "latency_observations": len(latencies),
    }
