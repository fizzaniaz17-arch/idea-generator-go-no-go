import uuid

from fastapi.testclient import TestClient

from services.gateway.src import main as gateway_main
from services.gateway.src.main import app


def register(client):
    email = f"member1-{uuid.uuid4().hex}@example.com"
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "project123"},
    )
    assert response.status_code == 200
    return email, response.json()["token"]


def test_health_and_ready():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").json()["status"] == "ready"


def test_index_serves_static_html_response():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert 'id="notice"' in response.text
        stream_script = client.get("/run-stream.mjs")
        assert stream_script.status_code == 200
        assert stream_script.headers["content-type"].startswith("text/javascript")


def test_register_login_and_profile_round_trip():
    with TestClient(app) as client:
        email = f"member1-{uuid.uuid4().hex}@example.com"
        registered = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        assert registered.status_code == 200
        token = registered.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        profile = client.put(
            "/profile",
            headers=headers,
            json={
                "user_id": "ignored",
                "name": "Hamza Ahmad",
                "degree": "Software Engineering",
                "university": "FAST-NUCES",
                "campus": "Islamabad Campus",
                "skills": ["python", "react"],
                "skill_levels": {"python": "beginner"},
                "learning_priorities": ["API design"],
                "career_priorities": ["open-source experience"],
                "hours_per_week": 18,
                "weeks_available": 12,
                "team_size": 3,
                "compute": "laptop",
                "goal": "portfolio",
                "project_budget_usd": 100,
                "available_technology": ["Python", "SQLite"],
                "interests": ["education"],
            },
        )
        assert profile.status_code == 200

        stored = client.get("/profile", headers=headers)
        assert stored.status_code == 200
        assert stored.json()["goal"] == "portfolio"
        assert stored.json()["team_size"] == 3
        assert stored.json()["name"] == "Hamza Ahmad"
        assert stored.json()["learning_priorities"] == ["API design"]
        assert stored.json()["career_priorities"] == ["open-source experience"]
        assert stored.json()["project_budget_usd"] == 100

        logged_in = client.post(
            "/auth/login",
            json={"email": email, "password": "project123"},
        )
        assert logged_in.status_code == 200


def test_new_profile_keeps_unconfirmed_student_details_empty():
    with TestClient(app) as client:
        _, token = register(client)
        profile = client.get(
            "/profile",
            headers={"Authorization": f"Bearer {token}"},
        ).json()

    assert profile["name"] is None
    assert profile["degree"] is None
    assert profile["university"] is None
    assert profile["campus"] is None
    assert profile["hours_per_week"] is None
    assert profile["weeks_available"] is None
    assert profile["team_size"] is None
    assert profile["goal"] is None
    assert profile["project_budget_usd"] is None
    assert profile["learning_priorities"] == []


def test_login_rejects_wrong_password():
    with TestClient(app) as client:
        email = f"wrong-password-{uuid.uuid4().hex}@example.com"
        client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        response = client.post(
            "/auth/login",
            json={"email": email, "password": "incorrect"},
        )
        assert response.status_code == 401


def test_duplicate_registration_is_conflict():
    with TestClient(app) as client:
        email = f"duplicate-{uuid.uuid4().hex}@example.com"
        first = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        second = client.post(
            "/auth/register",
            json={"email": email, "password": "project123"},
        )
        assert first.status_code == 200
        assert second.status_code == 409


def test_invalid_email_and_invalid_profile_are_rejected():
    with TestClient(app) as client:
        assert client.post(
            "/auth/register",
            json={"email": "not-an-email", "password": "project123"},
        ).status_code == 422
        assert client.post(
            "/auth/register",
            json={"email": "user@@example.com", "password": "project123"},
        ).status_code == 422
        assert client.post(
            "/auth/register",
            json={"email": "user@example..com", "password": "project123"},
        ).status_code == 422
        _, token = register(client)
        response = client.put(
            "/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "user_id": "ignored",
                "skills": [],
                "hours_per_week": 300,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": [],
            },
        )
        assert response.status_code == 422


