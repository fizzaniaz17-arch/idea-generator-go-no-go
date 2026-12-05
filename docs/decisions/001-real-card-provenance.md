# Preserve real-card provenance

**Status:** Proposed; collection pending the Product Hunt credential.

**Context:** The retrieval fixtures are not a real snapshot dataset. The project
requires at least 1,500 real cards from at least three approved sources.

**Decision:** Collect cards from Hacker News, GitHub, and Product Hunt through
the tool fetch API. Keep each card's source, source ID, URL, and fetch timestamp;
deduplicate by URL (or normalized name when no URL exists). Do not count
evaluation fixtures toward the snapshot target.

**Evidence:** `jobs/ingestion/collect_snapshot.py` enforces three-source
coverage and the requested unique-card minimum. The snapshot has not yet been
collected because the local Product Hunt token is not configured.
