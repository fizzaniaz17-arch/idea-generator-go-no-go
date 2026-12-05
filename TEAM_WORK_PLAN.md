# Two-Member Work Plan

This plan divides implementation work across two students while keeping one person aware of the complete system.

## Current status (2026-12-04)

- Member 1 PRs [#32](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/32), [#43](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/43), [#46](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/46), [#47](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/47), and [#49](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/49) are merged to `main`.
- Member 1 validation passes: Python tests (136 passed), UI tests (8 passed), Ruff, and `docker compose --env-file .env.example config`. The Docker Desktop Linux daemon is unavailable, so no services have been started together.
- The Member 1 feature backlog below is implemented and tested. The UI displays trace progress and cost fields, but actual token/page/cost measurement remains a Member 2 dependency ([issue #27](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/27)).
- Remaining joint/M2 dependencies: confirm the upstream evidence/service contracts ([issue #25](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/25)); package ideation for Compose; and complete live integration and submission evidence ([issues #26](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/26) and [#31](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/31)). Member 2's retrieval, niche, ideation, and scorer PRs #34, #36, #38, and #40 remain open.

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
- [ ] Build and test Docker Compose locally.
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
