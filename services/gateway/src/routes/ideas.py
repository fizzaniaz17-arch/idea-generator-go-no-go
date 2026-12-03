from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException, Query

from services.common.schemas import ChallengeRequest, PublicCriticRequest, WhatIfRequest


@dataclass(frozen=True)
class IdeaRouteServices:
    authenticate: Callable[..., Any]
    list_ideas: Callable[..., Any]
    list_idea_versions: Callable[..., Any]
    load_idea: Callable[..., Any]
    latest_idea_version: Callable[..., Any]
    apply_whatif: Callable[..., Any]
    apply_challenge: Callable[..., Any]
    check_claim: Callable[..., Any]
    dimensions: tuple[str, ...]


def create_idea_router(services: IdeaRouteServices) -> APIRouter:
    router = APIRouter()

    @router.get("/ideas")
    def ideas(authorization: str | None = Header(default=None)):
        return {"ideas": services.list_ideas(services.authenticate(authorization))}

    @router.get("/ideas/{idea_id}/versions")
    def idea_versions(idea_id: str, authorization: str | None = Header(default=None)):
        versions = services.list_idea_versions(services.authenticate(authorization), idea_id)
        if versions is None:
            raise HTTPException(status_code=404, detail="Idea not found")
        return {"idea_id": idea_id, "versions": versions}

    @router.get("/ideas/{idea_id}")
    def idea_detail(idea_id: str, authorization: str | None = Header(default=None)):
        idea = services.load_idea(services.authenticate(authorization), idea_id)
        if not idea:
            raise HTTPException(status_code=404, detail="Idea not found")
        return idea

    @router.get("/compare")
    def compare_ideas(
        first_id: str = Query(min_length=1),
        second_id: str = Query(min_length=1),
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        first = services.list_idea_versions(user_id, first_id)
        second = services.list_idea_versions(user_id, second_id)
        if not first or not second:
            raise HTTPException(status_code=404, detail="Both ideas must exist for this user")
        first_verdict = first[-1]["verdict"]
        second_verdict = second[-1]["verdict"]
        return {
            "first": {"idea": first[-1]["idea"], "verdict": first_verdict},
            "second": {"idea": second[-1]["idea"], "verdict": second_verdict},
            "dimensions": {
                dimension: {
                    "first": next(
                        item["score"] for item in first_verdict["scores"]
                        if item["dimension"] == dimension
                    ),
                    "second": next(
                        item["score"] for item in second_verdict["scores"]
                        if item["dimension"] == dimension
                    ),
                }
                for dimension in services.dimensions
            },
        }

    @router.post("/whatif")
    def what_if(payload: WhatIfRequest, authorization: str | None = Header(default=None)):
        user_id = services.authenticate(authorization)
        return services.apply_whatif(user_id, payload.idea_id, payload.dimension, payload.score)

    @router.post("/ideas/{idea_id}/whatif")
    def idea_what_if(
        idea_id: str,
        payload: WhatIfRequest,
        authorization: str | None = Header(default=None),
    ):
        if payload.idea_id != idea_id:
            raise HTTPException(status_code=422, detail="Path idea_id must match request idea_id")
        user_id = services.authenticate(authorization)
        return services.apply_whatif(user_id, idea_id, payload.dimension, payload.score)

    @router.post("/ideas/{idea_id}/challenge")
    def challenge(
        idea_id: str,
        payload: ChallengeRequest,
        authorization: str | None = Header(default=None),
    ):
        if payload.idea_id != idea_id:
            raise HTTPException(status_code=422, detail="Path idea_id must match request idea_id")
        user_id = services.authenticate(authorization)
        return services.apply_challenge(user_id, idea_id, payload)

    @router.post("/critic/check")
    def critic_check(
        payload: PublicCriticRequest,
        authorization: str | None = Header(default=None),
    ):
        user_id = services.authenticate(authorization)
        latest = services.latest_idea_version(user_id, payload.idea_id)
        evidence = latest["input"].get("evidence", [])
        return {
            "results": [
                {
                    "claim": claim.text,
                    **services.check_claim(claim.text, claim.evidence_ids, evidence),
                }
                for claim in payload.claims
            ]
        }

    return router
