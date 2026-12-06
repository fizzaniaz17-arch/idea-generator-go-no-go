# Member 2 Roadmap

**Project:** Idea Generator with Go / No-Go  
**Member:** Member 2  
**Primary ownership:** M4–M10t, M13 and M14  
**Primary modules:** scouts, controlled tools, knowledge base and ingestion, niche analysis, ideation, scoring, fine-tuning, AgenticOps and platform delivery

This roadmap turns Member 2's work division into an ordered implementation and verification plan. Build the data-to-evidence path first, then connect it to ideas and scoring. Start deployment and trace foundations early rather than leaving them until submission.

## Ownership and boundaries

Member 2 leads:

- **M4–M5:** scout sources and the controlled internet tool layer.
- **M6–M7:** ingestion, searchable knowledge base, retrieval, niches and trends.
- **M8:** Ideator, Gap Analyst and Skeptic.
- **M9–M10t:** parallel scorers, scoring model and fine-tuning pipeline.
- **M13:** traces, budgets, evaluation, drift and metrics.
- **M14:** Docker, Compose, Kubernetes, GitHub Actions, Jenkins and deployment evidence.

Member 1 owns the gateway, profile/session persistence, orchestrator, deterministic verdict engine and claim critic. Agree on shared API/data schemas before implementing against them. Do not make a model responsible for the final verdict. Changes to shared files (including root dependency files, `README.md`, Compose configuration and shared schemas) need their own issue and reviewed pull request, as specified in the team work plan.

## Working rules

1. Create a GitHub issue for each focused task and link its pull request.
2. Branch from `main`, keep one purpose per branch, and use `member2/<short-task>` names.
3. Use conventional commits and request Member 1's review; do not push directly to `main`.
4. Add focused tests with implementation and run the narrowest relevant checks before opening a PR.
5. Record AI-assisted work in `docs/AI-usage-log.md`; keep design decisions in `docs/decisions/`.
6. Never commit secrets, private data or large model weights. Use `.env.example` for variable names only and a registry/release asset for weights.
7. Preserve evidence provenance: every stored card has a source and public URL, every retrieved chunk retains its card ID, and every score cites valid evidence IDs or abstains.
8. Treat fetched text as untrusted data. Only M5 can access the internet; other services use its approved interface.
9. Coordinate changes to shared contracts with Member 1 before implementation.
10. Check a roadmap item only when its exit evidence exists; record blockers as issues rather than silently weakening acceptance criteria.

## Branch suggestions

```text
member2/tool-layer
member2/scout-connectors
member2/knowledge-ingestion
member2/hybrid-retrieval
member2/niche-analysis
member2/ideation-agents
member2/scorers-rubrics
member2/finetuning-evaluation
member2/agenticops
member2/kubernetes-cicd
```

## Phase 0 — Contracts and thin deployment foundation

**Goal:** agree on integration boundaries and make the existing service skeletons runnable before building the full pipeline.

### Tasks

- [ ] Read the current service, Docker, test and configuration scaffolds; identify missing deployable modules and document the intended boundaries.
- [ ] Agree with Member 1 on M4–M10/M13 request and response schemas, evidence/card IDs, run IDs, trace fields, health endpoints and error/abstention behavior.
- [ ] Establish a reproducible local environment with the repository's existing dependency and test commands.
- [ ] Create or complete health/readiness endpoints for Member 2 services.
- [ ] Make the first Member 2 service image build and run locally; use a non-root runtime and pinned dependencies.
- [ ] Agree on the third data source only after confirming its official API access, terms and rate limits. Hacker News and GitHub are the initial sources; Reddit or Product Hunt are candidates if approved access is available.
- [ ] Create issues for shared contract or root-file changes before making them.

### Exit criteria

- A local smoke test starts the Member 2 service skeleton and checks health/readiness.
- Shared API and trace contracts are recorded and reviewed by both members.
- A source plan names at least three approved sources and documents the official API, limits and attribution approach for each.

## Phase 1 — Controlled tools and reliable source ingestion (M4, M5, M6i)

**Goal:** collect reproducible public data safely, with graceful per-source failures.

### Tasks

