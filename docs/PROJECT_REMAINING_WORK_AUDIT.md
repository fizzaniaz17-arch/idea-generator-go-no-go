# Idea Generator Project Remaining-Work Audit

**Audit date:** 2026-12-09<br>
**Audit baseline branch:** `feature/source-derived-retrieval-evaluation`<br>
**Published handoff branch:** `handoff/hamza-laptop-demo`<br>
**Scope:** Read-only audit of the repository, local evidence, assignment guide,
project description, and demo rubric. The only audit-time repository addition
is this report. No code, evaluation data/results, or Git history was changed;
no evaluator or candidate generator was rerun.

## 1. Executive summary

The project has a substantial working application, a 1,500-card snapshot, a
completed source-derived retrieval review, documented QLoRA training results,
automated tests, and an isolated local Compose smoke test. It is **not ready
for final submission**. The local end-to-end smoke used the heuristic scorer,
not the fine-tuned model, and does not satisfy the rubric's requirement to run
the whole system on Kubernetes at the demo.

The highest-impact remaining gaps are:

1. No verified Kubernetes demo for this repository revision. The active
   cluster is reachable and its currently deployed workloads are ready, but
   their layout differs from this repository; the Metrics API is unavailable
   and the gateway HPA reports unknown CPU.
2. The official QLoRA training and evaluation are documented, but the adapter
   and run artifacts are absent from this checkout. The model-backed app path,
   required hosted-model fallback, and hosted-model comparison are not
   verified/complete.
3. M11 has no meaningful human-labelled verdict calibration set: the
   repository's `eval/labelled-set.jsonl` contains one GO example, not a set
   spanning GO, NO-GO, borderline, and thin-evidence cases. There is no
   before/after verdict confusion matrix.
4. Some modules remain partial: the separately deployed orchestrator is a
   placeholder, ingestion has no Kubernetes CronJob, niche trends are rolling
   windows rather than monthly series, and the ideation Skeptic does not
   actually reject defeated ideas.
5. The final submission package is incomplete: no final ≤10-page PDF, most
   required demo screenshots, Jenkins run evidence, or signed contribution
   table is present.

### Direct answers

| Question | Assessment |
|---|---|
| Is the project functionally complete? | **No.** The gateway's heuristic-mode user flow works, but required modules and behaviors remain partial. |
| Is it technically verified? | **Partially.** Local Python/UI/lint/Compose checks and read-only rollout status checks pass; the intended Kubernetes release, QLoRA-backed operation, Jenkins, and several rubric demos are unverified. |
| Is the evaluation complete? | **Partially.** The frozen source-derived retrieval evaluation is complete. Verdict calibration and the required hosted-model comparison are not. |
| Is the documentation complete? | **No.** The handoff guide is published and clean-clone checked, but the required final PDF, complete screenshot set, and signed contribution table are still missing. |
| Is it ready for submission? | **No.** Kubernetes demo evidence, model integration/comparison, verdict calibration, final screenshots/report, and team sign-offs remain. |

## Post-audit implementation update — 2026-12-09

### Read-only Kubernetes observation — 2026-12-09

The configured context `idea-lab-p7` responded to read-only checks, and its
node was Ready. In namespace `idea-validator`, all 15 currently deployed
application Deployments reported 1/1 available and each `kubectl rollout
status` check succeeded. This is not evidence that the checked workloads match
the current repository revision: the cluster contains `profiles`, `scouts`,
`trends`, `ui`, `validation`, and `model`, while the repository deployment
script expects `scorer` and `niche`; the NetworkPolicy names also differ.
NetworkPolicy objects are present, but allowed/denied traffic was not probed.

The Metrics API is not registered, no metrics-server pods were found, both
`kubectl top` commands failed, and the gateway HPA is `ScalingActive=False`
with CPU `<unknown>/70%`. Thus no autoscaling result is available. Several
older pods are in `Error`; a Redis readiness-probe timeout was also recorded
recently even though its Deployment is currently available. No cluster
resources were changed. No target-cluster smoke, policy traffic probe,
mutating rollout/rollback, or scale-out test was performed because the active
context is not confirmed as the intended target and its workload layout
differs from this repository.

The six original v3 rubric files and their existing training/evaluation
evidence were preserved. New v4 files now contain anchors and fictional
worked examples for scores 0–5; dataset validation, prompt generation, and
scorer version selection recognize v4, and the scorer requires a matching
adapter rather than silently using a v3 adapter. Focused scorer/fine-tuning
tests passed, followed by the full Python suite (292 tests); Ruff passed, and
the frozen retrieval evaluation was not rerun or changed. A v4 human-reviewed
training set, official adapter, and live model-backed run remain outstanding.

The local Compose acceptance runner was then added at
`scripts/smoke_compose.py` and documented in `README.md`. Against an isolated
Compose stack, it successfully saved a profile, returned five Discover ideas,
ran Validate twice with identical six-dimension scores and the deterministic
`INSUFFICIENT_EVIDENCE` verdict, and retrieved the run trace. This used
`heuristic-scorer@v1`, not QLoRA. The isolated stack and its volumes were
removed after the run. These changes were subsequently committed and published on
`handoff/hamza-laptop-demo`. A clean clone at `687dbfe` passed 292 Python tests, Ruff, 9 UI tests, Compose
configuration validation, and the Compose acceptance smoke. A separate clean
clone at `9504992` passed the test, lint, UI, and Compose-config checks; the
subsequent handoff commits have changed documentation only. The frozen
retrieval evaluation was not modified.

