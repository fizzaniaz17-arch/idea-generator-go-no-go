# Member 1 Roadmap

**Repository:** https://github.com/fizzaniaz17-arch/idea-generator-go-no-go  
**Member:** Member 1  
**Primary modules:** M1, M2, M3, M11, M12, application UI and tests

This roadmap describes the ordered work for Member 1. Member 2 owns data, RAG, model scoring, AgenticOps infrastructure and platform delivery. Member 1 must not implement those modules directly.

## Current status — 2026-12-04

The Member 1 gateway, profile, browser UI, verdict, challenge/what-if, server-side sign-out and local trace/replay paths are implemented. The current branch has passing Python, Ruff and browser UI checks. Acceptance tests verify that sign-out revokes the bearer token, profile changes affect feasibility, and replay uses recorded evidence and scores without retrieving evidence again.

The following work is still open before Member 1 can be signed off end-to-end:

- Integrate Discover/Validate with Member 2's real retrieval, scorer and AgenticOps services. The current gateway uses synthetic fixture cards and deterministic local scores; the `kb`, `scorer` and `agentops` services are not called by the gateway.
- Complete the orchestrator's real parallel scoring, retries/backoff, upstream timeouts, three-round skeptic flow and externally stored traces after those service contracts are agreed.
- Run the full Compose stack and PostgreSQL/Redis integration checks. Docker Compose configuration validates, but the local Docker engine is unavailable in this environment.
- Capture the required screenshots and reproducible integrated demo; update and sign the contribution record jointly.
- Obtain Member 2's PR review and approval before merging.

### Member 2 handoff needed

Please request the following from Member 2 before implementing the integrated workflow:

1. Confirm the deployable URLs and request/response contracts for `POST /search`, `POST /score` (including all six dimensions), and the AgenticOps trace endpoint.
2. Provide source-verification and failure semantics for empty results, timeouts, retries and prompt-injection flags.
3. Make the current Compose services available with their seed data/model artifacts and confirm the expected end-to-end demo scenario.

Do not share credentials in source control; provide local-only environment variable names and setup instructions.

## Working rules

1. Create one GitHub issue for every roadmap task.
2. Create a short-lived branch from `main` for that issue.
3. Use conventional commits.
4. Open a pull request and request review from Member 2.
5. Do not merge until tests pass and Member 2 approves.
6. Record every AI-assisted change in `docs/AI-usage-log.md`.
7. Add tests for behavior before or alongside implementation.
8. Stop and create a follow-up issue when a dependency belongs to Member 2.

## Branch convention

```text
member1/gateway-auth-profile
member1/gateway-api-validation
member1/orchestrator-discover
member1/orchestrator-validate
member1/verdict-gates
member1/verdict-sensitivity
member1/what-if-challenge
member1/history-comparison
member1/ui-component-tests
```

## Commit convention

```text
feat(gateway): add registration endpoint
feat(profile): add profile update route
feat(orchestrator): add validate state machine
feat(verdict): add evidence gate
fix(verdict): handle boundary threshold
test(ui): cover insufficient evidence card
docs(member1): update implementation evidence
```

## Phase 1 — Repository and vertical-slice baseline

**Goal:** establish a stable thin version that other modules can integrate with.

### Tasks

- [ ] Confirm Python 3.12 environment in local setup and Docker.
- [ ] Replace SQLite placeholder behavior where PostgreSQL is the target.
- [ ] Split gateway route handlers into routes, services, and repositories.
- [ ] Add one shared Pydantic schema file for public API contracts.
- [ ] Add health and readiness behavior for M1 and M11.
- [ ] Add a gateway startup check for required environment values.
- [ ] Add local run instructions to the README.
- [ ] Create baseline API and verdict unit tests.

**Exit criteria**

- Gateway starts on Docker and exposes `/health` and `/ready`.
- Verdict service starts independently.
- Existing tests pass.
- No service contains a secret or hard-coded localhost URL.

**Suggested issues**

- `M1-01 Gateway project structure`
- `M1-02 Shared API schemas`
- `M1-03 Health and readiness endpoints`
- `M11-01 Verdict service baseline`

## Phase 2 — Authentication and profile

**Goal:** complete U1.

### Tasks

- [ ] Add secure password hashing; never store plain passwords.
- [ ] Implement `POST /auth/register`.
- [ ] Implement `POST /auth/login`.
- [ ] Return and validate bearer tokens.
- [ ] Implement `GET /profile`.
- [ ] Implement `PUT /profile`.
- [ ] Add PostgreSQL migrations for users and profiles.
- [ ] Store and update skills, hours, weeks, team size, compute, goal and interests.
- [ ] Add Redis cache entries keyed by profile and rubric versions.
- [ ] Show cache-hit status in a trace or metrics field.
- [ ] Add profile validation and duplicate-email handling.
- [ ] Add gateway rate limiting and payload-size limits.
- [ ] Create profile repository, service and route tests.

**Profile API contract**

```json
{
  "user_id": "u_12",
  "skills": ["python", "react"],
  "hours_per_week": 10,
  "weeks_available": 12,
  "team_size": 2,
  "compute": "laptop",
  "goal": "startup",
  "interests": ["education"]
}
```

