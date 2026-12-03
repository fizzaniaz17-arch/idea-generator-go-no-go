import asyncio
import json
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException
from fastapi.responses import StreamingResponse

from services.common.schemas import (
    AnswerRequest,
    ApprovalRequest,
    DiscoverRequest,
    ValidateRequest,
)


@dataclass(frozen=True)
class RunRouteServices:
    authenticate: Callable[..., Any]
    apply_run_ceilings: Callable[..., Any]
    new_run: Callable[..., Any]
    maybe_approval: Callable[..., Any]
    run_workflow: Callable[..., Any]
    run_replay: Callable[..., Any]
    run_response: Callable[..., Any]
    load_run: Callable[..., Any]
    list_runs: Callable[..., Any]
    list_traces: Callable[..., Any]
    save_run: Callable[..., Any]
    trace: Callable[..., Any]
    max_run_cost: Callable[[], float]


def create_run_router(services: RunRouteServices) -> APIRouter:
    router = APIRouter()

    @router.post("/discover", status_code=202)
    def discover(
        payload: DiscoverRequest,
        background_tasks: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        request_data = services.apply_run_ceilings(payload.model_dump())
        run_id = services.new_run(user_id, "discover", request_data, "running")
        pending = services.maybe_approval(user_id, run_id, "discover", request_data)
        if pending:
            return pending
        background_tasks.add_task(services.run_workflow, user_id, run_id, "discover", request_data)
        return services.run_response(run_id, "running")

    @router.post("/validate", status_code=202)
    def validate(
        payload: ValidateRequest,
        background_tasks: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        request_data = services.apply_run_ceilings(payload.model_dump(exclude_none=True))
        run_id = services.new_run(user_id, "validate", request_data, "running")
        if not request_data["idea"].get("estimated_hours"):
            services.save_run(
                run_id,
                user_id,
                "validate",
                "awaiting_answer",
                {
                    "request": request_data,
                    "question": "How many total build hours do you estimate for this idea?",
                },
            )
            services.trace(
                run_id,
                2,
                "intake",
                "decision",
                "clarify_hours",
                {"field": "estimated_hours"},
                {"status": "awaiting_answer"},
            )
            return services.run_response(
                run_id,
                "awaiting_answer",
                question="How many total build hours do you estimate for this idea?",
            )
        pending = services.maybe_approval(user_id, run_id, "validate", request_data)
        if pending:
            return pending
        background_tasks.add_task(services.run_workflow, user_id, run_id, "validate", request_data)
        return services.run_response(run_id, "running")

    @router.get("/runs/{run_id}")
    def run_status(run_id: str, authorization: str | None = Header(default=None)):
        user_id = services.authenticate(authorization)
        run = services.load_run(run_id, user_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return run

    @router.post("/runs/{run_id}/replay", status_code=202)
    def replay_run(
        run_id: str,
        background_tasks: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        source = services.load_run(run_id, user_id)
        if not source:
            raise HTTPException(status_code=404, detail="Run not found")
        if source["kind"] not in {"discover", "validate"} or source["status"] != "completed":
            raise HTTPException(status_code=409, detail="Only completed Discover or Validate runs can be replayed")
        if "recorded_evaluations" not in source:
            raise HTTPException(status_code=409, detail="This run does not contain replayable results")
        replay_id = services.new_run(user_id, "replay", {"source_run_id": run_id}, "running")
        background_tasks.add_task(services.run_replay, user_id, replay_id, source)
        return services.run_response(replay_id, "running", source_run_id=run_id)

    @router.get("/runs/{run_id}/events")
    async def run_events(run_id: str, authorization: str | None = Header(default=None)):
        user_id = services.authenticate(authorization)
        if not services.load_run(run_id, user_id):
            raise HTTPException(status_code=404, detail="Run not found")

        async def stream():
            emitted = 0
            while True:
                records = services.list_traces(run_id)
                for record in records[emitted:]:
                    yield f"data: {json.dumps(record)}\n\n"
                emitted = len(records)
                run = services.load_run(run_id, user_id)
                if not run or run["status"] not in {"running"}:
                    break
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @router.post("/runs/{run_id}/answer")
    def answer(
        run_id: str,
        payload: AnswerRequest,
        background_tasks: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        run = services.load_run(run_id, user_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        if run["status"] != "awaiting_answer":
            raise HTTPException(status_code=409, detail="Run is not waiting for an answer")
        try:
            hours = float(payload.answer.strip().lower().removesuffix("hours").strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="Answer must include an estimated number of hours",
            ) from exc
        if not 1 <= hours <= 100_000:
            raise HTTPException(status_code=422, detail="Estimated hours must be between 1 and 100000")
        request_data = run["request"]
        request_data["idea"]["estimated_hours"] = hours
        pending = services.maybe_approval(user_id, run_id, "validate", request_data)
        if pending:
            return pending
        background_tasks.add_task(services.run_workflow, user_id, run_id, "validate", request_data)
        return services.run_response(run_id, "running")

    @router.post("/runs/{run_id}/approve")
    def approve(
        run_id: str,
        payload: ApprovalRequest,
        background_tasks: BackgroundTasks,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        run = services.load_run(run_id, user_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        if run["status"] != "awaiting_approval":
            raise HTTPException(status_code=409, detail="Run is not waiting for approval")
        if payload.decision == "decline":
            services.save_run(run_id, user_id, run["kind"], "declined", {"request": run["request"]})
            services.trace(
                run_id,
                3,
                "orchestrator",
                "decision",
                "approval_declined",
                {},
                {"status": "declined"},
            )
            return services.run_response(run_id, "declined")
        estimated = float(run["estimated_cost_usd"])
        approved_budget = (
            payload.approved_budget_usd
            if payload.approved_budget_usd is not None
            else float(run["requested_budget_usd"])
        )
        if approved_budget < estimated:
            raise HTTPException(status_code=422, detail="Approved budget is below the estimated cost")
        if approved_budget > services.max_run_cost():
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
        services.trace(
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
        background_tasks.add_task(services.run_workflow, user_id, run_id, run["kind"], request_data)
        return services.run_response(run_id, "running")

    @router.get("/runs/{run_id}/trace")
    def run_trace(run_id: str, authorization: str | None = Header(default=None)):
        user_id = services.authenticate(authorization)
        if not services.load_run(run_id, user_id):
            raise HTTPException(status_code=404, detail="Run not found")
        return services.list_traces(run_id)

    @router.get("/runs")
    def runs(authorization: str | None = Header(default=None)):
        return {"runs": services.list_runs(services.authenticate(authorization))}

    return router
