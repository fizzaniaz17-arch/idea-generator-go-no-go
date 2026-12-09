import json
import threading
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from services.orchestrator.src import main as orchestrator_main
from services.orchestrator.src.state_machine import WorkflowState, WorkflowStateMachine


@pytest.mark.parametrize(
    ("kind", "flow"),
    [
        (
            "discover",
            [
                WorkflowState.PROFILE_LOOKUP,
                WorkflowState.EVIDENCE_RETRIEVAL,
                WorkflowState.IDEA_DRAFTING,
                WorkflowState.SCORING,
                WorkflowState.RESULT,
            ],
        ),
        (
            "validate",
            [
                WorkflowState.CLARIFY,
                WorkflowState.EVIDENCE_RETRIEVAL,
                WorkflowState.SCORING,
                WorkflowState.VERDICT,
                WorkflowState.RESULT,
            ],
        ),
    ],
)
def test_workflow_machine_accepts_only_the_declared_order(kind, flow):
    machine = WorkflowStateMachine(kind)
    for state in flow:
        assert machine.transition(state) is state
    assert machine.state is WorkflowState.RESULT


def test_workflow_machine_rejects_skipped_states_and_invalid_failure():
    machine = WorkflowStateMachine("validate")
    with pytest.raises(ValueError, match="Invalid workflow transition"):
        machine.transition(WorkflowState.EVIDENCE_RETRIEVAL)
    machine.transition(WorkflowState.FAILED)
    with pytest.raises(ValueError, match="Cannot fail"):
        machine.transition(WorkflowState.FAILED)


@pytest.fixture(autouse=True)
def _clean_orchestrator_state(monkeypatch: pytest.MonkeyPatch):
    for env_var in (
        "KB_URL",
        "IDEATION_URL",
        "SCORER_URL",
        "VERDICT_URL",
        "AGENTOPS_URL",
        "ORCHESTRATOR_DB_PATH",
        "ORCHESTRATOR_TIMEOUT_SECONDS",
        "ORCHESTRATOR_MAX_RETRIES",
        "ORCHESTRATOR_RETRY_BACKOFF_SECONDS",
    ):
        monkeypatch.delenv(env_var, raising=False)
    orchestrator_main._IN_MEMORY_RUNS.clear()
    orchestrator_main._IN_MEMORY_TRACES.clear()
    yield
    orchestrator_main._IN_MEMORY_RUNS.clear()
    orchestrator_main._IN_MEMORY_TRACES.clear()


def _install_mock_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Any,
) -> None:
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _client_factory(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", _client_factory)


def _configure_upstream_urls(monkeypatch: pytest.MonkeyPatch, *, with_agentops: bool = False) -> None:
    monkeypatch.setenv("KB_URL", "http://kb.test")
    monkeypatch.setenv("IDEATION_URL", "http://ideation.test")
    monkeypatch.setenv("SCORER_URL", "http://scorer.test")
    monkeypatch.setenv("VERDICT_URL", "http://verdict.test")
    if with_agentops:
        monkeypatch.setenv("AGENTOPS_URL", "http://agentops.test")


def _default_upstream_handler(
    calls: list[tuple[str, dict[str, Any]]],
    *,
    barrier: threading.Barrier | None = None,
):
    lock = threading.Lock()

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        url = str(request.url)
        with lock:
            calls.append((url, body))

        if url == "http://kb.test/search":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "evidence_id": "ev-1",
                            "card_id": "card-1",
                            "quote": "Students struggle to track capstone tasks.",
                            "source": "reddit",
                            "url": "https://reddit.com/r/cs/1",
                            "verified": True,
                        },
                        {
                            "evidence_id": "ev-2",
                            "card_id": "card-2",
                            "quote": "Manual spreadsheets break for team sprints.",
                            "source": "github",
                            "url": "https://github.com/org/repo/issues/1",
                            "verified": True,
                        },
                    ],
                    "total": 2,
                },
            )

        if url == "http://ideation.test/generate":
            return httpx.Response(
                200,
                json={
                    "ideas": [
                        {
                            "title": "Capstone Sprint Radar",
                            "niche": "edtech",
                            "problem_signal": "Students struggle to track capstone tasks.",
                            "hypothesis": "Automated milestone radar for student teams.",
                            "target_users": "CS capstone teams",
                            "validation_step": "Interview 5 student teams.",
                            "evidence": [
                                {
                                    "evidence_id": "ev-1",
                                    "card_id": "card-1",
                                    "source": "reddit",
                                    "url": "https://reddit.com/r/cs/1",
                                    "quote": "Students struggle to track capstone tasks.",
                                    "verified": True,
                                }
                            ],
                        }
                    ],
                    "cards_analyzed": 2,
                },
            )

        if url == "http://scorer.test/score":
            dimension = body["rubric"]["dimension"]
            if barrier is not None and dimension in {
                "demand_pain",
                "competition",
                "feasibility",
                "risk",
            }:
                barrier.wait(timeout=3.0)
            return httpx.Response(
                200,
                json={
                    "dimension": dimension,
                    "score": 4.0,
                    "confidence": 0.85,
                    "evidence_ids": ["ev-1"],
                    "features": {"source": "mock"},
                    "reason": f"Strong evidence for {dimension}.",
                    "rubric_version": f"{dimension}@v3",
                    "model": "mock-scorer@v1",
                },
            )

        if url == "http://verdict.test/verdict":
            return httpx.Response(
                200,
                json={
                    "idea_id": body["idea_id"],
                    "version": 1,
                    "verdict": "GO",
                    "score": 80.0,
                    "confidence": 0.85,
                    "scores": body["scores"],
                },
            )

        if url == "http://agentops.test/trace":
            return httpx.Response(200, json={"stored": True, "trace_id": 1, "count": 1})

        return httpx.Response(404, json={"detail": "Not found"})

    return _handler