**Exit criteria**

- Registration and login pass component tests.
- Profile is persisted and editable.
- A changed profile is available to discovery and validation runs.
- Profile changes invalidate the relevant cached verdict.

**Suggested issues**

- `M1-04 Registration and login`
- `M2-01 Database migrations`
- `M2-02 Profile repository and service`
- `M2-03 Redis versioned cache`

## Phase 3 — Public run APIs and live activity

**Goal:** complete run control and U3/U4.

### Tasks

- [ ] Implement `POST /discover`.
- [ ] Implement `POST /validate`.
- [ ] Return a run ID from both workflow entry points.
- [ ] Implement `GET /runs/{id}`.
- [ ] Implement `GET /runs/{id}/events`.
- [ ] Add SSE live progress; WebSocket is optional.
- [ ] Implement `POST /runs/{id}/answer`.
- [ ] Implement `POST /runs/{id}/approve`.
- [ ] Add approval state to the run before an expensive Member 2 operation.
- [ ] Include estimated cost, token ceiling and page ceiling in approval prompts.
- [ ] Stop new work if the run exceeds its configured budget.
- [ ] Record run and step traces through M13's API contract.
- [ ] Expose no unvalidated upstream response directly to the UI.

**Exit criteria**

- A submitted run produces a unique ID.
- Live events show agent, tool, progress and cost fields.
- Declined approval prevents the expensive step.
- Run status and traces remain available after completion.

**Suggested issues**

- `M1-05 Run entry endpoints`
- `M3-01 Discover run state`
- `M3-02 Validate run state`
- `M3-03 Approval and budget handling`

## Phase 4 — Orchestrator state machines

**Goal:** complete M3 behavior.

### Discover states

```text
INTAKE -> PROFILE_LOOKUP -> NICHE_SEARCH -> IDEA_DRAFTING
       -> SKEPTIC_ROUNDS -> CRITIC_CHECK -> VALIDATE_SURVIVORS -> RESULT
```

### Validate states

```text
INTAKE -> CLARIFY -> RETRIEVE_EVIDENCE -> PARALLEL_SCORING
       -> VERDICT -> CHALLENGE_OPTION -> SENSITIVITY -> CARD
```

### Tasks

- [ ] Define explicit states and allowed transitions.
- [ ] Execute the four scorer groups in parallel: Demand/Pain, Competition/Differentiation, Feasibility, and Risk/Learning.
- [ ] Clarify only fields that can change a gate or verdict.
- [ ] Add retries with exponential backoff.
- [ ] Add timeouts for every upstream call.
- [ ] Limit debate to three rounds.
- [ ] Re-run only changed steps after what-if updates.
- [ ] Replay stored run tool results from trace records.
- [ ] Stop on approval, timeout, budget or empty-evidence conditions.
- [ ] Add tests for retry, timeout, empty source and poisoned source behavior.

**Exit criteria**

- Discover and Validate are deterministic state machines.
- Parallel validation requests do not block one another.
- Replayed runs do not call live scouts or models.
- Every state transition creates a trace record.

**Suggested issues**

- `M3-04 Discover state machine`
- `M3-05 Validate state machine`
- `M3-06 Retry timeout replay`
- `M3-07 Budget enforcement`

## Phase 5 — Deterministic verdict engine

**Goal:** complete M11 and U5/U6/U10.

### Tasks

- [ ] Implement profile goal weight presets.
- [ ] Implement the weighted 0–100 score.
- [ ] Implement evidence gate: 3 sources and 2 platforms.
- [ ] Implement feasibility gate using estimated hours and profile capacity.
- [ ] Implement risk gate with a named blocker.
- [ ] Implement duplicate gate with differentiation exception.
- [ ] Implement confidence formula.
- [ ] Implement GO, PIVOT, NO-GO and INSUFFICIENT EVIDENCE rules.
- [ ] Implement minimum floor checking on the first five dimensions.
- [ ] Name the weakest dimension for PIVOT.
- [ ] Return every applied weight and threshold in the verdict.
- [ ] Keep all verdict behavior in plain code rather than an LLM.
- [ ] Load weights and thresholds from versioned configuration.

**Starting weights**

| Goal | Demand | Compet. | Differ. | Feasibility | Risk | Learn |
|---|---:|---:|---:|---:|---:|---:|
| Startup | 25 | 20 | 20 | 15 | 15 | 5 |
| Portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| Course project | 10 | 10 | 15 | 35 | 10 | 20 |

**Worked example test**

Portfolio scores are `3.5, 2.0, 3.0, 4.0, 3.5, 4.5`. The weighted score must be `70.5`, verdict `GO`, and the Feasibility weight sensitivity must show a borderline flip.

**Exit criteria**

- All gates have pass/fail tests.
- Threshold edge tests cover exact boundaries.
- Confidence below `0.5` returns INSUFFICIENT EVIDENCE.
- Identical inputs produce identical verdicts.
- Verdict JSON matches the documented schema.

**Suggested issues**

