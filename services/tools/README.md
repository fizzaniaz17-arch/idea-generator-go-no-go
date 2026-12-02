# Controlled Tool Layer

M5 is the only Member 2 service that makes outbound HTTP requests. Its `POST /fetch`
endpoint accepts a source (`hackernews` or `github`) and URL, then enforces the
source-specific HTTPS host allow-list, robots.txt policy, per-host request spacing,
response timeout and size limit, and a short in-memory cache. Redirects are not
followed. Fetched text is screened for common model-directed instruction patterns;
downstream agents must still treat all fetched content as untrusted data.

Example request:

```json
{
  "source": "github",
  "url": "https://api.github.com/repos/octocat/Hello-World"
}
```

The initial allow-list is intentionally narrow. Add a source only after confirming
its official API, terms and rate limits, then cover it with focused tests. The
service exposes `/health` and `/ready`. Upstream, URL-policy, robots-policy and
response-size failures return explicit non-success HTTP statuses.