def test_session_remains_valid_across_app_restart():
    with TestClient(app) as first_client:
        _, token = register(first_client)

    with TestClient(app) as second_client:
        response = second_client.get(
            "/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200


def test_discover_persists_run_trace_and_user_owned_ideas(monkeypatch):
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post("/discover", headers=headers, json={})
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "running"

        run = client.get(f"/runs/{body['run_id']}", headers=headers)
        assert run.status_code == 200
        assert run.json()["status"] == "completed"
        ideas = run.json()["result"]["ideas"]
        assert len(ideas) == 3
        assert all(item["verdict"]["verdict"] == "INSUFFICIENT_EVIDENCE" for item in ideas)
        assert client.get(f"/runs/{body['run_id']}/trace", headers=headers).json()
        traces = client.get(f"/runs/{body['run_id']}/trace", headers=headers).json()
        step_ids = [record["step_id"] for record in traces]
        assert step_ids == sorted(set(step_ids))
        assert traces[0]["parent_step"] == 0
        assert all(
            record["parent_step"] == previous["step_id"]
            for previous, record in zip(traces, traces[1:])
        )
        assert "data:" in client.get(f"/runs/{body['run_id']}/events", headers=headers).text

        saved_ideas = client.get("/ideas", headers=headers).json()["ideas"]
        assert len(saved_ideas) == 3
        assert client.get(f"/ideas/{saved_ideas[0]['id']}/versions", headers=headers).json()["versions"]

        def unexpected_evidence_lookup(*_args, **_kwargs):
            raise AssertionError("Replay must use evidence recorded in the source run")

        monkeypatch.setattr(
            gateway_main,
            "_evidence_for",
            unexpected_evidence_lookup,
        )
        replay = client.post(f"/runs/{body['run_id']}/replay", headers=headers)
        assert replay.status_code == 202
        replay_result = client.get(f"/runs/{replay.json()['run_id']}", headers=headers).json()
        assert replay_result["status"] == "completed"
        original_results = [item["verdict"] for item in ideas]
        replay_results = [item["verdict"] for item in replay_result["result"]["results"]]
        assert [item["verdict"] for item in replay_results] == [
            item["verdict"] for item in original_results
        ]
        assert [item["scores"] for item in replay_results] == [
            item["scores"] for item in original_results
        ]
        assert client.get(f"/runs/{replay.json()['run_id']}/trace", headers=headers).json()


def test_profile_change_changes_idea_feasibility():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}

        for hours_per_week in (5, 10):
            profile = client.get("/profile", headers=headers).json()
            profile["hours_per_week"] = hours_per_week
            profile["weeks_available"] = 10
            profile["team_size"] = 1
            assert client.put("/profile", headers=headers, json=profile).status_code == 200

            started = client.post(
                "/validate",
                headers=headers,
                json={
                    "idea": {
                        "title": "Campus planner",
                        "description": "A planner for coordinating student project work.",
                        "estimated_hours": 100,
                    }
                },
            )
            assert started.status_code == 202
            run = client.get(
                f"/runs/{started.json()['run_id']}",
                headers=headers,
            ).json()
            feasibility = next(
                score
                for score in run["result"]["scores"]
                if score["dimension"] == "feasibility"
            )
            if hours_per_week == 5:
                assert feasibility["score"] == 2.5
            else:
                assert feasibility["score"] == 5.0


def test_fallback_and_verdict_feasibility_use_team_capacity(monkeypatch):
    monkeypatch.setattr(gateway_main, "validate_service_configuration", lambda: False)
    idea = {"id": "team-project", "estimated_hours": 100}
    profile = {
        "hours_per_week": 10,
        "weeks_available": 10,
        "team_size": 2,
    }

    scores = gateway_main._score_idea(idea, profile, [])
    evaluation = gateway_main._evaluation_input(
        idea,
        profile,
        [],
        scores,
        "run-team",
    )
    feasibility = next(score for score in scores if score["dimension"] == "feasibility")

    assert feasibility["features"]["available_hours"] == 200
    assert feasibility["score"] == 5.0
    assert evaluation["available_hours"] == 200