- [ ] Implement M5's fetch interface and connector foundation under `services/tools/`.
- [ ] Enforce domain allow-lists, per-domain rate limits, robots.txt/terms checks where applicable, a clear User-Agent, caching, timeouts and backoff.
- [ ] Strip or isolate instructions aimed at models in fetched content; retain source text as data, not executable instructions.
- [ ] Implement the Hacker News and GitHub connectors under `services/scouts/`.
- [ ] Implement a third approved source connector using its official API; document any key/access requirement without committing credentials.
- [ ] Handle source timeout, rate limit, malformed response, empty result and partial-source failure explicitly. A failed source must not erase successful results from other sources.
- [ ] Add scheduled and on-demand ingestion; keep scheduling separate from connector logic.
- [ ] Convert fetched records to versioned idea cards with source, public URL, fetch time, relevant text and stable IDs.
- [ ] Make ingestion repeatable and idempotent; deduplicate records without losing provenance.
- [ ] Save a snapshot dataset so tests and demonstrations do not depend on live websites.
- [ ] Grow the snapshot to at least 1,500 cards across at least three approved sources.

### Exit criteria

- Connector tests cover success, empty results, timeout/rate limit and malformed response.
- Ingestion can run repeatedly without creating duplicate cards.
- Every card retains its source and URL; snapshot counts and source distribution are reported.
- Tests prove that fetched prompt-injection text is not treated as an instruction.
- Only the M5 tool layer is configured for external network access.

## Phase 2 — Knowledge base, retrieval and niche analysis (M6, M7)

**Goal:** make the collected evidence searchable, traceable and useful to discovery and validation.

### Tasks

- [ ] Store cards and chunks while preserving their parent card IDs and provenance.
- [ ] Add chunking, embeddings, keyword search and metadata filters for date, source and niche.
- [ ] Implement hybrid retrieval with reranking and deterministic ordering for repeatable tests.
- [ ] Implement duplicate detection at card and retrieval-result levels without merging unrelated evidence.
- [ ] Track data freshness, source coverage and niche coverage.
- [ ] Add the M6 search API and its response schema; return ranked evidence items with stable IDs.
- [ ] Implement M7 named niche clusters, monthly trend series and rising/flat/saturated labels.
- [ ] Generate evidence-backed opportunity gaps and make the output consumable by M8 and M9.
- [ ] Write at least 20 hand-authored retrieval queries with expected relevant card IDs and evaluate the search results.
- [ ] Establish a retrieval baseline and a quality gate; justify its threshold and fail CI if quality drops below the accepted baseline.

### Exit criteria

- Retrieval tests cover at least 20 written queries and report a repeatable metric such as Recall@5 or nDCG@5.
- A retrieval result includes card IDs, source URLs and useful ranking metadata.
- Filters, freshness and coverage behavior have focused tests.
- Niche/trend outputs cite the underlying cards and provide usable gaps.

## Phase 3 — Discover ideation agents (M8)

**Goal:** propose profile-relevant ideas grounded in measurable gaps.

### Tasks

- [ ] Implement the Ideator, Gap Analyst and Skeptic as bounded components under `services/ideation/`.
- [ ] Input ideas from the approved M6/M7 contracts; avoid direct internet calls from agents.
- [ ] Require each generated idea to cite its gap and evidence card IDs.
- [ ] Limit the debate to at most three rounds and record why an idea was retained, revised or rejected.
- [ ] Drop ideas defeated by evidence; do not let unsupported objections override evidence.
- [ ] Add deterministic/replayable tests using recorded model outputs instead of live model calls.
- [ ] Integrate with Member 1's Discover workflow and profile contract.

### Exit criteria

- An end-to-end discovery test produces ranked ideas with evidence-backed gaps.
- Debate-round limits are enforced, and rejected ideas have recorded evidence-based reasons.
- Empty evidence and model/tool failure produce an explicit insufficient-data outcome rather than fabricated citations.

## Phase 4 — Rubrics, parallel scoring and model service (M9, M10)

**Goal:** produce calibrated, evidence-backed scores in the agreed schema.

### Tasks

- [ ] Create versioned rubrics for all six dimensions, with score anchors from 0 to 5, evidence rules, confidence guidance and worked examples.
- [ ] Implement the four scorer groups in parallel: Demand/Pain, Competition/Differentiation, Feasibility and Risk/Learning.
- [ ] Combine computed features with model judgment; require score, confidence, reason and valid evidence IDs for each dimension.
- [ ] Abstain when evidence is missing or inadequate; never invent evidence IDs.
- [ ] Implement the M10 `/score`, `/health` and `/ready` interfaces with strict schema validation.
- [ ] Validate model output, retry invalid output once, then use the configured hosted-model fallback and record the fallback. Surface fallback failure explicitly.
- [ ] Keep model/rubric versions in outputs and traces.
- [ ] Test malformed JSON, unknown evidence IDs, low evidence, timeout and fallback behavior using recorded model responses.
- [ ] Integrate scoring results with Member 1's verdict contract; only M11 decides Go/Pivot/No-Go.

