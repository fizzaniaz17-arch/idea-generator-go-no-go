# Independent Application Audit

Audit date: 2026-12-04

> Status update (2026-12-09): Official QLoRA training and held-out evaluation
> are complete. An opt-in scorer runtime now verifies the official training
> mode, pinned model revision, and adapter hash; the gateway forwards idea,
> profile, and verified evidence text. The adapter artifact is absent, so
> model inference remains unverified. An isolated full Compose smoke passed
> with the heuristic scorer after adding the missing `IDEATION_URL` to Compose
> and the Kubernetes ConfigMap. The active Kubernetes context differs from
> this repository's workload layout; its Metrics API is unavailable and its
> gateway HPA reports unknown CPU. No cluster resources were changed. Other
> audit observations remain tied to the audit date below.

Base commit: `f99c94273fd34443624b4c542287bb229a483225`

Branch: `audit/application-readiness`

Audit worktree: `D:\SCD\SCD Project\idea-generator-audit`

## A. Project architecture

The application is a FastAPI microservice system with a browser gateway. Deployable services are `gateway`, `kb`, `niche`, `ideation`, `scorer`, `verdict`, `critic`, `tools`, `orchestrator`, and `agentops`, backed by PostgreSQL and Redis. The gateway owns authentication/profile state and the user run workflow. The deterministic verdict engine owns the final GO/PIVOT/NO-GO/INSUFFICIENT_EVIDENCE decision. The scorer defaults to `heuristic-scorer@v1` and now supports an opt-in QLoRA runtime; no adapter artifact is present in this checkout.

The QLoRA backend rejects missing, provisional, or hash-mismatched artifacts
instead of silently falling back to the heuristic scorer. It is not configured
or live-tested here because the trained adapter files are not available.

The public workflow is profile and idea submission, Discover or Validate, evidence retrieval, six-dimension scoring, deterministic verdict calculation, challenge/what-if, history, and comparison.

## B. Assignment compliance

| Requirement | Implementation location | Status | Evidence | Missing work |
|---|---|---|---|---|
| Gateway, authentication, profile, UI | `services/gateway/src/main.py`, `index.html`, `common/storage.py` | Complete and verified | 205 Python tests and 9 browser tests pass | Live multi-service authentication smoke test |
| Discover and Validate workflows | `services/gateway/src/main.py` | Verified in isolated Compose smoke with heuristic scorer | Discover returned five ideas; repeated identical Validate runs returned the same scores and verdict | QLoRA-backed workflow and adapter citation/fallback behavior |
| All six v3 dimensions | `services/scorer/src/main.py`, `common/schemas.py` | Complete and verified | Focused scorer and verdict tests pass | Fine-tuned scorer adapter result evidence |
| Deterministic verdict | `services/verdict/src/engine.py` | Complete and verified | Verdict suite passes | No outstanding code blocker |
| Evidence and provenance | Upstream/KB schemas and evidence models | Implemented but not verified | Schema/test coverage | Live evidence-link and source-resolution smoke test |
| Challenge and what-if | Gateway and verdict paths | Complete and verified | Focused tests and browser tests pass | Live model-backed evidence challenge |
| History and version comparison | Gateway routes/UI | Complete and verified | Browser tests pass | None |
| AgenticOps replay/budgets | `services/agentops`, gateway traces | Partially implemented | Replay tests pass | Live end-to-end trace/replay evidence |
| Prometheus metrics | Gateway/agentops | Implemented but not verified | Unit checks | Live metrics scrape/dashboard |
| Docker Compose | `docker-compose.yml` | Full isolated smoke verified in heuristic mode | All 11 services healthy; readiness, Discover, and deterministic Validate checks passed | QLoRA-backed workflow; target-cluster verification is separate |
| Kubernetes platform | `k8s/` | Implemented but not verified locally | Kubernetes manifests exist | Cluster rollout, rollback, HPA, and NetworkPolicy evidence |
| CI/CD | `.github/workflows/`, Jenkins files | Implemented but not verified | Workflow configuration exists | Green delivery run and deliberately captured blocked run |
| Fine-tuned scorer | Scorer HTTP service and optional adapter runtime | Integration code added; model execution unverified | Training/evaluation documented; adapter validation tests pass | Official adapter artifact and live model-backed workflow |
| Submission screenshots/report | `docs/`, repository evidence folders | Partially implemented | Existing evidence files | Final integrated demo screenshots/report |

## C. Scorer integration

