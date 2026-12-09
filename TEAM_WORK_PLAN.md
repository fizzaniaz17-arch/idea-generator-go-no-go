# Two-Member Work Plan

This plan divides implementation work across two students while keeping one person aware of the complete system.

## Current status summary (2026-12-09 — updated on `feat/complete-gpu-qlora-and-gaps`)

- Remaining code gaps implemented and verified: M3 `services/orchestrator` state machine/retries/budget/replay; M7 monthly niche trends (`rising`/`flat`/`saturated`); M8 evidence-operative Skeptic; M10 retry-once + `HostedFallbackScorer`; M11 verdict calibration script + 24-row draft set (`human_reviewed: false`); M4/M13/M14 K8s `CronJob`/`Job` manifests and CI/Jenkins evaluation gates.
- Verified suite: **328 Python tests**, **9 UI tests**, **Ruff**, retrieval gates (`validate_review` 19/95, fixture `Recall@5=1.0`), and all **10 Docker image builds**.
- RTX 5060 QLoRA training and 3-way evaluation (`TinyLlama-1.1B` base vs QLoRA vs local Ollama `qwen2.5:7b`) completed and documented in `docs/submission-evidence-2026-12-09.md`; adapter staged gitignored in `models/adapter/`.
- Live QLoRA-backed Docker Compose smoke (`scripts/smoke_compose.py`), 6 Playwright UI screenshots (`docs/screenshots/`), and isolated `friend-k8s` Minikube verification (10/10 ready, Calico NetworkPolicy allow/deny, `metrics-server`/HPA CPU targets, evaluation Job, and gateway rollout/rollback in `docs/k8s-verification-evidence-2026-12-09.md`) all passed.
- Still pending for the team: reviewing/approving `eval/verdict-calibration-draft.jsonl`, GitHub PR/CI + Jenkins live runs, signing `docs/contributions.md`, and exporting the final ≤10-page PDF.

### Previous status snapshot (2026-12-09)