The scorer and fine-tuning dataset use six rubric dimensions:
`demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, and
`learning`. The four scorer groups above are an implementation work breakdown,
not the number of score dimensions.

### Exit criteria

- Six rubrics and scorer output schemas are versioned and tested.
- Four scorer groups can run concurrently and produce schema-valid outputs with evidence references.
- Invalid outputs cannot silently become successful scores; fallback use is visible.
- A recorded example passes through scoring to Member 1's deterministic verdict engine.

## Phase 5 — Fine-tuning dataset, training and comparison (M10t)

**Goal:** demonstrate whether a small rubric-following model is useful, not merely train a model.

### Tasks

- [ ] Build at least 300 `(idea, evidence, dimension)` examples across all six dimensions and score levels.
- [ ] Draft labels with a model if useful, then manually check and correct at least 60 examples; mark the verified examples.
- [ ] Split by idea, not row, to prevent leakage; keep the tuning/labelled verdict set out of the training data.
- [ ] Store examples as JSONL and validate the dataset schema and evidence IDs.
- [ ] Train a 1B–3B open model using LoRA/QLoRA on an available free GPU; record model, rank, learning rate, epochs, batch size, hardware and commands.
- [ ] Save adapters/weights outside Git and document how to obtain them.
- [ ] Serve the fine-tuned model in its own container and measure resource needs before setting Kubernetes requests and limits.
- [ ] Evaluate base, fine-tuned and hosted models on the same hand-checked test examples.
- [ ] Report mean absolute error, share within one point, valid-JSON rate, real-evidence-ID rate, latency and cost per score.
- [ ] Include at least one case where fine-tuning did not improve results and explain the evidence.

### Exit criteria

- Dataset contains at least 300 examples and at least 60 hand-checked labels.
- Split manifests prove that ideas do not cross train/test and that labelled verdict examples are excluded from training.
- Reproducible training/evaluation instructions and settings are in the repository.
- A comparison table covers all required measures and all three model variants.
- Large weights are not committed to Git.

## Phase 6 — AgenticOps and quality monitoring (M13)

**Goal:** make each run observable, replayable, budget-bounded and measurable.

### Tasks

- [ ] Implement trace writing/reading for each agent, tool and model call under the shared run ID.
- [ ] Record timestamps, module/step, inputs/outputs or safe summaries, versions, latency, cost, cache hits, retries, fallbacks and evidence IDs.
- [ ] Redact secrets and avoid logging unnecessary personal or private data.
- [ ] Add replay from stored tool/model results so tests can run without network or model calls.
- [ ] Enforce page, token, step and cost limits at the tool and orchestration boundaries; return an explicit stop/approval result on budget exhaustion.
- [ ] Version prompts and rubrics; include the versions in traces and scored outputs.
- [ ] Build an evaluation job for labelled ideas and behavior checks: verdict agreement/confusion matrix, cited evidence, budget compliance, allowed tool use and injection resistance.
- [ ] Add post-ingestion freshness, niche-coverage and verdict-distribution drift reports.
- [ ] Expose Prometheus-compatible metrics for cost per verdict, latency, cache hits, fallbacks, approvals and blocked injections.
- [ ] Provide a dashboard or documented metrics view.

### Exit criteria

- A run can be replayed from recorded results without calling live sources or models, with matching outputs.
- Budget tests show work stops or requests approval at configured limits.
- Evaluation results and drift reports are saved and reproducible.
- Trace and metric output exposes required fields without secrets.

## Phase 7 — Platform, CI/CD and deployment (M14)

**Goal:** continuously test and deploy the complete system with a demonstrable rollback.

### Tasks

- [ ] Add a Dockerfile for every deployable module, including Member 1-owned services through coordinated issues/PRs.
- [ ] Use multi-stage builds where appropriate, pinned dependencies, non-root users, health checks and `.dockerignore`.
- [ ] Build the local Compose stack with the agreed dependencies and run a complete vertical-slice smoke test.
- [ ] Add Kubernetes manifests under `k8s/` for Deployments/Services, stateful dependencies, ConfigMaps, Secrets, Jobs and CronJobs.
- [ ] Add liveness/readiness probes, measured resource requests/limits and autoscaling where appropriate.
- [ ] Use commit-SHA image tags; never rely only on `latest`. Do not put credentials in manifests or images.
- [ ] Enforce namespace default-deny egress, allow required internal traffic/DNS, and permit internet egress only from M5.
- [ ] Verify that the chosen local cluster/network plugin actually enforces NetworkPolicy.
- [ ] Add GitHub Actions pull-request checks for lint/type checks, tests, retrieval quality, Docker build/scan and manifest validation.
- [ ] Add Jenkins delivery and nightly evaluation: build/tag, deploy to test cluster, smoke test, compare evaluation to baseline, and stop on failure.
- [ ] Demonstrate a rolling deployment and `kubectl rollout undo` rollback.
- [ ] Capture evidence that a non-M5 pod cannot reach an external address and M5 can.

### Exit criteria

- Every deployed module has a buildable image and a documented runtime configuration.
- Compose smoke test and Kubernetes health checks pass.
- GitHub Actions has required green checks and a deliberately captured failing run.
- Jenkins has a green delivery run and a captured failing evaluation/delivery run that blocks deployment.
- All expected pods are healthy; rollout and rollback work.
- NetworkPolicy test proves blocked egress outside M5 and allowed egress from M5.

## Phase 8 — Integration, submission and demo

**Goal:** deliver reproducible evidence for Member 2's acceptance requirements and the joint submission.

### Tasks

- [ ] Run the complete system with Member 1 and verify Discover and Validate across service boundaries.
- [ ] Verify the evidence gate can distinguish independent sources and platforms and that evidence links resolve to stored cards.
- [ ] Verify tool timeout, empty-source, malformed scorer output, fallback, poisoned-page and budget-exhaustion cases.
- [ ] Verify trace completeness, replay, model/rubric versioning and metric output on one end-to-end run.
- [ ] Re-run the 20-query retrieval quality set and the model comparison from a clean environment.
- [ ] Create or update at least three short design decision records jointly, including measured trade-offs where relevant.
- [ ] Keep the AI-usage log and contribution table accurate and consistent with Git history.
- [ ] Prepare source/card-count, retrieval, fine-tuning, AgenticOps and platform evidence for the report.
- [ ] Capture the required screenshots and write a short reproducible demo sequence with Member 1.

### Exit criteria

- Member 2 acceptance evidence below is complete and reproducible.
- The project README setup instructions work from a clean checkout after the shared README task is reviewed.
- Known limitations and any unavailable source/model access are stated honestly in the report.
- Both members can explain the services, interfaces, tests and deployment evidence.

## Member 2 acceptance evidence

| Area | Evidence required |
|---|---|
| Sources and ingestion | At least 1,500 snapshot cards from at least three approved sources; provenance and repeatable deduplication |
| Retrieval | At least 20 written queries, reported retrieval metric, stable baseline and passing quality gate |
| Ideation | Evidence-backed gaps and ideas; bounded debate with evidence-based rejection |
| Scoring | Six versioned rubrics; four parallel scorer groups; valid schemas and real evidence IDs |
| Fine-tuning | At least 300 examples, at least 60 hand-checked labels, documented settings and base/fine-tuned/hosted comparison |
| AgenticOps | Run traces, replay, budget enforcement, evaluation results, drift report and metrics/dashboard |
| Platform | One image per deployable module, CI/CD evidence, healthy Kubernetes workloads, rollout/rollback and NetworkPolicy test |
| Shared submission | AI-usage log, contribution table, design decisions, report material and demo evidence |

## Pull request checklist

```markdown
## Issue
Closes #<issue-number>

## Modules
M4 / M5 / M6 / M6i / M7 / M8 / M9 / M10 / M10t / M13 / M14

## Changes
- ...

## Tests and checks
- [ ] Focused unit/component tests
- [ ] Relevant integration or quality-gate test
- [ ] Docker/Kubernetes validation, when applicable

## Evidence
- Command output, evaluation result or screenshot:

## AI usage
- AI-generated sections:
- Changes made/verified manually:
```

## Definition of done

A Member 2 task is complete only when it is linked to an issue, implemented on a focused branch, covered by relevant tests, integrated through the agreed contracts, reviewed by Member 1, and supported by reproducible evidence. Data and model outputs must preserve provenance and version information; deployment changes must keep secrets out of source control and preserve the M5-only internet boundary.
