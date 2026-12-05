# AgenticOps

AgenticOps stores traces and run budgets in SQLite. It defaults to the shared
database path from `services.common.storage`; set `AGENTOPS_DB_PATH` to select
another database file. The Compose and Kubernetes deployments set this to
`/data/agentops.sqlite`, so mount persistent storage at `/data` to preserve
traces and budgets across container restarts.

## Traces and replay

`POST /trace` records a run event. Events are ordered by their durable trace ID;
`GET /runs/{run_id}/trace` returns those events, and
`GET /runs/{run_id}/replay` returns the same ordered inputs and outputs in
read-only replay form. Replay does not execute tools or repeat external side
effects.

Optional measurement fields are `cost_usd`, `cache_hit`, `retry_count`,
`fallback_used`, and `latency_ms`. `/metrics` aggregates only values actually
recorded; a metric with no observations is `null`, not a fabricated zero.
`/metrics/prometheus` exposes observed aggregates in Prometheus text format.
Score events may include `dimension` and `score`; `/drift` compares the latest
score window with the immediately preceding window for each rubric dimension.
It reports `insufficient_data` until both windows contain enough observations.

## Run budgets

Set a per-run ceiling with `PUT /runs/{run_id}/budget`. Before an agent makes a
billable call, reserve its estimated cost with
`POST /runs/{run_id}/budget/reservations`. Settle the reservation with actual
cost after the call, or release it if the call was not made. Reservations are
transactional, so concurrent callers cannot reserve the same remaining budget.
An estimate that would exceed the ceiling is rejected with HTTP 402. Actual
costs are recorded even if they exceed the estimate; the returned budget state
then reports `over_budget`.

The service records measurements supplied by callers; it does not invent costs,
cache hits, retries, or fallbacks. Callers must report the actual observed
values.
