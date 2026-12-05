# Card Ingestion

The ingestion job runs the Hacker News and GitHub scouts through an injected M5
tool client, validates their normalized cards, and merges them into
`eval/cards.snapshot.json` relative to the repository (not the process working
directory).

```python
from jobs.ingestion.ingest import run_ingestion
from services.scouts.src.connectors import HTTPM5Client

client = HTTPM5Client("http://tools:8000")
try:
    report = run_ingestion(client, "student project management")
finally:
    client.close()

print(report.cards_by_source)
print(report.failures)
```

Ingestion is repeatable: stable card IDs update existing records, duplicate URLs
are collapsed within a source, and records from separate sources remain separate
evidence. The snapshot is validated before replacement and written atomically.
Source and item errors are returned in the report without discarding successful
cards.
