# Controlled Tool Layer

M5 is the only Member 2 service that makes outbound HTTP requests. Its `POST /fetch`
endpoint accepts a source (`hackernews`, `github` or `producthunt`), an approved
resource name and its parameters. Destinations are built from fixed
source-specific endpoint templates;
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

Product Hunt posts use the official GraphQL API. To enable that source, configure
the bearer token as `PRODUCTHUNT_ACCESS_TOKEN` in the tools service. In
Kubernetes, the deployment reads it from the optional `producthunt-credentials`
Secret, key `access-token`, in the `idea-validator` namespace. Do not pass the
token in request parameters or commit it to source control. Product Hunt API
usage is non-commercial unless Product Hunt grants other permission; include
attribution in project materials using this data.

The snapshot collector defaults to `http://127.0.0.1:8000`. To reach the
in-cluster tools Service during local collection, run:

```powershell
kubectl port-forward -n idea-validator service/tools 8000:8000
```

Then run `python jobs\ingestion\collect_snapshot.py --target-cards 1500` from
the collector worktree. The tools process must have the token configured before
the collector requests Product Hunt data.

The source/resource list is intentionally narrow. Add an operation only after
confirming its official API, terms and rate limits, then cover it with focused
tests. The service exposes `/health` and `/ready`. Upstream, resource-policy,
robots-policy and response-size failures return explicit non-success HTTP statuses.
