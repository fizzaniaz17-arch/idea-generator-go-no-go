from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any


TERMINAL_STATUSES = {"completed", "failed", "awaiting_answer", "awaiting_approval"}
EXPECTED_DIMENSIONS = {
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
}


def request_json(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    token: str | None = None,
) -> Any:
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"{method} {path} returned HTTP {error.code}: {details}"
        ) from error
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"{method} {path} failed: {error}") from error

    return result


def request_object(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    result = request_json(
        base_url,
        path,
        method=method,
        body=body,
        token=token,
    )
    if not isinstance(result, dict):
        raise RuntimeError(f"{method} {path} returned a non-object JSON response")
    return result


def wait_for_run(
    base_url: str,
    run_id: str,
    token: str,
    *,
    timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = request_object(
            base_url,
            f"/runs/{run_id}",
            token=token,
        )
        status = run.get("status")
        if status in TERMINAL_STATUSES:
            if status != "completed":
                raise RuntimeError(f"Run {run_id} ended with status {status}")
            return run
        time.sleep(1)
    raise TimeoutError(f"Run {run_id} did not complete within {timeout:g} seconds")


def _validate_result(run: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    result = run.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("Completed run has no result object")
    scores = result.get("scores")
    verdict = result.get("verdict")
    if not isinstance(scores, list) or len(scores) != len(EXPECTED_DIMENSIONS):
        raise RuntimeError("Validate result must contain six dimension scores")
    if not all(isinstance(score, dict) for score in scores):
        raise RuntimeError("Validate result contains an invalid dimension score")
    if {score.get("dimension") for score in scores} != EXPECTED_DIMENSIONS:
        raise RuntimeError("Validate result does not contain all six dimensions")
    if isinstance(verdict, dict):
        verdict = verdict.get("verdict")
    if not isinstance(verdict, str):
        raise RuntimeError("Validate result is missing its deterministic verdict")
    return scores, verdict


def run_smoke(base_url: str, *, timeout: float) -> None:
    email = f"compose-smoke-{uuid.uuid4().hex}@example.invalid"
    registration = request_object(
        base_url,
        "/auth/register",
        method="POST",
        body={"email": email, "password": uuid.uuid4().hex},
    )
    token = registration.get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Registration response did not contain an auth token")

    profile = request_object(base_url, "/profile", token=token)
    profile.update(
        {
            "goal": "course_project",
            "hours_per_week": 8,
            "weeks_available": 10,
            "team_size": 2,
            "interests": ["education"],
            "learning_priorities": ["API design", "automated testing"],
        }
    )
    request_object(
        base_url,
        "/profile",
        method="PUT",
        body=profile,
        token=token,
    )
    print("Profile: saved")

    discover = request_object(
        base_url,
        "/discover",
        method="POST",
        body={"niche": "education", "budget_usd": 1.0},
        token=token,
    )
    discover_run = wait_for_run(
        base_url,
        str(discover["run_id"]),
        token,
        timeout=timeout,
    )
    discovered_ideas = discover_run.get("result", {}).get("ideas")
    if not isinstance(discovered_ideas, list) or not discovered_ideas:
        raise RuntimeError("Discover completed without returning any ideas")
    print(f"Discover: completed with {len(discovered_ideas)} idea(s)")

    validate_payload = {
        "idea": {
            "title": "Campus project handoff planner",
            "description": (
                "A small tool that helps student teams assign tasks after meetings."
            ),
            "estimated_hours": 60,
            "niche_tags": ["education"],
        },
        "budget_usd": 1.0,
    }
    validate_runs: list[tuple[str, dict[str, Any]]] = []
    for _ in range(2):
        started = request_object(
            base_url,
            "/validate",
            method="POST",
            body=validate_payload,
            token=token,
        )
        run_id = started.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            raise RuntimeError("Validate start response did not contain a run ID")
        validate_runs.append(
            (
                run_id,
                wait_for_run(
                    base_url,
                    run_id,
                    token,
                    timeout=timeout,
                ),
            )
        )

    first_scores, first_verdict = _validate_result(validate_runs[0][1])
    second_scores, second_verdict = _validate_result(validate_runs[1][1])
    if first_scores != second_scores or first_verdict != second_verdict:
        raise RuntimeError("Repeated Validate inputs produced different scoring results")
    print(f"Validate: six scores and verdict {first_verdict} are deterministic")

    trace = request_json(
        base_url,
        f"/runs/{validate_runs[0][0]}/trace",
        token=token,
    )
    if not isinstance(trace, list) or not trace:
        raise RuntimeError("Validate run did not expose a trace")
    print("Trace: available")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smoke-test Compose registration, profile, Discover, and Validate."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=180.0)
    arguments = parser.parse_args()
    if arguments.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        run_smoke(arguments.base_url, timeout=arguments.timeout)
    except (RuntimeError, TimeoutError, KeyError) as error:
        print(f"Compose smoke failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