def test_fallback_feasibility_is_unknown_without_team_size(monkeypatch):
    monkeypatch.setattr(gateway_main, "validate_service_configuration", lambda: False)
    idea = {"id": "unknown-team", "estimated_hours": 100}
    profile = {"hours_per_week": 10, "weeks_available": 10}

    scores = gateway_main._score_idea(idea, profile, [])
    evaluation = gateway_main._evaluation_input(
        idea,
        profile,
        [],
        scores,
        "run-unknown-team",
    )
    feasibility = next(score for score in scores if score["dimension"] == "feasibility")

    assert feasibility["score"] == 2.5
    assert feasibility["confidence"] == 0.15
    assert feasibility["features"]["available_hours"] is None
    assert evaluation["available_hours"] is None


def test_missing_capacity_stays_unknown_instead_of_using_profile_defaults():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        started = client.post(
            "/validate",
            headers=headers,
            json={
                "idea": {
                    "title": "Campus planner",
                    "description": "A planner for coordinating student project work.",
                    "estimated_hours": 60,
                }
            },
        )
        assert started.status_code == 202
        run = client.get(
            f"/runs/{started.json()['run_id']}",
            headers=headers,
        ).json()

    assert run["status"] == "completed"
    assert run["result"]["gates"]["feasibility"] == "unknown"
    assert run["result"]["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert "Provide both a build-hour estimate" in run["result"]["gate_reasons"]["feasibility"]


def test_prometheus_metrics_preserve_authenticated_json_metrics():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        client.post("/discover", headers=headers, json={})

        json_response = client.get("/metrics", headers=headers)
        prometheus_response = client.get("/metrics/prometheus", headers=headers)
        assert json_response.status_code == 200
        assert json_response.json()["runs_completed"] == 1
        assert prometheus_response.status_code == 200
        assert prometheus_response.headers["content-type"].startswith(
            "text/plain; version=0.0.4"
        )
        assert (
            "idea_generator_runs_completed 1"
            in prometheus_response.text
        )
        assert "# TYPE idea_generator_cache_hit_rate gauge" in prometheus_response.text
        assert client.get("/metrics/prometheus").status_code == 401


def test_run_and_idea_ownership_is_enforced():
    with TestClient(app) as client:
        _, token_a = register(client)
        _, token_b = register(client)
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}
        run = client.post("/discover", headers=headers_a, json={}).json()
        assert client.get(f"/runs/{run['run_id']}", headers=headers_b).status_code == 404


