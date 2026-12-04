# Controlled Tool Layer

M5 is the only Member 2 service that makes outbound HTTP requests. Its `POST /fetch`
endpoint accepts a source (`hackernews` or `github`), an approved resource name and
its parameters. Destinations are built from fixed source-specific endpoint templates;
callers cannot select a host or arbitrary API path. It then enforces robots.txt
policy, per-host request spacing, response timeout and size limits, and a short
in-memory cache. Redirects are not followed. Fetched text is screened for common model-directed
instruction patterns. JSON responses are parsed and cleaned field-by-field so
screening does not break their structure; downstream agents must still treat all
fetched content as untrusted data.

Example request:

```json
{
  "source": "github",
  "resource": "search_repositories",
  "parameters": {"q": "language:python", "per_page": "10"}
}
```

Hacker News item:

```json
{
  "source": "hackernews",
  "resource": "item",
  "parameters": {"id": "123"}
}
```

The source/resource list is intentionally narrow. Add an operation only after
confirming its official API, terms and rate limits, then cover it with focused
tests. The service exposes `/health` and `/ready`. Upstream, resource-policy,
robots-policy and response-size failures return explicit non-success HTTP statuses.
