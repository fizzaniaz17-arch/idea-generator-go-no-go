# Scout Connectors

The Hacker News, GitHub, and Product Hunt scouts call only the M5 `/fetch` API through
`HTTPM5Client`; they do not make public-network requests directly.

```python
from services.scouts.src.connectors import (
    GitHubScout,
    HackerNewsScout,
    HTTPM5Client,
    ProductHuntScout,
)

client = HTTPM5Client("http://tools:8000")
try:
    hn_batch = HackerNewsScout(client).collect(limit=20)
    github_batch = GitHubScout(client).collect("student project management", limit=20)
    producthunt_batch = ProductHuntScout(client).collect(limit=20)
finally:
    client.close()
```

Each `ScoutResult` contains normalized `IdeaCard` records and any per-source or
per-item failures. A partial failure does not discard successful cards. Source
record IDs, source names, public URLs and M5 fetch timestamps are retained for
deduplication and evidence provenance. Collection batches are capped at 100.
Hacker News supports offsets into its top-stories list, GitHub repository search
uses page numbers, and Product Hunt uses cursors; pass a previous result's
`next_cursor` as `after` to fetch the following page. The M5 service requires
`PRODUCTHUNT_ACCESS_TOKEN` for Product Hunt API requests.

## Building the real-data snapshot

The collector requires a Product Hunt API token and a running M5 service. Set
the token in the PowerShell window where M5 will run (do not commit it or paste
it into project files), then start the service:

```powershell
$env:PRODUCTHUNT_ACCESS_TOKEN = "<your Product Hunt developer token>"
python -m uvicorn services.tools.src.main:app --host 127.0.0.1 --port 8020
```

In a second PowerShell window opened at the repository root, collect and
deduplicate at least 1,500 cards from Hacker News, GitHub and Product Hunt:

```powershell
python -m jobs.ingestion.collect_snapshot `
  --m5-url http://127.0.0.1:8020 `
  --target-cards 1500
```

The collector first allocates an approximately equal quota to each source, then
uses Product Hunt to fill the target or any shortfall from an exhausted source.
It checkpoints source offsets/pages and Product Hunt cursor progress in
`eval/cards.snapshot.checkpoint.json`. If collection is interrupted or
rate-limited, rerun with the same target and query plus `--resume` to continue
without refetching completed batches:

```powershell
python -m jobs.ingestion.collect_snapshot `
  --m5-url http://127.0.0.1:8020 `
  --target-cards 1500 `
  --resume
```

The collector paginates all three sources, uses the existing ingestion
deduplication, and writes `eval/cards.snapshot.json` only after it reaches the
target and confirms all three sources are represented. It refuses to overwrite
an existing snapshot unless `--overwrite` is supplied. API/network or source
exhaustion that prevents the target and three-source requirement from being met
stops collection instead of producing a success-shaped partial snapshot. The run
can take several minutes because outbound requests are spaced to respect source
policies.

Product Hunt rate-limit responses include a bounded `Retry-After` delay based on
the API's `X-Rate-Limit-Reset` header. The scout client waits and retries once
(up to 15 minutes); if Product Hunt is still rate-limiting the application, the
run stops without writing a partial snapshot. See the [Product Hunt rate-limit
documentation](https://api.producthunt.com/v2/docs/rate_limits/headers).
