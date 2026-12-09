import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from services.gateway.src import main as gateway_main
from services.gateway.src.main import app
from services.gateway.src.services import upstream
from services.verdict.src.engine import DIMENSIONS


def _search_item(**overrides):
    return {
        "evidence_id": "card-1#c0",
        "card_id": "card-1",
        "quote": "Students need a reliable study planner.",
        "source": "github",
        "url": "https://github.com/example/project",
        "retrieved_at": "2026-12-04T10:00:00+00:00",
        "fetched_at": "2026-12-03T10:00:00+00:00",
        "score": 0.75,
        "niche_tags": ["education"],
        "verified": True,
        **overrides,
    }


def _score_batch(evidence_ids):
    return {
        "scores": [
            {
                "dimension": dimension,
                "score": 4.0,
                "confidence": 0.8,
                "evidence_ids": evidence_ids,
                "features": {},
                "reason": "Evidence-backed baseline score.",
                "rubric_version": "3",
                "model": "heuristic-scorer@v1",
            }
            for dimension in DIMENSIONS
        ],
        "parallel": True,
        "model": "heuristic-scorer@v1",
    }


def _ideation_response():
    return {
        "ideas": [
            {
                "title": "Education Study Planner Helper",
                "niche": "education",
                "problem_signal": "study planning",
                "hypothesis": "A workflow for student teams.",
                "target_users": "student teams",
                "validation_step": "Interview students about their planning workflow.",
                "gap_analysis": {"supporting_card_count": 2, "source_count": 2},
                "skeptic_review": {"concerns": ["Repeated wording is not proof."]},
                "evidence": [
                    {
                        "evidence_id": "card-1#c0",
                        "card_id": "card-1",
                        "source": "github",
                        "url": "https://github.com/example/project",
                        "title": "Study planner",
                        "quote": "Students need a reliable study planner.",
                    },
                    {
                        "evidence_id": "card-2#c0",
                        "card_id": "card-2",
                        "source": "hackernews",
                        "url": "https://news.ycombinator.com/item?id=1",
                        "title": "Study workflow",
                        "quote": "Students discuss their study workflow.",
                    },
                ],
                "debate": [{"round": 1, "agent": "skeptic", "message": "Validate manually."}],
            }
        ],
        "cards_analyzed": 2,
        "max_rounds": 3,
        "debate_round_limit": 3,
        "agent_implementation": "deterministic_baseline",
        "reason": None,
        "limitations": ["Repeated text is a candidate signal only."],
    }


def _response(payload, status_code=200):
    return httpx.Response(
        status_code,
        json=payload,
        request=httpx.Request("POST", "http://service.test"),
    )


def test_search_evidence_validates_kb_response_and_keeps_provenance(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000/")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json, timeout))
        return _response({"items": [_search_item()], "total": 1})

    monkeypatch.setattr(upstream.httpx, "post", post)

    evidence = upstream.search_evidence("study planner", ["education"], limit=20)

    assert requests[0][0] == "http://kb:8000/search"
    assert requests[0][1] == {
        "query": "study planner",
        "sources": [],
        "niches": ["education"],
        "limit": 20,
    }
    assert evidence[0]["evidence_id"] == "card-1#c0"
    assert evidence[0]["source"] == "github"
    assert evidence[0]["verified"] is True


def test_score_idea_requests_all_dimensions_with_profile_and_verified_evidence(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json))
        return _response(_score_batch(["card-1#c0"]))

    monkeypatch.setattr(upstream.httpx, "post", post)
    evidence = [_search_item(), {**_search_item(evidence_id="unverified"), "verified": False}]

    scores = upstream.score_idea(
        {"estimated_hours": 120, "title": "Ignored by the scorer API"},
        {
            "hours_per_week": 12,
            "weeks_available": 10,
            "team_size": 2,
            "skills": ["python"],
            "learning_priorities": ["portfolio APIs"],
        },
        evidence,
    )

    assert requests[0][0] == "http://scorer:8000/score-all"
    assert requests[0][1]["idea"] == {
        "title": "Ignored by the scorer API",
        "estimated_hours": 120,
        "problem": "",
    }
    assert requests[0][1]["profile"] == {
        "hours_per_week": 12,
        "weeks_available": 10,
        "team_size": 2,
        "learning_priorities": ["portfolio APIs"],
        "skills": ["python"],
    }
    assert requests[0][1]["evidence"] == [
        {
            "evidence_id": "card-1#c0",
            "card_id": "card-1",
            "source": "github",
            "text": "Students need a reliable study planner.",
        }
    ]
    assert {item["dimension"] for item in scores} == set(DIMENSIONS)
    assert all(item["model"] == "heuristic-scorer@v1" for item in scores)