def test_health_ready_and_missing_run_endpoints():
    client = TestClient(orchestrator_main.app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get("/runs/missing-run").status_code == 404
    assert client.get("/runs/missing-run/trace").status_code == 404
    assert client.post("/runs/missing-run/replay").status_code == 404


def test_standalone_local_fallback_workflows():
    client = TestClient(orchestrator_main.app)

    discover_resp = client.post("/discover", json={"niche": "dev-tools"})
    assert discover_resp.status_code == 200
    discover_body = discover_resp.json()
    assert discover_body["status"] == "completed"
    assert discover_body["state"] == "RESULT"
    assert discover_body["mode"] == "local_standalone"
    assert discover_body["result"]["mode"] == "local_standalone"
    assert len(discover_body["result"]["scores"]) == 6

    validate_resp = client.post(
        "/validate",
        json={"title": "Automated Lab Grader", "description": "Grade student labs faster."},
    )
    assert validate_resp.status_code == 200
    validate_body = validate_resp.json()
    assert validate_body["status"] == "completed"
    assert validate_body["state"] == "RESULT"
    assert validate_body["mode"] == "local_standalone"
    assert validate_body["result"]["verdict"]["mode"] == "local_standalone"


def test_discover_and_validate_workflows_with_mocked_upstream(monkeypatch: pytest.MonkeyPatch):
    _configure_upstream_urls(monkeypatch, with_agentops=True)
    calls: list[tuple[str, dict[str, Any]]] = []
    _install_mock_transport(monkeypatch, _default_upstream_handler(calls))
    client = TestClient(orchestrator_main.app)

    discover_resp = client.post(
        "/discover",
        json={
            "niche": "edtech",
            "profile": {"hours_per_week": 15, "weeks_available": 10, "team_size": 2},
        },
    )
    assert discover_resp.status_code == 200
    discover_body = discover_resp.json()
    assert discover_body["status"] == "completed"
    assert discover_body["state"] == "RESULT"
    assert discover_body["mode"] == "upstream"
    assert discover_body["trace_summary"]["states_visited"] == [
        "INTAKE",
        "PROFILE_LOOKUP",
        "EVIDENCE_RETRIEVAL",
        "IDEA_DRAFTING",
        "SCORING",
        "RESULT",
    ]
    discover_trace = client.get(f"/runs/{discover_body['run_id']}/trace").json()
    assert [step["step_id"] for step in discover_trace] == list(range(1, len(discover_trace) + 1))

    calls.clear()
    validate_resp = client.post(
        "/validate",
        json={
            "idea": {
                "id": "idea-42",
                "title": "Capstone Sprint Radar",
                "description": "Milestone tracker for student engineering teams.",
                "estimated_hours": 100,
            },
            "profile": {"goal": "course_project", "hours_per_week": 15, "weeks_available": 10},
            "clarifications": {"target_segment": "CS capstone teams"},
        },
    )
    assert validate_resp.status_code == 200
    validate_body = validate_resp.json()
    assert validate_body["status"] == "completed"
    assert validate_body["state"] == "RESULT"
    assert validate_body["result"]["verdict"]["verdict"] == "GO"
    assert validate_body["trace_summary"]["states_visited"] == [
        "INTAKE",
        "CLARIFY",
        "EVIDENCE_RETRIEVAL",
        "SCORING",
        "VERDICT",
        "RESULT",
    ]

    fetched = client.get(f"/runs/{validate_body['run_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["result"] == validate_body["result"]
    assert fetched.json()["budget"]["usage"]["steps"] == 5
    agentops_calls = [c for c in calls if c[0] == "http://agentops.test/trace"]
    assert len(agentops_calls) == validate_body["trace_summary"]["total_steps"]


def test_parallel_scoring_across_four_groups(monkeypatch: pytest.MonkeyPatch):
    _configure_upstream_urls(monkeypatch)
    calls: list[tuple[str, dict[str, Any]]] = []
    # A 4-party barrier proves all 4 scorer groups run concurrently in ThreadPoolExecutor(max_workers=4).
    barrier = threading.Barrier(4)
    _install_mock_transport(monkeypatch, _default_upstream_handler(calls, barrier=barrier))
    client = TestClient(orchestrator_main.app)

    resp = client.post(
        "/validate",
        json={"title": "Parallel Test Idea", "description": "Testing concurrent scorer groups."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    scored_dims = [item["dimension"] for item in body["result"]["scores"]]
    assert scored_dims == [
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    scorer_calls = [c[1]["rubric"]["dimension"] for c in calls if c[0] == "http://scorer.test/score"]
    assert set(scorer_calls) == set(scored_dims)


def test_retry_recovery_with_exponential_backoff(monkeypatch: pytest.MonkeyPatch):
    _configure_upstream_urls(monkeypatch)
    monkeypatch.setenv("ORCHESTRATOR_MAX_RETRIES", "2")
    monkeypatch.setenv("ORCHESTRATOR_RETRY_BACKOFF_SECONDS", "0.05")

    sleep_calls: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda seconds: sleep_calls.append(seconds))

    kb_attempts = {"count": 0}
    verdict_attempts = {"count": 0}
    calls: list[tuple[str, dict[str, Any]]] = []
    base_handler = _default_upstream_handler(calls)

    def _flaky_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "http://kb.test/search":
            kb_attempts["count"] += 1
            if kb_attempts["count"] <= 2:
                return httpx.Response(503, json={"detail": "transient unavailable"})
        if url == "http://verdict.test/verdict":
            verdict_attempts["count"] += 1
            if verdict_attempts["count"] == 1:
                raise httpx.ReadTimeout("transient read timeout", request=request)
        return base_handler(request)

    _install_mock_transport(monkeypatch, _flaky_handler)
    client = TestClient(orchestrator_main.app)

    resp = client.post(
        "/validate",
        json={"title": "Flaky Upstream Idea", "description": "Recovers after transient 503 and timeout."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert kb_attempts["count"] == 3
    assert verdict_attempts["count"] == 2
    assert sleep_calls == [0.05, 0.1, 0.05]
    assert body["trace_summary"]["total_retries"] == 3


def test_timeout_exhaustion_transitions_cleanly_to_failed(monkeypatch: pytest.MonkeyPatch):
    _configure_upstream_urls(monkeypatch)
    monkeypatch.setenv("ORCHESTRATOR_MAX_RETRIES", "2")
    monkeypatch.setenv("ORCHESTRATOR_RETRY_BACKOFF_SECONDS", "0.01")
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

    calls: list[tuple[str, dict[str, Any]]] = []
    base_handler = _default_upstream_handler(calls)

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "http://kb.test/search":
            raise httpx.ReadTimeout("kb timed out", request=request)
        return base_handler(request)

    _install_mock_transport(monkeypatch, _timeout_handler)
    client = TestClient(orchestrator_main.app)

    resp = client.post(
        "/validate",
        json={"title": "Timeout Idea", "description": "Triggers upstream KB timeout failure."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failed"
    assert body["state"] == "FAILED"
    assert "timed out" in body["error"].lower()

    stored = client.get(f"/runs/{body['run_id']}").json()
    assert stored["state"] == "FAILED"
    trace = client.get(f"/runs/{body['run_id']}/trace").json()
    assert trace[-1]["state"] == "FAILED"
    assert trace[-1]["kind"] == "workflow_failed"


@pytest.mark.parametrize(
    "budget",
    [
        {"max_steps": 2},
        {"max_cost_usd": 0.001},
        {"max_tokens": 100},
        {"max_pages": 0},
    ],
)
def test_budget_exhaustion_stops_before_upstream_calls(
    monkeypatch: pytest.MonkeyPatch,
    budget: dict[str, Any],
):
    _configure_upstream_urls(monkeypatch)
    calls: list[tuple[str, dict[str, Any]]] = []
    _install_mock_transport(monkeypatch, _default_upstream_handler(calls))
    client = TestClient(orchestrator_main.app)

    resp = client.post(
        "/validate",
        json={
            "title": "Budget Constrained Idea",
            "description": "Should abort before calling upstream KB/scorer/verdict.",
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "budget_exceeded"
    assert body["state"] == "FAILED"
    assert body["budget"]["exceeded"] is True
    assert calls == []

    trace = client.get(f"/runs/{body['run_id']}/trace").json()
    assert trace[-1]["state"] == "FAILED"
    assert trace[-1]["kind"] == "budget_exceeded"


def test_sqlite_persistence_and_zero_upstream_replay(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    db_path = tmp_path / "orchestrator.db"
    monkeypatch.setenv("ORCHESTRATOR_DB_PATH", str(db_path))
    _configure_upstream_urls(monkeypatch)

    calls: list[tuple[str, dict[str, Any]]] = []
    _install_mock_transport(monkeypatch, _default_upstream_handler(calls))
    client = TestClient(orchestrator_main.app)

    original = client.post(
        "/validate",
        json={
            "idea": {
                "id": "idea-persist",
                "title": "SQLite Replay Idea",
                "description": "Persisted for deterministic offline replay.",
            }
        },
    )
    assert original.status_code == 200
    original_body = original.json()
    run_id = original_body["run_id"]
    assert db_path.exists()
    assert len(calls) > 0

    # Simulate process restart: clear in-memory dicts and forbid any httpx.Client usage.
    orchestrator_main._IN_MEMORY_RUNS.clear()
    orchestrator_main._IN_MEMORY_TRACES.clear()

    def _forbid_upstream(*args: Any, **kwargs: Any):
        raise AssertionError("Replay must not call any upstream HTTP service")

    monkeypatch.setattr(httpx, "Client", _forbid_upstream)

    persisted_run = client.get(f"/runs/{run_id}")
    assert persisted_run.status_code == 200
    assert persisted_run.json()["result"] == original_body["result"]

    persisted_trace = client.get(f"/runs/{run_id}/trace")
    assert persisted_trace.status_code == 200
    assert len(persisted_trace.json()) == original_body["trace_summary"]["total_steps"]

    replay_resp = client.post(f"/runs/{run_id}/replay")
    assert replay_resp.status_code == 200
    replay_body = replay_resp.json()
    assert replay_body["replay"] is True
    assert replay_body["upstream_calls_made"] == 0
    assert replay_body["state"] == "RESULT"
    assert replay_body["result"] == original_body["result"]


def test_discover_sqlite_replay_and_scorer_contract_validation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    db_path = tmp_path / "discover_orch.db"
    monkeypatch.setenv("ORCHESTRATOR_DB_PATH", str(db_path))
    _configure_upstream_urls(monkeypatch)

    calls: list[tuple[str, dict[str, Any]]] = []
    _install_mock_transport(monkeypatch, _default_upstream_handler(calls))
    client = TestClient(orchestrator_main.app)

    original = client.post("/discover", json={"niche": "edtech"})
    assert original.status_code == 200
    original_body = original.json()
    assert original_body["status"] == "completed"

    orchestrator_main._IN_MEMORY_RUNS.clear()
    orchestrator_main._IN_MEMORY_TRACES.clear()
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No HTTP allowed in replay")),
    )

    replay = client.post(f"/runs/{original_body['run_id']}/replay")
    assert replay.status_code == 200
    assert replay.json()["replay"] is True
    assert replay.json()["upstream_calls_made"] == 0
    assert replay.json()["result"] == original_body["result"]


def test_scorer_unknown_evidence_id_transitions_to_failed(monkeypatch: pytest.MonkeyPatch):
    _configure_upstream_urls(monkeypatch)
    calls: list[tuple[str, dict[str, Any]]] = []
    base_handler = _default_upstream_handler(calls)

    def _bad_scorer_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "http://scorer.test/score":
            body = json.loads(request.content.decode("utf-8"))
            dim = body["rubric"]["dimension"]
            return httpx.Response(
                200,
                json={
                    "dimension": dim,
                    "score": 4.0,
                    "confidence": 0.9,
                    "evidence_ids": ["fabricated-ev-999"],
                    "features": {},
                    "reason": "Fabricated citation",
                    "rubric_version": f"{dim}@v3",
                    "model": "bad-scorer@v1",
                },
            )
        return base_handler(request)

    _install_mock_transport(monkeypatch, _bad_scorer_handler)
    client = TestClient(orchestrator_main.app)

    resp = client.post("/validate", json={"title": "Bad Citation Idea", "description": "Tests validation."})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failed"
    assert body["state"] == "FAILED"
    assert "unknown evidence ids" in body["error"].lower()

