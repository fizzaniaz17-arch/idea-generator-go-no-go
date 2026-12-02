import uuid

from fastapi.testclient import TestClient

from services.gateway.src.main import app


def test_health_and_ready():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").json()["status"] == "ready"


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
                "skills": ["python", "react"],
                "hours_per_week": 18,
                "weeks_available": 12,
                "team_size": 3,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["education"],
            },
        )
        assert profile.status_code == 200

        stored = client.get("/profile", headers=headers)
        assert stored.status_code == 200
        assert stored.json()["goal"] == "portfolio"
        assert stored.json()["team_size"] == 3

        logged_in = client.post(
            "/auth/login",
            json={"email": email, "password": "project123"},
        )
        assert logged_in.status_code == 200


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