def test_upstream_request_retries_timeout_with_bounded_backoff(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setenv("UPSTREAM_MAX_RETRIES", "1")
    monkeypatch.setenv("UPSTREAM_RETRY_BACKOFF_SECONDS", "0")
    calls = []

    def post(url, *, json, timeout):
        calls.append(url)
        if len(calls) == 1:
            request = httpx.Request("POST", url)
            raise httpx.ReadTimeout("timed out", request=request)
        return _response({"items": [], "total": 0})

    monkeypatch.setattr(upstream.httpx, "post", post)

    assert upstream.search_evidence("study planner", []) == []
    assert calls == ["http://kb:8000/search"] * 2


def test_score_idea_rejects_incomplete_or_untrusted_scorer_results(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setattr(
        upstream.httpx,
        "post",
        lambda *_args, **_kwargs: _response(
            _score_batch(["unknown-evidence-id"])
        ),
    )

    with pytest.raises(upstream.UpstreamContractError, match="unknown evidence IDs"):
        upstream.score_idea(
            {"estimated_hours": 100},
            {
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "skills": [],
            },
            [_search_item()],
        )


def test_validate_uses_kb_and_scorer_services(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setenv("UPSTREAM_MAX_RETRIES", "1")
    monkeypatch.setenv("UPSTREAM_RETRY_BACKOFF_SECONDS", "0")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json))
        if url.endswith("/search"):
            if sum(request[0].endswith("/search") for request in requests) == 1:
                raise httpx.ReadTimeout("temporary timeout", request=httpx.Request("POST", url))
            return _response({"items": [_search_item()], "total": 1})
        if url.endswith("/score-all"):
            return _response(_score_batch(["card-1#c0"]))
        raise AssertionError(f"Unexpected upstream URL: {url}")

    monkeypatch.setattr(upstream.httpx, "post", post)

    with TestClient(app) as client:
        email = f"upstream-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['token']}"}
        started = client.post(
            "/validate",
            headers=headers,
            json={
                "idea": {
                    "title": "Campus planner",
                    "description": "A workflow for coordinating student project work.",
                    "niche_tags": ["education"],
                    "estimated_hours": 100,
                }
            },
        )
        run = client.get(f"/runs/{started.json()['run_id']}", headers=headers).json()
        traces = client.get(
            f"/runs/{started.json()['run_id']}/trace",
            headers=headers,
        ).json()

    assert started.status_code == 202
    assert run["status"] == "completed"
    assert [request[0].rsplit("/", 1)[-1] for request in requests] == [
        "search",
        "search",
        "score-all",
    ]
    assert requests[0][1]["niches"] == ["education"]
    scoring_request = next(request[1] for request in requests if request[0].endswith("/score-all"))
    assert scoring_request["evidence"] == [
        {
            "evidence_id": "card-1#c0",
            "card_id": "card-1",
            "source": "github",
            "text": "Students need a reliable study planner.",
        }
    ]
    assert scoring_request["idea"]["title"] == "Campus planner"
    assert scoring_request["idea"]["problem"] == (
        "A workflow for coordinating student project work."
    )
    assert run["result"]["evidence"][0]["verified"] is True
    assert {item["model"] for item in run["result"]["scores"]} == {
        "heuristic-scorer@v1"
    }
    retrieval_trace = next(item for item in traces if item["tool"] == "search_kb")
    scoring_trace = next(item for item in traces if item["tool"] == "score_idea")
    assert retrieval_trace["retries"] == 1
    assert scoring_trace["retries"] == 0
    assert scoring_trace["model"] == "heuristic-scorer@v1"
    assert retrieval_trace["model"] == "knowledge-base"
    assert all(record["run_id"] == started.json()["run_id"] for record in traces)


def test_discover_is_not_run_with_fixtures_when_integrations_are_configured(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")

    with TestClient(app) as client:
        email = f"discover-upstream-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        response = client.post(
            "/discover",
            headers={"Authorization": f"Bearer {registered.json()['token']}"},
            json={},
        )

    assert response.status_code == 503
    assert "IDEATION_URL" in response.json()["detail"]


