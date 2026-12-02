# Controlled Tool Layer

M5 is the only Member 2 service that makes outbound HTTP requests. Its `POST /fetch`
endpoint accepts a source (`hackernews` or `github`), a relative resource path and
query parameters. It constructs the destination from a source-specific HTTPS base
URL, so callers cannot choose a host. It then enforces robots.txt policy, per-host
request spacing, response timeout and size limits, and a short in-memory cache.
Redirects are not followed. Fetched text is screened for common model-directed
instruction patterns; downstream agents must still treat all fetched content as
untrusted data.

Example request:

```json
{
  "source": "github",
  "path": "repos/octocat/Hello-World"
}
```

GitHub API search query:

```json
{
  "source": "github",
  "path": "search/repositories",
  "query_params": {"q": "language:python", "per_page": "10"}
}
```

The source list is intentionally narrow. Add a source only after confirming its
official API, terms and rate limits, then cover it with focused tests. The service
exposes `/health` and `/ready`. Upstream, path-policy, robots-policy and
response-size failures return explicit non-success HTTP statuses.
