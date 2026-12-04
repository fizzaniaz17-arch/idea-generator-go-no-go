from fastapi.testclient import TestClient

from services.tools.src import main
from services.tools.src.fetcher import FetchError, FetchResult


class StubFetcher:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def fetch(self, source, resource, parameters):
        if self.error:
            raise self.error
        return self.result

    def close(self):
        pass


def test_fetch_endpoint_returns_the_fetch_result(monkeypatch):
    monkeypatch.setattr(
        main,
        "fetcher",
        StubFetcher(
            result=FetchResult(
                source="github",
                url="https://api.github.com/search/repositories?q=example",
                status_code=200,
                content_type="application/json",
                text='{"ok": true}',
                cache_hit=False,
                fetched_at="2026-12-02T00:00:00+00:00",
            )
        ),
    )

    with TestClient(main.app) as client:
        response = client.post(
            "/fetch",
            json={
                "source": "github",
                "resource": "search_repositories",
                "parameters": {"q": "example"},
            },
        )

    assert response.status_code == 200
    assert response.json()["source"] == "github"
    assert response.json()["text"] == '{"ok": true}'


def test_fetch_endpoint_surfaces_fetch_policy_errors(monkeypatch):
    monkeypatch.setattr(
        main,
        "fetcher",
        StubFetcher(error=FetchError(422, "Unsupported resource for source")),
    )

    with TestClient(main.app) as client:
        response = client.post(
            "/fetch",
            json={"source": "github", "resource": "search_repositories"},
        )

    assert response.status_code == 422
    assert response.json()["detail"] == "Unsupported resource for source"