All six dimensions use compatible names in the public schemas: `demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, and `learning`. The verdict engine requires exactly one score for each dimension and validates the 0–5 range. The verdict remains plain code rather than model-produced logic.

The local fallback capacity calculation was inconsistent: it ignored team size. It now requires `hours_per_week`, `weeks_available`, and `team_size` before it can report capacity. If capacity or estimate is missing, feasibility is unknown rather than guessed.

The UI now displays each dimension's `reason` alongside score and confidence.

Remaining model integration requirements:

- Provide the official adapter and run configuration in the ignored local
  `models/` directory, then run scoring with the configured QLoRA backend.
- Verify model labels, evidence citations, explicit per-dimension fallbacks,
  and deterministic final verdicts through a live Discover/Validate workflow.
- Complete any required hosted-model comparison separately from local model
  evaluation; do not report the heuristic scorer as a fine-tuned result.

## D. Backend findings

Fixed:

- Gateway local feasibility now includes team size and matches the verdict feasibility input.
- Missing team size returns unknown capacity/feasibility instead of inventing capacity.
- Integrated Discover no longer assigns a hard-coded 180-hour estimate to ideas that do not provide one.

Backend strengths:

- Pydantic request/response schemas exist.
- Authentication and profile routes are covered.
- The gateway records run states and supports replay-oriented state.
- Upstream scorer calls validate and normalize service responses.
- The verdict engine checks exact dimension coverage and score bounds.

Remaining issues:

- High: live upstream failure/retry/timeout behavior needs end-to-end evidence.
- Medium: Kubernetes deployment and network-policy behavior remains unverified. The active context differs from repository manifests; its Metrics API is unavailable and gateway HPA CPU is unknown.
- Medium: Prometheus metrics need live scrape evidence.
- Low: roadmap status text predates later implementation and may overstate or understate current evidence.

## E. Frontend findings

Profile editing, Discover, Validate, result cards, challenge, what-if, history, comparison, loading, and error feedback are implemented. The browser suite passes.

Fixed:

- Per-dimension explanations are now rendered.

Remaining UI work:

- Capture final profile, Discover, verdict, insufficient-evidence, challenge, what-if, and comparison screenshots for the submission.
- Verify live model adapter status without conflating fallback/heuristic results with fine-tuned output.

## F. Model integration readiness

The gateway can call `SCORER_URL` through `POST /score` when service configuration is present. It otherwise uses the deterministic local scorer. The final verdict is always produced by the verdict service. The scorer now has an opt-in QLoRA runtime, but this checkout lacks the ignored adapter artifact and uses heuristic mode by default.

For Member 1, integration should preserve:

- Base model identifier and optional adapter path.
- Adapter format compatible with the selected model loader.
- Tokenizer matching the base model.
- A prompt containing profile/idea context and strict evidence-ID constraints.
- JSON output with all six dimensions.
- 0–5 scores, 0–1 confidence, reason, evidence IDs, rubric version, and model version.
- A device/memory setting suitable for the GPU host.
- Explicit fallback behavior and trace visibility.

Do not modify fine-tuning dataset/checkpoint/evidence files in this audit branch.

## G. Test results

Commands actually executed:

- `python -m pytest -q`: 205 passed, 1 deprecation warning.
- `ruff check .`: all checks passed.
- `npm test`: 9 browser/UI tests passed.
- Focused gateway/verdict suite: 52 passed.
- `docker compose --env-file .env.example config`: passed.

At the time of the original audit, no Docker daemon smoke test was run. A later
isolated full Compose smoke is recorded below.

Follow-up verification on 2026-12-09:

- `python -m pytest -q`: 286 passed, 1 existing deprecation warning.
- `python -m ruff check .`: passed.
- `npm test`: 9 UI tests passed.
- `docker compose --env-file .env.example config --quiet`: passed.
- Isolated full Compose smoke: all 11 services became healthy; all readiness
  endpoints returned 200; Discover returned five ideas; repeated identical
  Validate requests returned identical scores and verdict using the heuristic
  scorer. The smoke project's containers and volumes were cleaned up.
- `python -m pytest -q tests/test_platform_manifests.py`: 7 passed after
  adding a regression assertion for the Kubernetes `IDEATION_URL` setting.
- Read-only active-cluster diagnostics: the context is `idea-lab-p7`, whose
  workload layout differs from the repository manifests; `kubectl top` reports
  Metrics API unavailable, and the gateway HPA reports `<unknown>/70%` because
  `pods.metrics.k8s.io` cannot be fetched. No cluster mutations were made.
- Scorer Docker image built and imported in heuristic mode. This did not load
  or evaluate the QLoRA adapter.
- The frozen source-derived retrieval packet contains 19 approved queries and
  95 candidates. The user-approved labels were populated, strict annotation
  validation passed, and the final macro metrics are P@5 0.3895 and nDCG@5
  0.8951. `source-q007` has no relevant candidate in its retrieved top five.
  Evidence excerpts match the captured corpus snapshot; source pages were not
  independently revisited. The per-query analysis is in
  `eval/retrieval/source_derived/retrieval-error-analysis.md`. These results
  describe retrieval only, not overall go/no-go prediction quality.

## H. Prioritized issues

### Critical

- None confirmed in the independently audited application code.

### High

- Heuristic-mode end-to-end integration is verified locally; QLoRA-backed live
  inference remains unverified.
- The official QLoRA run is documented in
  [`submission-evidence-2026-12-06.md`](submission-evidence-2026-12-06.md);
  the model files are absent here, and application-level model inference
  remains unverified despite the new runtime integration code.
- Current target-cluster/runtime platform evidence remains unavailable.

### Medium

- Live metric scrape, AgenticOps replay, and budget behavior need evidence.
- Submission screenshots and final demo are incomplete.

### Low

- Historical roadmap status text is stale and should be reconciled with verified evidence.

## I. Changes made

Modified:

- `services/gateway/src/main.py`
- `services/gateway/src/index.html`
- `tests/test_gateway.py`
- `tests/ui/browser_ui.test.mjs`

Created:

- `docs/independent-application-audit.md`

No fine-tuning, dataset, checkpoint, or Member 1-owned training files were changed.

## J. Final readiness verdict

The application core is substantially ready: gateway, profile, state machines, six-dimension schemas, deterministic verdict, UI, and focused tests are implemented and passing. Independent application fixes for capacity consistency and per-dimension explanations are verified.

The project is not final submission-ready until the official adapter artifact
is available and exercised through the scorer, the intended Kubernetes target
is confirmed and verified, and the team completes current platform/demo
evidence. The local heuristic-mode Compose smoke is complete, but do not
describe the adapter as deployed until an integrated model-backed run is
captured.
