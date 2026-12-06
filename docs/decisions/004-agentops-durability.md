# Persist AgenticOps observations and budgets

**Status:** Implemented, unit-tested, and locally verified across pod
replacement. Real-workload telemetry and team approval remain outstanding.

**Context:** In-memory traces disappear on restart and placeholder metrics can
misrepresent model, cache, retry, and fallback behavior.

**Decision:** Store trace events and per-run budget reservations in SQLite at
the configured persistent path. Replay returns events in durable storage order
without re-running external side effects. Record metrics only when callers
provide observed values; report missing observations as unknown. Compare score
windows per rubric dimension and report insufficient data instead of claiming
stability without coverage.

**Evidence:** Nine AgenticOps tests verify persistence across app restarts,
replay ordering, reservation/settlement behavior, observed metrics, and drift
reporting. In the local Kubernetes deployment, a tagged trace was written to
`/data/agentops.sqlite`, then replayed with the same trace ID after an
AgenticOps pod replacement; the 2 GiB PVC remained Bound. Real workload
telemetry remains to be verified.