def test_discover_uses_ideation_and_scorer_services(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setenv("IDEATION_URL", "http://ideation:8000")
    monkeypatch.setenv("UPSTREAM_MAX_RETRIES", "0")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json))
        if url.endswith("/generate"):
            return _response(_ideation_response())
        if url.endswith("/search"):
            return _response(
                {
                    "items": [
                        _search_item(),
                        _search_item(
                            evidence_id="card-2#c0",
                            card_id="card-2",
                            source="hackernews",
                            url="https://news.ycombinator.com/item?id=1",
                            quote="Students discuss their study workflow.",
                        ),
                    ],
                    "total": 2,
                }
            )
        if url.endswith("/score-all"):
            evidence_ids = [item["evidence_id"] for item in json["evidence"]]
            result = _score_batch(evidence_ids)
            result["parallel"] = False
            result["model"] = "tinyllama-qlora@fe8a4ea1ffed"
            for item in result["scores"]:
                item["model"] = result["model"]
            return _response(result)
        raise AssertionError(f"Unexpected upstream URL: {url}")

    monkeypatch.setattr(upstream.httpx, "post", post)

    with TestClient(app) as client:
        email = f"discover-integrated-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['token']}"}
        started = client.post("/discover", headers=headers, json={"niche": "education"})
        run = client.get(f"/runs/{started.json()['run_id']}", headers=headers).json()
        traces = client.get(
            f"/runs/{started.json()['run_id']}/trace",
            headers=headers,
        ).json()

    assert run["status"] == "completed"
    assert run["result"]["ideas"][0]["idea"]["title"] == "Education Study Planner Helper"
    assert [request[0].rsplit("/", 1)[-1] for request in requests] == [
        "generate",
        "search",
        "score-all",
    ]
    assert requests[0][1] == {
        "niches": ["education"],
        "min_support": 2,
        "max_ideas": 5,
        "max_rounds": 3,
    }
    assert requests[1][1]["query"] == "study planning"
    assert {item["source"] for item in requests[2][1]["evidence"]} == {
        "github",
        "hackernews",
    }
    assert {item["text"] for item in requests[2][1]["evidence"]} == {
        "Students need a reliable study planner.",
        "Students discuss their study workflow.",
    }
    ideation_trace = next(item for item in traces if item["tool"] == "generate_ideas")
    assert ideation_trace["model"] == "deterministic_baseline"
    assert all(record["run_id"] == started.json()["run_id"] for record in traces)


def test_discover_does_not_score_ideation_evidence_not_confirmed_by_kb(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setenv("IDEATION_URL", "http://ideation:8000")
    monkeypatch.setenv("UPSTREAM_MAX_RETRIES", "0")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json))
        if url.endswith("/generate"):
            return _response(_ideation_response())
        if url.endswith("/search"):
            return _response({"items": [], "total": 0})
        if url.endswith("/score-all"):
            return _response(_score_batch([]))
        raise AssertionError(f"Unexpected upstream URL: {url}")

    monkeypatch.setattr(upstream.httpx, "post", post)

    with TestClient(app) as client:
        email = f"discover-unconfirmed-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['token']}"}
        started = client.post("/discover", headers=headers, json={"niche": "education"})
        run = client.get(f"/runs/{started.json()['run_id']}", headers=headers).json()

    assert run["status"] == "completed"
    assert requests[2][1]["evidence"] == []
    idea_evidence = run["result"]["ideas"][0]["verdict"]["evidence"]
    assert idea_evidence
    assert all(item["verified"] is False for item in idea_evidence)


def test_validate_empty_kb_results_return_insufficient_evidence(monkeypatch):
    monkeypatch.setenv("KB_URL", "http://kb:8000")
    monkeypatch.setenv("SCORER_URL", "http://scorer:8000")
    monkeypatch.setenv("UPSTREAM_MAX_RETRIES", "0")
    requests = []

    def post(url, *, json, timeout):
        requests.append((url, json))
        if url.endswith("/search"):
            return _response({"items": [], "total": 0})
        return _response(_score_batch([]))

    monkeypatch.setattr(upstream.httpx, "post", post)

    with TestClient(app) as client:
        email = f"empty-upstream-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['token']}"}
        started = client.post(
            "/validate",
            headers=headers,
            json={
                "idea": {
                    "title": "Campus planner",
                    "description": "A workflow for coordinating student project work.",
                    "estimated_hours": 100,
                }
            },
        )
        run = client.get(f"/runs/{started.json()['run_id']}", headers=headers).json()

    assert run["status"] == "completed"
    assert run["result"]["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert requests[1][1]["evidence"] == []


def test_production_requires_retrieval_and_scorer_urls(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://db/ideas")
    monkeypatch.delenv("KB_URL", raising=False)
    monkeypatch.delenv("SCORER_URL", raising=False)

    with pytest.raises(RuntimeError, match="KB_URL and SCORER_URL are required"):
        gateway_main.validate_startup_environment()