## 2. Scope and evidence reviewed

The assignment requirements were available and reviewed from:

- `$env:USERPROFILE\Downloads\Project_Guide (1).pdf`
- `$env:USERPROFILE\Downloads\Project (2).pdf`
- `$env:USERPROFILE\Downloads\Project_Rubric.pdf`

Repository sources included [README.md](../README.md),
[TEAM_WORK_PLAN.md](../TEAM_WORK_PLAN.md), both member roadmaps, the submission
draft and evidence, the contribution and AI-usage records, application/service
code, test suites, Docker/Compose and Kubernetes files, and retrieval/scorer
evaluation artifacts.

Status terms used below:

- **Completed and verified:** execution/test/evaluation evidence supports the
  claim.
- **Implemented, not fully verified:** code or configuration exists, but
  required live evidence is missing.
- **Partial:** some behavior exists but does not meet the stated requirement.
- **Blocked:** a required artifact, environment, approval, or team action is
  unavailable.
- **Not evidenced:** no matching implementation or proof was found in the
  inspected checkout; this is not proof that no work exists elsewhere.

## 3. Completed and verified work

| Area | Evidence and status | Limitation |
|---|---|---|
| Gateway and user-facing application | Account/profile, Discover/Validate, challenge, what-if, history, comparison, and UI tests are present. The latest full local run passed **292 Python tests**, **9 UI tests**, and Ruff. | Unit/browser tests are not a substitute for every live acceptance demonstration. |
| Local integrated flow | The isolated Compose acceptance smoke saved a profile, returned five Discover ideas, repeated Validate with identical six-dimension scores and `INSUFFICIENT_EVIDENCE`, and retrieved a run trace. The scorer was `heuristic-scorer@v1`; Compose configuration validates. | It does not prove QLoRA inference, Kubernetes deployment, Jenkins delivery, or all failure/guardrail paths. |
| Deterministic verdict | Six dimensions and versioned goal weights/thresholds exist in `config/verdict.yaml`; verdict logic is ordinary code and has focused tests. | The required human-labelled calibration and before/after confusion matrices are missing. |
| Snapshot and retrieval implementation | `eval/cards.snapshot.json` contains **1,500** cards: **1,302 Product Hunt, 100 GitHub, 98 Hacker News**. Collector, card validation, filtering, hybrid ranking, and tests exist. | The KB uses a deterministic 256-dimensional token-hash vector and token-coverage rerank, not a learned semantic embedding or persistent vector index; the snapshot is also highly imbalanced toward Product Hunt. A fresh balanced live collection is not verified. |
| Scorer training data and experiment | `eval/scorer-labelled-set.jsonl` contains 384 synthetic records for 64 ideas (306 train / 78 held-out); the 78 held-out labels are documented as human-checked. `docs/submission-evidence-2026-12-06.md` records an official QLoRA run and base-vs-fine-tuned metrics, including its limitations. | The dataset is synthetic. The official adapter and `jobs/finetune/runs/` artifacts are absent from this checkout, so the recorded run cannot currently be loaded/replayed here. The report provides aggregate/per-dimension deltas but no explicit worked example where fine-tuning did not help. |
| Frozen source-derived retrieval evaluation | The authoritative nested CSV has 19 approved queries and 95 candidate rows, all labels and required annotation fields filled, no q/rank or within-query candidate duplicates, and no q020. The preserved score says strict validation passed; P@5 = **0.3895**, nDCG@5 = **0.8951**, and q007 has no relevant top-five candidate. Raw score JSON and error analysis are present. | This is retrieval-only evidence. It does not establish exhaustive recall, overall product quality, or go/no-go accuracy. |
| Existing quality checks | A fresh clone of `handoff/hamza-laptop-demo` at `687dbfe` passed **292 Python tests**, Ruff, **9 UI tests**, Compose configuration validation, and heuristic-mode Compose acceptance. Handoff revision `9504992` was separately cloned and passed the Python, Ruff, UI, and Compose-config checks; its only changes over `687dbfe` are documentation. | The current handoff branch has no corresponding current CI/Jenkins run. The three untracked root-level retrieval packet files in the original worktree were intentionally not included; the nested `source_derived` evaluation remains authoritative. |
| Historical delivery evidence | The repository records earlier successful readiness, NetworkPolicy, rollback, and AgenticOps persistence checks. GitHub Actions run [#95](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/actions/runs/47683953590) succeeded; run [#62](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/actions/runs/47536631570) failed. | Historical cluster runs are explicitly not current-target evidence. Neither GitHub run covers this local branch/worktree. |
| Decision and AI-use records | More than three decision-record files and an AI-usage log exist. | Team contribution and review sign-offs remain pending. |

### Frozen retrieval artifacts: authoritative vs. other packets

The authoritative evaluation is:

- `eval/retrieval/source_derived/source-queries.jsonl`
- `eval/retrieval/source_derived/source-query-decisions.jsonl`
- `eval/retrieval/source_derived/source-derived-review.csv`
- `eval/retrieval/source_derived/source-derived-review.manifest.json`
- `eval/retrieval/source_derived/source-derived-score.json`
- `eval/retrieval/source_derived/retrieval-error-analysis.md`

It has 19 approved queries/95 judgments, label distribution **0: 58, 1: 18,
2: 19**, zero blank labels/evidence quotes/reviewer/date/rationale fields, and
q020 is rejected and absent. The q018 wording is the approved “ready-to-paste
eBay listing.” The same candidate can appear for different queries; the audit
found 15 such cross-query repeats, but **zero duplicate `(query_id, card_id)`**
pairs and **zero duplicate `(query_id, rank)`** pairs.

Do not confuse it with:

- `eval/retrieval/source-derived-review.csv`: a separate 100-row, 20-query
  unlabelled packet that includes five q020 candidates. Its manifest also says
  zero labels. It is not the final evaluation.
- `eval/retrieval/real-corpus-review.csv`: a separate 100-row pilot with
  AI-assisted labels derived from synthetic fixture queries; it is not the
  approved source-derived review and its schema does not contain reviewer
  evidence quotes.

The nested manifest reports final review/strict-validation/scoring complete,
but its `preparation_validation` subobject still says 0 completed and 95
pending labels. This appears to preserve the initial pre-review validation
state, but it is not explained beside the final status and can confuse a
handoff. Clarify this only in a new/reviewed metadata version; do not overwrite
the frozen evaluation.

The error-analysis report includes candidate evidence, weak-query diagnoses,
and future recommendations. It is a useful **proposal**, not evidence that
the retrieval changes were accepted, implemented, or re-evaluated. Retrieval
improvement remains pending; any experiment must use a separate run and leave
the frozen CSV and score unchanged.

## 4. Partially completed, unverified, or blocked work

| Requirement | Current evidence | Gap |
|---|---|---|
| M9 scorer rubrics | The original six v3 YAML files remain unchanged for reproducibility. Six new v4 rubrics now define anchors and fictional worked examples for every score 0–5; dataset validation and fine-tuning prompts load the selected version. | Existing labels and the documented official adapter are v3. A v4 human-reviewed dataset, model training/evaluation, and live run are still missing. Existing heuristic scoring remains v3; an adapter must explicitly record v4 support before the endpoint accepts v4. |
| M3 orchestrator | `services/orchestrator/src/state_machine.py` has transition tests; the gateway's integrated heuristic workflow passes Compose smoke. | `services/orchestrator/src/main.py` is a separate placeholder: Discover returns an empty result, Validate echoes input, and runs are process-local. The state machine is not wired into that service. |
| M4 collection operations | Three-source snapshot and connector/ingestion code exist. | No `Job` or `CronJob` resource exists in `k8s/`; no scheduled/on-demand three-source production collector is demonstrated. |
| M7 niche/trend analyst | Keyword taxonomy, coverage, recurring-term gap candidates, and tests exist. | Trend output compares rolling date windows based on `fetched_at`; it is not a monthly time series and returns rising/stable/falling/insufficient-history rather than the specified rising/flat/saturated labels. |
| M8 ideation agents | Evidence-linked ideation and a maximum three-round output are tested. | The service explicitly identifies itself as `deterministic_baseline`; role messages are templates, and no evidence-driven decision removes an idea defeated by the Skeptic. |
| M10 model serving | Optional QLoRA loader and tests are in the local worktree; scorer Docker image has been verified in heuristic mode. | `models/` and `jobs/finetune/runs/` contain no adapter/run artifacts. No model-backed Discover/Validate or live citation/fallback behavior is verified. Current failure fallback is not the required hosted-model fallback; no hosted-model comparison was run, and the submission evidence does not explain an explicit case where fine-tuning did not help. |
| M11 tuning | Gates, score weights, thresholds, sensitivity/what-if logic and tests exist. | `eval/labelled-set.jsonl` has one GO row only. There is no adequate human verdict set, tuning study, or before/after confusion matrix. The 384 scorer examples are not verdict labels and must not be substituted. |
| M13 operations | Trace/budget/replay/metrics/drift code and tests exist; one historical persistence test is recorded. | No current full-run trace/replay, live metrics scrape/dashboard, current drift report, or Kubernetes evaluation Job is evidenced. |
| M14 platform | Dockerfiles, Compose, Kubernetes manifests, HPA and NetworkPolicy definitions exist. The active context's 15 Deployments currently report 1/1 available, and read-only rollout-status checks succeeded. | Context `idea-lab-p7` has a different workload layout from this repository; policy objects exist but traffic behavior is untested. Metrics API is absent and gateway HPA CPU is `<unknown>/70%`. No target smoke, mutating rollout/rollback, or scale-out was performed. No cluster changes were made. |
| GitHub/Jenkins | A PR-check workflow and Jenkinsfile exist; historical GitHub Actions runs exist. | No open PR was found. The latest Actions run is from Dec 6, not this local branch. No live Jenkins run evidence was found. Branch-protection settings are not verifiable from the checkout. |
| Final demo/report | Two UI PNGs and a Markdown submission draft exist. | No final ≤10-page PDF or complete set of rubric screenshots/captions is present in `docs/`. Contribution signatures are pending. |

## 5. Remaining tasks by category

Effort estimates are relative planning estimates: **Small** is a focused task,
**Medium** is several coordinated changes/checks, and **Large** requires
multiple modules, an external environment, or human/team review.

### 5.1 Mandatory project requirements

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Train and verify the completed v4 scorer rubric | The v4 registry now has all six anchors and fictional examples per dimension; pipeline/prompt version selection is implemented. Existing approved labels and model evidence remain v3. | `rubrics/v4/`, `jobs/finetune/`, `services/scorer/`, scorer tests and docs | Create/review a v4 dataset covering all score levels; obtain sufficient hand checks; train an official adapter and evaluate it before deployment. | Reproducible v4 training/evaluation, verified adapter metadata, and a live scorer test showing the requested rubric version is used. | **High** | **Large** |
| Deploy and demonstrate the repository release on the intended Kubernetes cluster | The rubric deducts 40 marks for not running on Kubernetes. Current cluster is mismatched and its metrics API is unavailable; historical results do not count as current proof. | `k8s/`, `scripts/deploy_k8s.sh`, `scripts/smoke_test.py`, `scripts/test_network_policy.py`, `scripts/rollback_k8s.sh`, `Jenkinsfile` | Confirm an authorized project staging context; working metrics-server and NetworkPolicy-enforcing CNI; registry credentials/secrets; sufficient resources. | All intended pods ready; current CPU/HPA metrics; gateway denied and tools allowed egress; controlled rollout and rollback; screenshots/logs from this cluster. | **Critical** | **Large** |
| Serve the official QLoRA model and complete model comparison/fallback | M10 requires a fine-tuned 1B–3B model in its own container, a hosted fallback, and base/fine-tuned/hosted comparison. Training results are documented but the adapter is absent locally; only heuristic mode has run in Compose. | `services/scorer/`, `services/gateway/src/services/upstream.py`, `jobs/finetune/`, `eval/scorer-labelled-set.jsonl`, `docs/submission-evidence-2026-12-06.md` | Obtain the exact official adapter and adjacent training config from its trusted source; select an approved **no-cost** hosted option or document rubric interpretation if unavailable. Paid services risk a rubric deduction. | Reproducible model-backed score in the scorer container; verified citations and explicit fallback behavior; comparison on the same held-out labels with limitations and one non-improvement example. | **Critical** | **Large** |
| Build verdict calibration evidence | Project guide/rubric require a human-labelled set covering verdict classes, tuned thresholds/weights, and before/after confusion matrices. Current `eval/labelled-set.jsonl` has one GO example. | `eval/labelled-set.jsonl`, `config/verdict.yaml`, `services/verdict/`, `tests/test_verdict_engine.py`, submission report | Both members should independently label cases and resolve differences; do not reuse scorer labels or train the scorer on this verdict set. | Versioned, human-reviewed verdict dataset; baseline and tuned confusion matrices; justified thresholds/weights and a worked example. | **High** | **Large** |
| Resolve the 20-query retrieval requirement without changing the frozen run | Assignment requires at least 20 hand-written queries. The authoritative source-derived review has 19 approved queries because q020 was rejected; a separate 20-query fixture benchmark exists but is not real-snapshot quality evidence. | `eval/retrieval/queries.jsonl`, `eval/retrieval/evaluate.py`, `eval/retrieval/source_derived/` | Confirm whether the 20-query fixture benchmark meets the instructor's requirement. If not, obtain approval for a new query and create a separate evaluation version; never restore q020 or alter the frozen set. | Written decision and, if required, a separately versioned 20-query human-reviewed evaluation with preserved results. | **High** | **Medium** |
| Produce the final assignment submission package | The submission requires a ≤10-page PDF, required sections, rubric screenshots with captions, AI log, ≥3 decision records, and signed contribution table. Current state has a Markdown draft, two PNGs, decision records and a pending-signature table. | `docs/submission-report.md`, `docs/idea-generator-home.png`, `docs/idea-generator-validation.png`, `docs/contributions.md`, `docs/AI-usage-log.md`, `docs/decisions/` | Complete the technical evidence first; obtain both members' review/signatures and verify the deadline. | Final PDF with architecture, verdict tuning/confusion matrices, retrieval, fine-tuning, AgenticOps, platform measurements and limitations; all required one-line-captioned screenshots; signed contributions. | **High** | **Large** |

### 5.2 Technical implementation

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Complete v4 training and runtime verification | Versioned v4 files and version-aware dataset/prompt/scorer paths are implemented, but no v4 data or trained adapter exists. Existing official model data remains v3. | `rubrics/v4/`, `jobs/finetune/`, `services/scorer/`, tests | Human review across score levels; official training environment and sufficient resources; separate v4 evaluation. | Train and evaluate an official adapter with v4 metadata, then demonstrate the scorer loads and uses it without changing v3 evidence. | **High** | **Large** |
| Replace or wire the M3 placeholder service | The deployed `services/orchestrator/src/main.py` returns empty/echo responses and stores runs only in memory. The gateway's working path does not make this placeholder a compliant orchestrator module. | `services/orchestrator/src/main.py`, `state_machine.py`, gateway, AgenticOps contracts | Agree service ownership/contracts and persistence/trace interfaces. | Real state-machine execution for Discover/Validate with parallel scoring, retries/timeouts, budget stops, replay and persisted traces; service integration tests. | **High** | **Large** |
| Add scheduled and on-demand ingestion | The source snapshot meets the card-count/source minimum, but `k8s/` has no Job/CronJob and current collector flow is not shown as a scheduled three-source service. | `jobs/ingestion/`, `services/scouts/`, `services/tools/`, `k8s/`, Docker/CI matrix | Product Hunt access token for live collection; approved source limits/terms; cluster and secrets. | Idempotent three-source collection job, on-demand invocation, per-source failure evidence, and a Kubernetes schedule with logs. | **High** | **Medium/Large** |
| Complete M7 trend contract | Current taxonomy and rolling-window calculations are useful partial behavior but do not provide the specified monthly series or saturated label. | `services/niche/src/main.py`, `tests/test_niche.py`, UI/API output | A dataset with adequate historical dates; explicitly define saturation and freshness semantics. | Monthly time series and rising/flat/saturated categories with source/card provenance and tests. | **Medium** | **Medium** |
| Make Skeptic decisions evidence-operative | Current three-role debate is deterministic templated text; it does not demonstrate dropping an idea defeated by evidence. | `services/ideation/src/main.py`, `tests/test_ideation.py`, gateway Discover UI | Define evidence-backed acceptance/rejection contract; model use is optional only if the assignment/team agrees. | Demo and regression test where a specific supported objection removes/revises an idea and the trace records why. | **High** | **Medium** |
| Complete M13 operational evidence | Metrics, replay, budgets and drift endpoints exist, but the required dashboard/evaluation/trace demo is absent. Kubernetes resource list has no evaluation Job. | `services/agentops/`, `k8s/`, Jenkinsfile, dashboard/metrics configuration | Running target cluster; representative runs; decide a no-cost dashboard stack. | Live full-run trace/replay, enforced-budget example, metrics scrape/dashboard, drift report, and repeatable evaluation Job. | **High** | **Medium/Large** |

### 5.3 Dataset and evaluation

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Keep the frozen retrieval run immutable and resolve duplicate packet ambiguity | The nested authoritative CSV is complete; the root `source-derived-review.csv` is a separate blank 100-row packet with q020. The nested manifest also retains an initial pending-label substatus. | Both `eval/retrieval/source-derived-review*` root files and `eval/retrieval/source_derived/*` | Human/reviewer decision on the root draft and manifest semantics. | Clearly named/marked authoritative artifact and a separate archival/new-run path; no edits to the frozen labels, candidates, score JSON, or error report. | **High** | **Small** |
| Execute a retrieval improvement experiment in a separate run | The error analysis recommends coverage/reranking investigations for q007/q013 and recurring broad false positives. No improvement has been tested; recommendations are not an approved or reviewed implementation plan. | `services/kb/src/main.py`, `eval/retrieval/source_derived/retrieval-error-analysis.md`, a new separate evaluation dataset/run | Agree an experiment and new human judgments; preserve the current 19-query baseline. | Before/after retrieval results on a new version, with error analysis and unchanged frozen artifacts. | **Medium** | **Medium/Large** |
| Improve snapshot representativeness (recommended, not a proven blocker) | 86.8% of cards are Product Hunt. The 1,500-card/three-source minimum is met, but coverage can bias retrieval and niche analysis. | `eval/cards.snapshot.json`, `jobs/ingestion/`, source quota configuration | Current source access, API quotas, provenance review. | A separately versioned, more balanced snapshot and documented counts; do not replace the frozen corpus behind existing metrics. | **Medium** | **Medium** |

### 5.4 Testing and quality assurance

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Run CI on the actual reviewed release branch | No open PR or GitHub Actions run exists for `handoff/hamza-laptop-demo` as of 2026-12-09 (checked when its tip was `9ae4eac`). The code was clean-clone tested, but not by hosted CI. | `.github/workflows/pr-checks.yml`, handoff branch, PR | Human review and creation of a release PR; the three untracked root retrieval packets need an explicit include/exclude decision. | Passing checks attached to the exact release PR/commit, plus a deliberately failing run as the rubric requires. | **High** | **Medium** |
| Strengthen PR quality gates to match the guide | Current workflow runs UI/Python tests, Ruff, 10 Docker builds and Trivy. It has no explicit type-check, retrieval metric threshold, or standalone manifest-validation step. | `.github/workflows/pr-checks.yml`, `eval/retrieval/evaluate.py`, `tests/test_platform_manifests.py` | Decide maintained type-checker and retrieval baseline; avoid treating synthetic fixture scores as real-snapshot quality. | Required PR checks for type/lint/tests, retrieval gate, image scan/build, and Kubernetes manifest validation; prove branch protection requires them. | **High** | **Medium** |
| Extend Compose acceptance failure-path coverage | `scripts/smoke_compose.py` is committed, published, and clean-clone verified for profile save, Discover, deterministic six-score Validate, and trace retrieval. It does not exercise hosted fallback or all failure/guardrail paths. | `scripts/smoke_compose.py`, `README.md`, `tests/`, Docker/Compose | Model/cluster fixtures for hosted fallback and cross-service failure cases. | Reproducible evidence-backed regression tests for applicable failure paths. | **Medium** | **Medium** |
| Verify failure and guardrail cases end-to-end | Unit tests exist, but acceptance evidence still needs source timeout/empty source, malformed model output, hosted fallback, injected source text, budget exhaustion and retry behavior across service boundaries. | `tests/`, gateway/upstream, tools, scorer, AgenticOps | Working model/cluster and deterministic recorded fixtures. | Current run evidence plus regression tests for each failure path; no fabricated evidence. | **High** | **Medium** |

### 5.5 Documentation and reproducibility

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Reconcile stale roadmap and status statements | `MEMBER1_ROADMAP.md` still says the real services are not integrated and Compose was not run; `MEMBER2_ROADMAP.md` has many unchecked tasks despite implementation; `TEAM_WORK_PLAN.md` has a current summary but stale checklist items. The independent audit also has an older 205-test row alongside newer 286-test evidence. | `MEMBER1_ROADMAP.md`, `MEMBER2_ROADMAP.md`, `TEAM_WORK_PLAN.md`, `docs/independent-application-audit.md`, `docs/validation-evidence.md` | Verify each status with the owners before updating. | One consistent current status with dated historical evidence clearly separated from current checks. | **Medium** | **Medium** |
| Complete clean-checkout reproduction | README and the published laptop handoff document the test and heuristic Compose-smoke commands; clean clones passed the documented local checks. QLoRA instructions still depend on missing run artifacts and target-specific hardware. | `README.md`, `docs/LAPTOP_HANDOFF.md`, scorer and fine-tuning docs | Obtain the adapter and verify on the target hardware; complete authorized cluster acceptance. | Reproducible clean-checkout steps for tests, Compose, model setup, Kubernetes, and evaluation, with verified and pending steps distinguished. | **High** | **Medium** |
| Clarify evaluation manifest and packet provenance | The authoritative manifest's preparation subobject still reports 95 pending labels while its final status/score report completion; the unlabelled root 20-query packet has a similar name to the authoritative nested file. | `eval/retrieval/source_derived/source-derived-review.manifest.json`, root source-derived packet, review guide | Review/approval; preserve frozen outputs. | Non-ambiguous artifact naming/status explanation, preferably in a new version or separate note. | **Medium** | **Small** |

### 5.6 Final submission and GitHub handoff

| Task | Why / status | Files or components | Dependencies / blocker | Expected deliverable | Priority | Effort |
|---|---|---|---|---|---|---|
| Review and hand off the current worktree through a PR | The handoff branch and retrieval branch are published, and the approved nested evaluation is preserved. No open PR exists. Three ambiguous root-level retrieval packets remain untracked and intentionally excluded from handoff. | Git branch/worktree; current modified and untracked files | Human review of scope and frozen evaluation artifacts; assignment deadline; decide whether the root packets should remain excluded. | One reviewed, issue-linked PR with exact final artifacts; passing CI; no accidental omission of QLoRA/evaluation/report files. | **High** | **Medium** |
| Verify repository protections and capture required GitHub evidence | README/rubric require protected `main`, required checks, two-member review, a merge-conflict PR, and green/failing Actions evidence. Remote PR list is empty; branch-protection state and conflict screenshot are not evidenced here. | GitHub repository settings, PR history, screenshots | Repository owner access and both members. | Screenshots/links proving protection, reviewed PR, merge-conflict resolution, green and failing Actions runs. | **High** | **Small/Medium** |
| Run Jenkins delivery and blocking-failure demonstration | `Jenkinsfile` defines test/build/push/deploy/smoke and rollback-on-failure, but no Jenkins run is recorded and there is no nightly evaluation stage in the file. Rubric requests green and failing Jenkins runs. | `Jenkinsfile`, Jenkins credentials/job, deploy scripts | Configured Jenkins agent, registry, authorized cluster credentials; no paid services. | Green delivery and deliberately failing evaluation/deploy run proving deployment stops/rolls back, with screenshots/logs. | **High** | **Large** |
| Complete team sign-off and rehearsal | Contribution table remains pending; both members must sign and explain the full system. | `docs/contributions.md`, final report/demo | Both members' confirmation and availability. | Signed contribution table matching Git history and rehearsed demo covering the rubric. | **High** | **Small/Medium** |

### 5.7 Optional improvements

| Task | Why / status | Files/components | Deliverable | Priority | Effort |
|---|---|---|---|---|---|
| Test retrieval improvements for q007, q013, and repeated broad false positives | The error report suggests corpus-coverage checks and ranking experiments, but explicitly treats them as hypotheses. Do not change the frozen baseline. | KB ranking/reranking plus a new evaluation run | Evidence-backed before/after improvement without regressions on a separate judged set. | **Medium** | **Medium/Large** |
| Add more diverse, observed user queries and deeper relevance judgments | The source-derived set is small and top-five-only; it cannot estimate exhaustive recall or real-user behavior. | New query dataset and review packet | Broader independently judged evaluation with a documented sampling method. | **Low** | **Large** |
| Improve operational dashboard presentation | Metrics endpoints exist, but no current live dashboard is evidenced. This is also a rubric task if required for M13; the optional part is polish beyond minimum metrics evidence. | AgenticOps metrics/dashboard | Usable live view of cost, latency, cache, retries, fallbacks and drift. | **Medium** | **Medium** |

## 6. Risks, blockers, and unsupported claims to avoid

1. **Do not present heuristic Compose success as QLoRA success.** It proves a
   deterministic local workflow with `heuristic-scorer@v1`, not model quality,
   adapter citations, or hosted fallback.
2. **Do not present the current cluster inventory as a verified release
   deployment.** Read-only Deployment readiness/rollout-status checks passed
   on `idea-lab-p7`, but its workload layout differs from this repository and
   its target ownership is unconfirmed. No mutating rollout/rollback or
   NetworkPolicy traffic test was run. The missing Metrics API explains the
   HPA's unknown CPU; it does not demonstrate autoscaling.
3. **Do not use the wrong retrieval CSV.** The authoritative file is the
   nested `source_derived` one. The root 100-row packet has blank labels and
   q020; the separate real-corpus pilot is AI-assisted and not the final
   human-approved evaluation.
4. **Do not call retrieval evaluation an overall predictor evaluation.** Its
   P@5/nDCG@5 cover 19 top-five candidate lists only; they say nothing about
   verdict accuracy or exhaustive recall.
5. **Do not claim threshold tuning is complete from `config/verdict.yaml` or
   unit tests alone.** The guide explicitly requires a human-labelled verdict
   set and before/after confusion matrix; the present verdict file has one
   sample.
6. **Do not claim scheduled ingestion, monthly/saturated trends, or evidence-
   based Skeptic rejection from existing code alone.** The inspected manifests
   have no Job/CronJob; niche analysis uses rolling windows; ideation identifies
   itself as a deterministic baseline and does not remove defeated ideas.
7. **Do not claim current CI/PR coverage for the handoff branch.** No open PR
   or Actions run was found for it, and no live Jenkins run was found. The
   three untracked root-level retrieval packets were deliberately excluded;
   decide their disposition before creating the final PR.
8. **Assignment deadline is not stated in the inspected PDFs or repository
   records.** The rubric deducts 10 marks for repository changes after the
   deadline. Confirm the deadline before further edits/commits; do not
   backdate or rewrite history. This report was created because the user
   explicitly requested it.
9. **Secrets and local files:** `.env`, `idea_validator.db`, and `models/` are
   ignored locally; `.env` and model weights are not present in this checkout.
   The database contents were not inspected. Continue to keep credentials,
   personal data, and model weights out of Git.

## 7. Prioritized implementation roadmap

1. **Confirm deadline and authorized staging cluster.** Do not mutate the
   currently mismatched context. Arrange a target with working metrics-server,
   NetworkPolicy enforcement, registry access, and secrets.
2. **Secure the official adapter and finalize scorer behavior.** Integrate the
   adapter, establish the required no-cost hosted fallback/comparison, and
   demonstrate score citations plus deterministic verdict behavior.
3. **Close M11 evidence gap.** Build a separate human-reviewed verdict
   calibration set, calculate baseline/tuned confusion matrices, and document
   the example and trade-offs.
4. **Complete technical gaps:** create the reviewed v4 scorer set and adapter;
   replace the orchestrator placeholder; add the ingestion Job/CronJob; finish
   M7 monthly trend labels; make Skeptic rejection evidence-operative; and add
   current M13 evaluation/metrics evidence.
5. **Resolve evaluation criteria:** confirm the 20-query requirement; if a new
   query is needed, create a new evaluation version. Preserve all frozen
   source-derived artifacts and test retrieval improvements separately.
6. **Run current QA/CI and platform acceptance:** all tests, image scans,
   manifests, K8s readiness, policy probes, HPA metrics, rollout/rollback,
   Jenkins success/failure, and current end-to-end trace.
7. **Finalize documentation and handoff:** reconcile roadmaps/manifests,
   create the ≤10-page PDF and complete screenshots, open a reviewed PR, sign
   the contribution table, and rehearse the demo.

## 8. Final submission-readiness checklist

- [ ] Confirm submission deadline and ensure no prohibited post-deadline
      changes are made.
- [ ] Create a reviewed release PR from the complete, tested worktree; verify
      both members' review/contributions and protected branch settings.
- [ ] Run current CI on that exact PR/commit and save green/failing evidence.
- [ ] Supply and verify the official QLoRA adapter; demonstrate model-backed
      scoring, citations, fallback, and deterministic final verdict.
- [ ] Complete the required base/fine-tuned/hosted comparison using only an
      approved no-cost option.
- [x] Add v4 scorer anchors and fictional worked examples for every score
      level; preserve the prior v3 rubric and evaluation evidence.
- [ ] Create and review v4 scorer labels, train/evaluate a matching adapter,
      and verify the live runtime uses the requested version.
- [ ] Build and evaluate the human-labelled M11 verdict set; include
      before/after confusion matrices and threshold rationale.
- [ ] Resolve the 20-query retrieval requirement without changing the frozen
      19-query/95-row evaluation.
- [ ] Complete the current Kubernetes demo: all pods ready, NetworkPolicy
      allowed/denied probes, HPA/metrics, rollout and rollback.
- [ ] Capture Jenkins success and blocking-failure runs.
- [ ] Complete M3/M4/M7/M8/M13 behavior and evidence identified above.
- [ ] Generate the final ≤10-page PDF and all one-line-captioned rubric
      screenshots; include limitations and reproducible commands.
- [ ] Obtain both team signatures and rehearse both members' demo/explanation.
- [ ] Verify no secrets, paid services, fabricated metrics, or unapproved data
      are included in the release.

## 9. Exact verification commands

Run these from the repository root in the appropriate environment. The test,
lint, UI, Compose-config, and acceptance-smoke commands below passed in clean
clones of the published handoff branch on 2026-12-09; the latest tip adds only
documentation changes. They are local evidence, not CI or release evidence.
The remaining commands are acceptance steps, **not claims that they have all
been run**.

### Local tests and configuration

```powershell
python -m pytest -q
python -m ruff check .
npm test
docker compose --env-file .env.example config --quiet
python scripts/smoke_compose.py --base-url http://127.0.0.1:8000 --timeout 180
```

The smoke command was run against an isolated local Compose project with
temporary credentials; that project and its volumes were removed afterward.
For a reproducible run, use a local-only `.env` and follow the README Docker
startup steps, then run the smoke command above. Do not reuse or remove a
different Compose project's volumes.

This smoke does not verify QLoRA inference, hosted-model fallback, Kubernetes,
or Jenkins. `scripts/smoke_test.py` remains the Kubernetes readiness script.

### Retrieval artifacts

These commands inspect/score the existing frozen annotations; do not run the
candidate generator or edit/relabel the frozen CSV. Compare scorer stdout with
the preserved JSON rather than overwriting it:

```powershell
python -m eval.retrieval.validate_review --csv eval/retrieval/source_derived/source-derived-review.csv
python -m eval.retrieval.score_review --csv eval/retrieval/source_derived/source-derived-review.csv --k 5
```

The 20-query fixture gate is separate and does not replace the source-derived
human review:

```powershell
python -m eval.retrieval.evaluate --cards eval/retrieval/cards.json --queries eval/retrieval/queries.jsonl
```

### Fine-tuning dataset and scorer

The following preparation command writes generated split files; use a
separate output directory and do not overwrite reviewed data. Live model
evaluation requires the missing adapter, its config, and an appropriate
runtime/GPU:

```powershell
python jobs/finetune/prepare_dataset.py --input eval/scorer-labelled-set.jsonl --output-dir jobs/finetune/prepared-audit
python -m pytest -q tests/test_scorer.py tests/test_scorer_model_backend.py
```

The recorded official train/evaluate commands and artifact hashes are in
`docs/submission-evidence-2026-12-06.md`; the referenced run directory is not
present in this checkout.

### Kubernetes acceptance — intended staging context only

Read-only status checks on `idea-lab-p7` passed for its existing workloads,
but that context's layout differs from the repository and it is not confirmed
as the intended target. Do not apply manifests or run mutating
rollout/rollback commands there unless its ownership and target scope are
explicitly confirmed. Run from the documented Git Bash/WSL/Linux environment
after target approval:

```bash
kubectl config current-context
kubectl get pods -n idea-validator -o wide
kubectl get hpa -n idea-validator
kubectl top nodes
kubectl top pods -n idea-validator
python scripts/smoke_test.py
python scripts/test_network_policy.py
kubectl rollout status deployment/gateway -n idea-validator
# After a controlled staging rollout only:
kubectl rollout undo deployment/gateway -n idea-validator
```

### Git handoff checks

```powershell
git status --short --branch
git diff --check
git --no-pager log --oneline origin/main..HEAD
```

The original audit was read-only. Subsequent handoff documentation was pushed
at the user's request; the frozen evaluation remains unchanged. Do not include
the untracked root-level retrieval packets in a future release without review.

## 10. Final assessment and next three tasks

**The project is not functionally complete or ready for submission.** Its core
heuristic-mode flow and frozen retrieval evaluation are real and locally
verified, but mandatory model, verdict-calibration, Kubernetes, CI/CD, and
submission evidence remains incomplete. The most important next tasks are:

1. **Confirm the deadline and an authorized Kubernetes staging target, then
   complete the current cluster demo** (readiness, NetworkPolicy, HPA/metrics,
   rollout/rollback).
2. **Obtain the official adapter and finish M10** (live QLoRA scorer,
   no-cost hosted fallback/comparison, citation and deterministic-verdict
   checks).
3. **Build the human-reviewed M11 verdict set and publish before/after
   confusion matrices**, then include the results in the final report.

The frozen 19-query retrieval review should remain unchanged. After the above,
resolve the separate 20-query rubric question, complete the remaining module
and Jenkins evidence, and obtain both members' submission sign-off.

## Transfer verification update — 2026-12-09

The source-derived evaluation branch is published at
`890097f0387598a4806f1e585bc6646b0cd7b931`. Fresh handoff clones at
`687dbfe` and `9504992` passed 292 Python tests, Ruff, 9 UI tests, and Compose
configuration validation; the isolated heuristic-mode Compose smoke passed
at `687dbfe` after gateway health. The smoke completed profile save,
five-result Discover, repeatable six-dimension Validate with a deterministic
verdict, and trace retrieval. A fresh clone of handoff tip `9ae4eac` was clean;
subsequent handoff commits changed documentation only. Use the remote branch
ref for the current tip.

This confirms the repository handoff, not full project completion. The
official adapter and raw training/evaluation run artifacts are still absent
locally and remotely; the QLoRA branch contains its evidence documentation but
no adapter or run directory. The clean-clone smoke therefore used the
heuristic scorer. A read-only inventory found a mismatched Kubernetes workload
and no metrics API; no target-cluster rollout or policy test was attempted.
There is no current Jenkins run or GitHub Actions run for the handoff branch.
Hosted-model comparison, verdict calibration, final submission artifacts,
and team sign-offs remain outstanding. See
[`LAPTOP_HANDOFF.md`](./LAPTOP_HANDOFF.md) for the exact clone and setup
instructions.
