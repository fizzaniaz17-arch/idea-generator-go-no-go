import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.tools.src.fetcher import FetchError, FetchResult, ToolFetcher

fetcher = ToolFetcher(
    producthunt_access_token=os.getenv("PRODUCTHUNT_ACCESS_TOKEN"),
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        fetcher.close()


app = FastAPI(title="Controlled Tool Layer", lifespan=lifespan)


class FetchRequest(BaseModel):
    source: Literal["hackernews", "github", "producthunt"]
    resource: Literal[
        "topstories",
        "newstories",
        "askstories",
        "showstories",
        "jobstories",
        "item",
        "search_repositories",
        "posts",
    ]
    parameters: dict[str, str] = Field(default_factory=dict)


class FetchResponse(BaseModel):
    source: str
    url: str
    status_code: int
    content_type: str
    text: str
    cache_hit: bool
    fetched_at: str


@app.post("/fetch", response_model=FetchResponse)
def fetch(payload: FetchRequest) -> FetchResult:
    try:
        return fetcher.fetch(payload.source, payload.resource, payload.parameters)
    except FetchError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers=error.headers or None,
        ) from error


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    return {"status": "ready"}