- `M11-02 Goal weights`
- `M11-03 Hard gates`
- `M11-04 Threshold and confidence`
- `M11-05 Worked example and edge tests`

## Phase 6 — Sensitivity, what-if and challenge

**Goal:** complete U7/U8.

### Tasks

- [ ] Test each weight at ±20 percent.
- [ ] Redistribute the weight difference proportionally among the other weights.
- [ ] Test each least-confident score at ±1.
- [ ] Mark verdict `BORDERLINE` if any run changes it.
- [ ] Record the smallest change that produces GO.
- [ ] Implement `POST /whatif`.
- [ ] Create version 2 after applying a what-if change.
- [ ] Re-run only affected scoring and verdict steps.
- [ ] Implement claim challenge behavior.
- [ ] Discard unsupported objections.
- [ ] Lower accepted matching score by at most 0.5 and confidence by 0.1.
- [ ] Defend or remove challenged claims using evidence IDs.

**Exit criteria**

- The worked example competition change produces stable GO.
- Challenge updates only accepted evidence-backed claims.
- What-if persists a new idea version.
- Unsupported challenge claims remain unchanged.

**Suggested issues**

- `M11-06 Sensitivity`
- `M11-07 What-if version`
- `M12-01 Challenge and claim check`

## Phase 7 — History, comparison and UI

**Goal:** complete U2, U6, U9 and U10 in the interface.

### Tasks

- [ ] Implement idea list and idea detail views.
- [ ] Implement `GET /ideas/{id}/versions`.
- [ ] Implement `GET /compare`.
- [ ] Add two-idea six-dimension comparison.
- [ ] Add discover ranked-result cards.
- [ ] Add verdict card with gates, scores, evidence, weights and confidence.
- [ ] Add stability and what-would-make-GO panels.
- [ ] Add challenge controls.
- [ ] Add INSUFFICIENT EVIDENCE state with missing evidence explanation.
- [ ] Add live-run progress and spend display.
- [ ] Add approval prompt and answer controls.
- [ ] Add API address runtime configuration.
- [ ] Add empty, loading, timeout and error states.
- [ ] Add component tests for main interface behavior.

**Exit criteria**

- Profile, Discover, Validate, verdict, challenge and what-if work in the browser.
- One profile is demonstrably different from another for the same idea.
- Two ideas can be compared across all six dimensions.
- Component tests cover main screens and API failures.

**Suggested issues**

- `M1-06 Profile UI`
- `M1-07 Discover UI`
- `M1-08 Verdict card`
- `M1-09 Challenge and what-if UI`
- `M1-10 History and comparison UI`

## Phase 8 — Integration hardening and evidence

**Goal:** make Member 1 deliverables demonstrable and submission-ready.

### Tasks

- [ ] Run the complete local Compose stack with Member 2 integration.
- [ ] Test authentication, profile, Discover and Validate flows.
- [ ] Test tool timeout and empty-source behavior.
- [ ] Test invalid scorer JSON and fallback behavior.
- [ ] Test poisoned-page/injection defense.
- [ ] Verify every run has trace records.
- [ ] Verify replay produces the same verdict without live calls.
- [ ] Verify cache keys contain profile and rubric versions.
- [ ] Add Prometheus-compatible endpoint fields owned by the gateway.
- [ ] Add API integration tests.
- [ ] Capture screenshots and a reproducible demo script.
- [ ] Add at least three Member 1 design decision records.
- [ ] Update AI-usage and contribution records accurately.

**Exit criteria**

- All Member 1 user capabilities are demonstrated.
- No broad or silent failures remain.
- Tests pass on a clean environment.
- Docker Compose and gateway contracts are documented.
- Evidence is committed or linked from the submission report.

## Required task evidence

| Area | Evidence |
|---|---|
| Authentication | Registration, login and invalid-login screenshots |
| Profile | Before/after profile records and profile effect |
| Orchestrator | Run IDs, SSE events and trace JSON |
| Hard gates | Unit tests and one example of every gate |
| Verdict | Worked GO example and threshold edge tests |
| Confidence | Insufficient-evidence example |
| What-if | Version 1 and version 2 comparison |
| Challenge | Supported and unsupported claim examples |
| History | Two ideas and six-dimension comparison |
| Stability | Sensitivity run that flips a borderline verdict |
| Live UI | Profile, Discover, verdict, challenge and what-if screenshots |

## Pull request template

Every Member 1 PR should include:

```markdown
## Issue
Closes #<issue-number>

## Modules
M1 / M2 / M3 / M11 / M12

## Changes
- ...

## Tests
- [ ] Unit tests
- [ ] Component/API tests
- [ ] Integration test

## Evidence
- Screenshot or command output

## AI usage
- AI-generated sections:
- Changes made manually:
- Reason:
```

## Definition of done

A Member 1 task is done only when:

- [ ] It is linked to a GitHub issue.
- [ ] It is implemented on a focused branch.
- [ ] It has passing focused tests.
- [ ] It validates all input and output schemas.
- [ ] It leaves `/health` and `/ready` usable.
- [ ] It records required run/trace data.
- [ ] It contains no credentials or private data.
- [ ] A pull request is reviewed and approved by Member 2.