def test_validation_asks_for_estimated_hours_then_completes():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        started = client.post(
            "/validate",
            headers=headers,
            json={"idea": {"title": "Campus planner", "description": "A planner for student teams."}},
        )
        assert started.status_code == 202
        run_id = started.json()["run_id"]
        assert started.json()["status"] == "awaiting_answer"
        completed = client.post(
            f"/runs/{run_id}/answer",
            headers=headers,
            json={"answer": "120 hours"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "running"
        result = client.get(f"/runs/{run_id}", headers=headers).json()["result"]
        assert result["verdict"] == "INSUFFICIENT_EVIDENCE"


def test_expensive_discover_waits_for_approval_and_can_be_declined():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        started = client.post(
            "/discover",
            headers=headers,
            json={"deep_search": True, "budget_usd": 1.0},
        )
        assert started.json()["status"] == "awaiting_approval"
        assert started.json()["approval"]["token_ceiling"] == gateway_main.max_run_tokens
        assert started.json()["approval"]["page_ceiling"] == gateway_main.max_run_pages
        run_id = started.json()["run_id"]
        pending = client.get(f"/runs/{run_id}", headers=headers).json()
        assert pending["token_ceiling"] == gateway_main.max_run_tokens
        assert pending["page_ceiling"] == gateway_main.max_run_pages
        declined = client.post(
            f"/runs/{run_id}/approve",
            headers=headers,
            json={"decision": "decline"},
        )
        assert declined.json()["status"] == "declined"
        assert client.get(f"/runs/{run_id}", headers=headers).json()["status"] == "declined"


def test_expensive_discover_runs_only_after_approval():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        started = client.post(
            "/discover",
            headers=headers,
            json={"deep_search": True, "budget_usd": 0.1},
        )
        run_id = started.json()["run_id"]
        too_small = client.post(
            f"/runs/{run_id}/approve",
            headers=headers,
            json={"decision": "approve", "approved_budget_usd": 0.2},
        )
        assert too_small.status_code == 422
        approved = client.post(
            f"/runs/{run_id}/approve",
            headers=headers,
            json={"decision": "approve", "approved_budget_usd": 0.35},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "running"
        assert client.get(f"/runs/{run_id}", headers=headers).json()["status"] == "completed"


def test_approval_ceilings_are_configured_and_can_only_be_reduced(monkeypatch):
    monkeypatch.setattr(gateway_main, "max_run_tokens", 12000)
    monkeypatch.setattr(gateway_main, "max_run_pages", 30)
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        started = client.post(
            "/discover",
            headers=headers,
            json={
                "deep_search": True,
                "token_ceiling": 10000,
                "page_ceiling": 25,
            },
        )
        assert started.status_code == 202
        run_id = started.json()["run_id"]
        too_high = client.post(
            f"/runs/{run_id}/approve",
            headers=headers,
            json={
                "decision": "approve",
                "approved_token_ceiling": 10001,
                "approved_page_ceiling": 20,
            },
        )
        assert too_high.status_code == 422

        approved = client.post(
            f"/runs/{run_id}/approve",
            headers=headers,
            json={
                "decision": "approve",
                "approved_token_ceiling": 9000,
                "approved_page_ceiling": 20,
            },
        )
        assert approved.status_code == 200
        run = client.get(f"/runs/{run_id}", headers=headers).json()
        assert run["budget"]["token_ceiling"] == 9000
        assert run["budget"]["page_ceiling"] == 20


def test_run_ceilings_above_server_maximum_are_rejected(monkeypatch):
    monkeypatch.setattr(gateway_main, "max_run_tokens", 5000)
    monkeypatch.setattr(gateway_main, "max_run_pages", 15)
    with TestClient(app) as client:
        _, token = register(client)
        response = client.post(
            "/validate",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "idea": {"title": "Campus planner", "description": "A planner for student teams."},
                "token_ceiling": 5001,
            },
        )
        assert response.status_code == 422


def test_whatif_creates_a_second_version_and_compare_has_six_dimensions():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        first = client.post("/discover", headers=headers, json={}).json()
        first_run = client.get(f"/runs/{first['run_id']}", headers=headers).json()
        first_idea = first_run["result"]["ideas"][0]["idea"]
        whatif = client.post(
            f"/ideas/{first_idea['id']}/whatif",
            headers=headers,
            json={
                "idea_id": first_idea["id"],
                "dimension": "learning",
                "score": 4.5,
            },
        )
        assert whatif.status_code == 200
        assert whatif.json()["version"] == 2
        versions = client.get(f"/ideas/{first_idea['id']}/versions", headers=headers)
        assert [item["version"] for item in versions.json()["versions"]] == [1, 2]

        second = client.post("/discover", headers=headers, json={}).json()
        second_run = client.get(f"/runs/{second['run_id']}", headers=headers).json()
        second_id = second_run["result"]["ideas"][0]["idea"]["id"]
        compare = client.get(
            f"/compare?first_id={first_idea['id']}&second_id={second_id}",
            headers=headers,
        )
        assert compare.status_code == 200
        assert len(compare.json()["dimensions"]) == 6


def test_challenge_without_verified_evidence_is_discarded():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        discover = client.post("/discover", headers=headers, json={}).json()
        run = client.get(f"/runs/{discover['run_id']}", headers=headers).json()
        idea_id = run["result"]["ideas"][0]["idea"]["id"]
        response = client.post(
            f"/ideas/{idea_id}/challenge",
            headers=headers,
            json={
                "idea_id": idea_id,
                "claim": "Students coordinate study groups",
                "dimension": "demand_pain",
                "evidence_ids": ["fixture_001#c0"],
            },
        )
        assert response.status_code == 200
        assert response.json()["status"] == "unsupported"
        assert response.json()["invalid_evidence_ids"] == ["fixture_001#c0"]


def test_public_critic_uses_stored_evidence_not_client_supplied_evidence():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        discover = client.post("/discover", headers=headers, json={}).json()
        run = client.get(f"/runs/{discover['run_id']}", headers=headers).json()
        idea_id = run["result"]["ideas"][0]["idea"]["id"]
        response = client.post(
            "/critic/check",
            headers=headers,
            json={
                "idea_id": idea_id,
                "claims": [{"text": "Students coordinate study groups", "evidence_ids": ["fixture_001#c0"]}],
                "evidence": [
                    {
                        "evidence_id": "fixture_001#c0",
                        "card_id": "fixture_001",
                        "quote": "Students coordinate study groups",
                        "source": "attacker-controlled",
                        "url": "https://example.com/fake",
                        "retrieved_at": "2026-01-01T00:00:00Z",
                        "verified": True,
                    }
                ],
            },
        )
        assert response.status_code == 200
        assert response.json()["results"][0]["supported"] is False


def test_whatif_result_is_traceable_to_its_own_run():
    with TestClient(app) as client:
        _, token = register(client)
        headers = {"Authorization": f"Bearer {token}"}
        discover = client.post("/discover", headers=headers, json={}).json()
        run = client.get(f"/runs/{discover['run_id']}", headers=headers).json()
        idea_id = run["result"]["ideas"][0]["idea"]["id"]
        result = client.post(
            f"/ideas/{idea_id}/whatif",
            headers=headers,
            json={"idea_id": idea_id, "dimension": "learning", "score": 4.5},
        ).json()
        assert result["run_id"] != discover["run_id"]
        whatif_run = client.get(f"/runs/{result['run_id']}", headers=headers).json()
        assert whatif_run["status"] == "completed"
        assert client.get(f"/runs/{result['run_id']}/trace", headers=headers).json()


def test_payload_limit_rejects_large_request(monkeypatch):
    monkeypatch.setattr(gateway_main, "max_payload_bytes", 32)
    with TestClient(app) as client:
        response = client.post(
            "/auth/register",
            json={"email": f"payload-{uuid.uuid4().hex}@example.com", "password": "project123"},
        )
        assert response.status_code == 413
    monkeypatch.setattr(gateway_main, "max_payload_bytes", 1048576)


def test_production_startup_requires_database(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        gateway_main.validate_startup_environment()
    except RuntimeError as exc:
        assert "DATABASE_URL is required" in str(exc)
    else:
        raise AssertionError("Production startup should reject a missing DATABASE_URL")


def test_rate_limit_returns_retry_after(monkeypatch):
    monkeypatch.setattr(gateway_main, "rate_limit", 1)
    gateway_main.request_windows.clear()
    with TestClient(app) as client:
        first = client.post(
            "/auth/register",
            json={"email": f"rate-{uuid.uuid4().hex}@example.com", "password": "project123"},
        )
        second = client.post(
            "/auth/login",
            json={"email": "unused@example.com", "password": "project123"},
        )
        assert first.status_code == 200
        assert second.status_code == 429
        assert second.headers["Retry-After"]
    monkeypatch.setattr(gateway_main, "rate_limit", 120)
    gateway_main.request_windows.clear()
