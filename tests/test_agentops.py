import sqlite3

from fastapi.testclient import TestClient

from services.agentops.src import main
from services.common import storage


def _client(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTOPS_DB_PATH", raising=False)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "agentops.sqlite")
    return TestClient(main.app)


def test_configured_agentops_database_path_is_used(tmp_path, monkeypatch):
    shared_database = tmp_path / "shared.sqlite"
    trace_database = tmp_path / "agentops" / "traces.sqlite"
    monkeypatch.setattr(storage, "DB_PATH", shared_database)
    monkeypatch.setenv("AGENTOPS_DB_PATH", str(trace_database))

    with TestClient(main.app) as client:
        response = client.post("/trace", json={"run_id": "configured-path"})

    assert response.status_code == 200
    assert shared_database.is_file()
    assert trace_database.is_file()
    assert main.store.get_traces("configured-path")[0]["run_id"] == "configured-path"


def test_existing_shared_trace_table_remains_readable(tmp_path, monkeypatch):
    database_path = tmp_path / "existing.sqlite"
    monkeypatch.delenv("AGENTOPS_DB_PATH", raising=False)
    monkeypatch.setattr(storage, "DB_PATH", database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE traces (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "run_id TEXT NOT NULL, data TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO traces(run_id, data) VALUES (?, ?)",
            ("existing-run", '{"run_id": "existing-run"}'),
        )

    main.store.initialize()

    traces = main.store.get_traces("existing-run")
    assert len(traces) == 1
    assert traces[0]["run_id"] == "existing-run"


def test_traces_persist_across_app_restarts_and_replay_in_storage_order(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        first = client.post(
            "/trace",
            json={"run_id": "run-1", "step_id": 2, "kind": "tool_call", "output": {"x": 1}},
        )
        second = client.post(
            "/trace",
            json={"run_id": "run-1", "step_id": 1, "kind": "decision", "output": {"y": 2}},
        )

    assert first.status_code == 200
    assert second.status_code == 200
    with _client(tmp_path, monkeypatch) as client:
        replay = client.get("/runs/run-1/replay")
        trace = client.get("/runs/run-1/trace")

    assert replay.status_code == 200
    assert replay.json()["mode"] == "read_only"
    assert replay.json()["event_count"] == 2
    assert [event["step_id"] for event in replay.json()["events"]] == [2, 1]
    assert trace.json()[0]["trace_id"] < trace.json()[1]["trace_id"]


def test_metrics_use_only_observed_cost_cache_retry_fallback_and_latency_values(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        client.post(
            "/trace",
            json={
                "run_id": "run-1",
                "cost_usd": 0.125,
                "cache_hit": True,
                "retry_count": 1,
                "fallback_used": False,
                "latency_ms": 10,
            },
        )
        client.post(
            "/trace",
            json={
                "run_id": "run-1",
                "cost_usd": 0.25,
                "cache_hit": False,
                "retry_count": 0,
                "fallback_used": True,
                "latency_ms": 30,
            },
        )
        client.post("/trace", json={"run_id": "run-2"})
        metrics = client.get("/metrics").json()
        prometheus = client.get("/metrics/prometheus")

    assert metrics["trace_records"] == 3
    assert metrics["total_cost_usd"] == 0.375
    assert metrics["cost_observations"] == 2
    assert metrics["cache_hit_rate"] == 0.5
    assert metrics["cache_observations"] == 2
    assert metrics["retry_count_total"] == 1
    assert metrics["retry_observations"] == 2
    assert metrics["fallback_count"] == 1
    assert metrics["fallback_rate"] == 0.5
    assert metrics["mean_latency_ms"] == 20
    assert "agentops_cost_usd_total 0.375" in prometheus.text


def test_metrics_report_missing_observations_as_unknown(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        metrics = client.get("/metrics").json()

    assert metrics["trace_records"] == 0
    assert metrics["total_cost_usd"] is None
    assert metrics["cache_hit_rate"] is None
    assert metrics["retry_count_total"] is None
    assert metrics["fallback_rate"] is None
    assert metrics["mean_latency_ms"] is None


def test_budget_reservations_prevent_overspending_and_settle_actual_cost(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        configured = client.put(
            "/runs/run-budget/budget",
            json={"budget_usd": 1.0},
        )
        reservation = client.post(
            "/runs/run-budget/budget/reservations",
            json={"estimated_cost_usd": 0.75},
        )
        denied = client.post(
            "/runs/run-budget/budget/reservations",
            json={"estimated_cost_usd": 0.3},
        )
        reservation_id = reservation.json()["reservation_id"]
        settled = client.post(
            f"/runs/run-budget/budget/reservations/{reservation_id}/settle",
            json={"actual_cost_usd": 0.5},
        )
        repeated_settlement = client.post(
            f"/runs/run-budget/budget/reservations/{reservation_id}/settle",
            json={"actual_cost_usd": 0.5},
        )
        budget = client.get("/runs/run-budget/budget").json()

    assert configured.status_code == 200
    assert reservation.status_code == 200
    assert reservation.json()["remaining_usd"] == 0.25
    assert denied.status_code == 402
    assert settled.status_code == 200
    assert settled.json()["spent_usd"] == 0.5
    assert settled.json()["reserved_usd"] == 0
    assert repeated_settlement.status_code == 409
    assert budget["remaining_usd"] == 0.5


def test_budget_reports_missing_configuration_and_supports_release(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        missing = client.post(
            "/runs/run-missing/budget/reservations",
            json={"estimated_cost_usd": 0.1},
        )
        client.put("/runs/run-release/budget", json={"budget_usd": 0.2})
        reservation = client.post(
            "/runs/run-release/budget/reservations",
            json={"estimated_cost_usd": 0.15},
        )
        released = client.post(
            "/runs/run-release/budget/reservations/"
            f"{reservation.json()['reservation_id']}/release"
        )

    assert missing.status_code == 404
    assert released.status_code == 200
    assert released.json()["status"] == "released"
    assert released.json()["remaining_usd"] == 0.2


def test_drift_report_compares_recent_scores_to_previous_window(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        empty_report = client.get("/drift?window_size=2&threshold=0.5").json()
        for score in (1, 1, 4, 4):
            client.post(
                "/trace",
                json={
                    "run_id": "run-drift",
                    "dimension": "demand_pain",
                    "score": score,
                },
            )
        report = client.get("/drift?window_size=2&threshold=0.5").json()

    assert empty_report["status"] == "insufficient_data"
    assert report["status"] == "drift_detected"
    assert report["dimensions"]["demand_pain"]["baseline_mean"] == 1
    assert report["dimensions"]["demand_pain"]["recent_mean"] == 4
    assert report["dimensions"]["demand_pain"]["mean_delta"] == 3
    assert report["dimensions"]["competition"]["status"] == "insufficient_data"


def test_drift_report_marks_partial_coverage_instead_of_global_stability(
    tmp_path,
    monkeypatch,
):
    with _client(tmp_path, monkeypatch) as client:
        for score in (2, 2, 2, 2):
            client.post(
                "/trace",
                json={
                    "run_id": "run-partial",
                    "dimension": "competition",
                    "score": score,
                },
            )
        report = client.get("/drift?window_size=2&threshold=0.5").json()

    assert report["status"] == "partial"
    assert report["dimensions"]["competition"]["status"] == "stable"
