# Scout Connectors

The Hacker News and GitHub scouts call only the M5 `/fetch` API through
`HTTPM5Client`; they do not make public-network requests directly.

```python
from services.scouts.src.connectors import GitHubScout, HackerNewsScout, HTTPM5Client

client = HTTPM5Client("http://tools:8000")
try:
    hn_batch = HackerNewsScout(client).collect(limit=20)
    github_batch = GitHubScout(client).collect("student project management", limit=20)
finally:
    client.close()
```

Each `ScoutResult` contains normalized `IdeaCard` records and any per-source or
per-item failures. A partial failure does not discard successful cards. Source
record IDs, source names, public URLs and M5 fetch timestamps are retained for
deduplication and evidence provenance. Collection limits are capped at 100.