- Member 2 PRs [#34](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/34), [#36](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/36), [#38](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/38), [#40](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/40), and [#56](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/56) are merged. Fine-tuning safeguards and QLoRA evaluation updates are also merged through [#64](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/64), [#66](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/66), and [#67](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/67).
- Current local validation on 2026-12-09: 286 Python tests passed (one existing deprecation warning), Ruff passed, 9 UI tests passed, and the scorer Docker image built and imported in heuristic mode. A full isolated Compose smoke also passed: all 11 services became healthy, readiness endpoints returned 200, Discover returned five ideas, and repeated identical Validate requests returned the same scores and verdict using `heuristic-scorer@v1`. The post-fix platform-manifest suite passes (7 tests), and Compose configuration validation passes.
- The 1,500-card snapshot, six rubric definitions, 384-example synthetic scorer dataset, official QLoRA training run, and 78-row held-out comparison are documented. The adapter-serving code has now been added locally, but the ignored adapter artifact is not present in this checkout; model inference through the app is not verified.
- The frozen source-derived retrieval evaluation is complete: 19 approved queries, 95 human annotations, strict validation passed, macro P@5 0.3895, and macro nDCG@5 0.8951. `source-q007` has no relevant candidate in its retrieved top five. The raw scorer output and per-query diagnostic report are preserved under `eval/retrieval/source_derived/`. This evaluates the retrieval component, not real-user query quality or the overall go/no-go predictor. The older root-level 20-query/100-candidate packet remains a separate legacy file and is not authoritative.
- GitHub Actions has historical passing and failing PR checks. Current project-specific Kubernetes verification remains blocked: active context `idea-lab-p7` has a workload layout that differs from this repository's manifests, and its Metrics API is unavailable (`kubectl top` fails; gateway HPA reports unknown CPU). No cluster resources were changed. Current NetworkPolicy behavior, rollout/rollback, live Jenkins runs, final screenshots, and signed team contribution/review are not complete. Historical Kubernetes results are recorded in `docs/validation-evidence.md` and should not be presented as current checks.
- The report draft is `docs/submission-report.md`. Human review for the frozen retrieval set and local heuristic-mode Compose smoke are complete; the official adapter and current target-cluster verification remain outstanding. Obtain current platform/demo evidence and team sign-offs before removing the draft status.

The detailed checklists below are the original execution plan; use this dated
summary for current completion status and do not interpret an unchecked
historical item as proof that no implementation exists.

## Ownership summary

| Area | Member 1 | Member 2 | Shared verification |
|---|---|---|---|
| Web gateway and UI | Lead | Integration support | Component test |
| Authentication and profile | Lead | Cache integration support | Profile persistence test |
| Orchestrator | Lead | Agent and tool integration | State-machine test |
| Data ingestion and RAG | Data format support | Lead | Retrieval quality gate |
| Scouts and tool layer | Schema support | Lead | Timeout and sanitization tests |
| Scorers and fine-tuning | Rubric review | Lead | Human-evidence and model comparison |
| Verdict engine | Lead | Scoring integration | Edge and worked-example tests |
| Critic and guardrails | Lead | Prompt-injection test support | Challenge test |
| AgenticOps | Trace schema support | Lead | Replay and budget test |
| Docker and Kubernetes | Compose support | Lead | Smoke, rollout, rollback, and NetworkPolicy tests |
| CI/CD | Workflow support | Lead | Jenkins and GitHub Actions evidence |
| Report and screenshots | Lead | Lead | Joint sign-off |

## Member 1 task backlog

### Milestone 1 — Gateway and profile

- [x] Create M1 routes for register and login.
- [x] Add runtime API configuration.
- [x] Add input validation and rate limiting.
- [x] Create profile read and update routes.
- [x] Add profile persistence and migration support.
- [x] Add UI for login and profile.
- [x] Create gateway component tests.

### Milestone 2 — Orchestration and verdict

- [x] Create Discover and Validate state machines.
- [x] Add run status and SSE/WebSocket events.
- [x] Add approval and answer endpoints.
- [x] Implement profile weights and thresholds.
- [x] Implement all hard gates.
- [x] Implement confidence and stable/borderline checks.
- [x] Implement what-if and version creation.
- [x] Add unit tests for thresholds, every gate, deterministic output, and the worked example.

### Milestone 3 — User capabilities

- [x] Show verdict card and evidence links.
- [x] Implement challenge UI and claim review.
- [x] Add idea history and version comparison.
- [x] Implement insufficient-evidence view.
- [x] Add live agent progress and trace-cost display; actual measured usage remains a Member 2 dependency (#27).
- [x] Add API and UI integration tests.

### Member 1 acceptance evidence

- [x] One profile changes an idea verdict or feasibility result.
- [x] Invalid authentication and invalid payloads are rejected.
- [x] Verdict is identical for identical input.
- [x] Every hard gate has a focused test.
- [x] What-if produces a traceable version 2.

## Member 2 task backlog

### Milestone 1 — Tool layer and ingestion

- [x] Add Hacker News connector.
- [x] Add GitHub connector.
- [x] Add a third approved source connector.
- [x] Enforce domain allow-list, rate limit, robots.txt, and caching.
- [x] Add prompt-injection sanitization.
- [x] Implement source failure and empty-result behavior.
- [x] Add at least 1,500 snapshot cards from three sources (1,500 cards: 1,302 Product Hunt, 100 GitHub, 98 Hacker News).

### Milestone 2 — RAG and ideation

- [ ] Store cards and chunk data with card IDs.
- [ ] Build search, filters, embeddings, and deduplication.
- [ ] Create hybrid retrieval with reranking.
- [ ] Measure retrieval on at least 20 written queries.
- [ ] Build niche and trend aggregation.
- [ ] Create gap, ideator, and skeptic behavior.
- [ ] Limit debate to three rounds.

### Milestone 3 — Scoring and AgenticOps

- [ ] Create six rubrics and six scoring schemas.
- [ ] Build one 1B–3B model scoring service.
- [ ] Build at least 300 scored training examples.
- [ ] Check at least 60 test examples by hand.
- [ ] Compare base, fine-tuned, and hosted models.
- [ ] Record traces, costs, cache hits, retries, and fallbacks.
- [ ] Add replay and budget enforcement.
- [ ] Add Prometheus metrics and drift reports.

### Milestone 4 — Platform

- [ ] Add a Dockerfile for every deployable module.
- [x] Build and test Docker Compose locally (isolated heuristic-mode smoke passed; this does not verify QLoRA).
- [ ] Add Kubernetes deployments, Services, ConfigMaps, Secrets, and Jobs.
- [ ] Add probes, requests, limits, and autoscaling.
- [ ] Enforce default-deny egress and allow M5 internet access.
- [ ] Add GitHub Actions checks and Docker image scanning.
- [ ] Add Jenkins delivery pipeline.
- [ ] Demonstrate rollout and rollback.

### Member 2 acceptance evidence

- At least 1,500 cards from at least three sources (verified: 1,500 cards across Product Hunt, GitHub, and Hacker News).
- Retrieval test uses at least 20 written queries.
- Fine-tuning evidence includes settings and a comparison table.
- One Docker image exists per deployed module.
- NetworkPolicy testing shows blocked and allowed egress.
- A rollback restores the previous image.

## First week task sequence

1. Both members create feature branches from `main`.
2. Member 1 creates gateway/profile skeleton and verdict unit tests.
3. Member 2 creates tool/RAG skeleton and seed cards.
4. Both integrate the `/validate` thin slice.
5. Both merge only through reviewed pull requests.
6. At the end of the week, run the local Docker Compose stack.

## Branch plan

```text
main
├── member1/gateway-profile
├── member1/verdict-engine
├── member1/ui-verdict-card
├── member2/scout-tool-layer
├── member2/rag-ingestion
├── member2/scorer-finetune
└── member2/kubernetes-cicd
```

No feature branch may contain more than one related purpose.

## Shared integration rules

- Member 1 owns the public API contract.
- Member 2 owns data and model contracts.
- Shared Pydantic/JSON schemas are reviewed by both members.
- Cache keys include profile and rubric versions.
- Models cannot set the final verdict.
- Every agent step writes a trace under one run ID.
- Both members may modify shared files only through PRs reviewed by the other member.

## Shared submission tasks

- Create at least three design decision records.
- Keep an accurate AI-usage log.
- Maintain the signed contribution table.
- Capture required green and failing CI/CD runs.
- Capture pods, rollout, rollback, and NetworkPolicy evidence.
- Capture profile, Discover, verdict, challenge, what-if, and insufficient-evidence UI.
- Record a final demo run with traces and metrics.
