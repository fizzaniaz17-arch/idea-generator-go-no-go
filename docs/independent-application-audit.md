# Independent Application Audit

Audit date: 2026-12-04

> Status update (2026-12-06): Official QLoRA training and held-out evaluation
> are now complete; the adapter exists but is not integrated into the running
> application. Other audit observations remain tied to the audit date below.

Base commit: `f99c94273fd34443624b4c542287bb229a483225`

Branch: `audit/application-readiness`

Audit worktree: `D:\SCD\SCD Project\idea-generator-audit`

## A. Project architecture

The application is a FastAPI microservice system with a browser gateway. Deployable services are `gateway`, `kb`, `niche`, `ideation`, `scorer`, `verdict`, `critic`, `tools`, `orchestrator`, and `agentops`, backed by PostgreSQL and Redis. The gateway owns authentication/profile state and the user run workflow. The deterministic verdict engine owns the final GO/PIVOT/NO-GO/INSUFFICIENT_EVIDENCE decision. The scorer service is a rule-based service (`heuristic-scorer@v1`), not Member 1's fine-tuned model.

The public workflow is profile and idea submission, Discover or Validate, evidence retrieval, six-dimension scoring, deterministic verdict calculation, challenge/what-if, history, and comparison.

## B. Assignment compliance

| Requirement | Implementation location | Status | Evidence | Missing work |
|---|---|---|---|---|
| Gateway, authentication, profile, UI | `services/gateway/src/main.py`, `index.html`, `common/storage.py` | Complete and verified | 205 Python tests and 9 browser tests pass | Live multi-service authentication smoke test |
| Discover and Validate workflows | `services/gateway/src/main.py` | Implemented but not verified end-to-end | State-machine tests pass | Live KB/scorer/orchestrator integration |
| All six v3 dimensions | `services/scorer/src/main.py`, `common/schemas.py` | Complete and verified | Focused scorer and verdict tests pass | Fine-tuned scorer adapter result evidence |
| Deterministic verdict | `services/verdict/src/engine.py` | Complete and verified | Verdict suite passes | No outstanding code blocker |
| Evidence and provenance | Upstream/KB schemas and evidence models | Implemented but not verified | Schema/test coverage | Live evidence-link and source-resolution smoke test |
| Challenge and what-if | Gateway and verdict paths | Complete and verified | Focused tests and browser tests pass | Live model-backed evidence challenge |
| History and version comparison | Gateway routes/UI | Complete and verified | Browser tests pass | None |
| AgenticOps replay/budgets | `services/agentops`, gateway traces | Partially implemented | Replay tests pass | Live end-to-end trace/replay evidence |
| Prometheus metrics | Gateway/agentops | Implemented but not verified | Unit checks | Live metrics scrape/dashboard |
| Docker Compose | `docker-compose.yml` | Complete and verified for configuration | Docker Compose config passes | Local daemon/service smoke test |
| Kubernetes platform | `k8s/` | Implemented but not verified locally | Kubernetes manifests exist | Cluster rollout, rollback, HPA, and NetworkPolicy evidence |
| CI/CD | `.github/workflows/`, Jenkins files | Implemented but not verified | Workflow configuration exists | Green delivery run and deliberately captured blocked run |
| Fine-tuned scorer | Member 1 owns | Blocked by another agent's work | Dataset and PR handoff exist | Human-reviewed test set, training run, adapter, and official evaluation |
| Submission screenshots/report | `docs/`, repository evidence folders | Partially implemented | Existing evidence files | Final integrated demo screenshots/report |

## C. Scorer integration

All six dimensions use compatible names in the public schemas: `demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, and `learning`. The verdict engine requires exactly one score for each dimension and validates the 0–5 range. The verdict remains plain code rather than model-produced logic.

The local fallback capacity calculation was inconsistent: it ignored team size. It now requires `hours_per_week`, `weeks_available`, and `team_size` before it can report capacity. If capacity or estimate is missing, feasibility is unknown rather than guessed.

The UI now displays each dimension's `reason` alongside score and confidence.

Remaining model integration requirements:

- Member 1 must connect only through the existing scorer HTTP interface.
- Expected base model and adapter format remain Member 1-owned fine-tuning decisions.
- The service must continue to accept a rubric version, idea/profile context, evidence IDs, and return strict per-dimension score/confidence/reason/evidence/rubric/model fields.
- Invalid JSON, unknown evidence IDs, missing dimensions, out-of-range scores, and malformed reason/evidence structures must remain non-successful or abstained results.
- Existing rule-based and hosted fallbacks must stay visible in traces and must not be reported as fine-tuned results.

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

- High: live Compose integration should be exercised with running containers and PostgreSQL/Redis.
- High: live upstream failure/retry/timeout behavior needs end-to-end evidence.
- Medium: Kubernetes deployment and network-policy behavior remains unverified locally.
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

The gateway can call `SCORER_URL` through `POST /score` when service configuration is present. It otherwise uses the deterministic local scorer. The final verdict is always produced by the verdict service.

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

No Docker daemon smoke test was run. Docker Compose configuration was the only deployment check completed.

## H. Prioritized issues

### Critical

- None confirmed in the independently audited application code.

### High

- Live end-to-end integration remains unverified.
- The official QLoRA adapter now exists and is documented in
  [`submission-evidence-2026-12-06.md`](submission-evidence-2026-12-06.md);
  application-level integration and live end-to-end validation remain unverified.
- Kubernetes/runtime platform evidence remains unavailable.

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

The project is not final submission-ready until Member 1 completes live model integration/evaluation and the team completes live Compose/Kubernetes/demo evidence. Official QLoRA training and held-out evaluation evidence now exist; the adapter is not yet integrated into the application and must not be described as deployed.
