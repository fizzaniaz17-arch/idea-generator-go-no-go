# Preserve real-card provenance

**Status:** Implemented for the current snapshot; a fresh balanced live
collection remains pending Product Hunt access.

**Context:** The retrieval fixtures are not a real snapshot dataset. The project
requires at least 1,500 real cards from at least three approved sources.

**Decision:** Collect cards from Hacker News, GitHub, and Product Hunt through
the tool fetch API. Keep each card's source, source ID, URL, and fetch timestamp;
deduplicate by URL (or normalized name when no URL exists). Do not count
evaluation fixtures toward the snapshot target.

**Evidence:** `jobs/ingestion/collect_snapshot.py` enforces three-source
coverage and the requested unique-card minimum. The canonical snapshot contains
1,500 cards (1,302 Product Hunt, 100 GitHub, and 98 Hacker News), but is
imbalanced and does not demonstrate a fresh balanced collection. No Product
Hunt token was available in the 2026-12-06 checkout environment. The snapshot
and collection limitations are recorded in
[`validation-evidence.md`](../validation-evidence.md).
