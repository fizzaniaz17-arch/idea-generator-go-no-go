# Idea Generator with Go / No-Go

**Submission report — 2026-12-09 (unsigned sign-off draft)**<br>
**Status: DEMO REHEARSAL READY; NOT READY FOR FINAL SIGN-OFF.** All 24 verdict-calibration approvals and their official validation are included in `main` through PR #73, merged as `a406d671fe2c1d3f7e4a4ba25a79dae6b37c172e`. Live Jenkins evidence and genuine PDF signatures are still pending; neither may be fabricated. The local Compose demo path passed again on 2026-12-09.

Official RTX 5060 QLoRA training/3-way evaluation, two retained UI screenshots, historical isolated Minikube (`friend-k8s`) verification, and team contribution approvals are documented. Fizza Fatima and Hamza Ahmad confirmed their contributions and joint final-review approval on 2026-12-05. The team approval record is not a cryptographic signature.

## 1. Project overview

The project is a multi-service application for helping students discover and
validate software project ideas. It gathers public evidence, produces six
rubric-based dimension scores, and uses a deterministic verdict engine for
GO, PIVOT, NO-GO, or INSUFFICIENT EVIDENCE. A language model does not make the
final decision.

## 2. Architecture and user workflow

The FastAPI gateway provides account/profile management, Discover and Validate
workflows, run progress and traces, evidence-backed verdicts, challenges,
what-if versions, history, and comparison. Supporting services provide
knowledge-base retrieval, ideation, scoring, verdict calculation, claim
guardrails, controlled fetching, and AgenticOps. PostgreSQL and Redis support
persistence and caching. Docker Compose and Kubernetes manifests are included.

The workflow is: save a student profile; discover or submit an idea; retrieve
evidence; score demand/pain, competition, differentiation, feasibility, risk,
and learning fit; then apply deterministic gates, weights, and thresholds.
Missing information is represented as unknown or low-confidence input rather
than invented evidence.

## 3. Data and retrieval

The checked-in snapshot contains 1,500 cards from Product Hunt (1,302), GitHub
(100), and Hacker News (98). The KB provides filtered retrieval with ranking
and reranking. Its existing 20-query synthetic benchmark is useful as an
implementation regression, not as evidence of real-user search quality.

An AI-assisted exploratory review of the snapshot returned macro Precision@5
0.42 and nDCG@5 0.784 over 20 synthetic fixture queries. The ratings were
assigned from captured snapshot text; live source pages were not fully checked.
These metrics are not independent human judgments and do not establish
real-user retrieval quality. The frozen source-derived review set contains 19
approved queries and 95 top-five candidates in
[`source_derived/source-derived-review.csv`](../eval/retrieval/source_derived/source-derived-review.csv).
The query decisions, including one rejected query, are retained in the adjacent
decision log. All 95 candidate annotations are complete and strict validation
passed. The final macro P@5 is 0.3895 and macro nDCG@5 is 0.8951; `source-q007`
has no relevant candidate in its retrieved top five. The preserved raw score
and detailed per-query analysis are
[`source-derived-score.json`](../eval/retrieval/source_derived/source-derived-score.json)
and
[`retrieval-error-analysis.md`](../eval/retrieval/source_derived/retrieval-error-analysis.md).
Evidence excerpts were checked against the captured corpus snapshot; live
source pages were not independently revisited for this review. These results
measure retrieval only and do not establish end-user search quality or
go/no-go prediction quality. The older root-level 20-query/100-candidate
packet is a separate earlier handoff and must not be used as the final
frozen-set evaluation.

## 4. Scoring model and verdict

The scorer dataset contains 384 synthetic records for 64 idea scenarios. Its fixed idea-level split has 306 training records and 78 held-out records; all 78 held-out labels were reviewed, with no idea leakage. Official RTX 5060 QLoRA training and a 3-way comparison are recorded in [`submission-evidence-2026-12-09.md`](./submission-evidence-2026-12-09.md) (superseding the earlier December 6 run whose adapter files were absent from the checkout).

On those 78 reviewed synthetic examples, valid JSON increased from 17/78 (21.79%) for base `TinyLlama-1.1B` to 76/78 (97.44%) for the RTX 5060 QLoRA adapter (conditional MAE `0.0000` on the 76 valid outputs, 100.00% evidence-ID precision), compared against 73/78 (93.59%) valid JSON and MAE `0.6644` for the larger open-model reference `qwen2.5:7b` run locally via Ollama's OpenAI-compatible API (`cost_per_score_usd: null`). Two explicit `demand_pain` non-improvement failure cases are documented where 6 evidence IDs exhausted `max_new_tokens=128` before closing JSON. The small synthetic evaluation set does not establish real-world generalization.

The final verdict remains deterministic (`services/verdict/src/engine.py`). The scorer runtime supports retry-once on malformed output plus a configurable OpenAI-compatible fallback (`HostedFallbackScorer`), and enforces official training mode, pinned base revision, rubric version, and adapter SHA-256 verification. The trained adapter is staged locally (gitignored) in `models/adapter/` and verified end-to-end with `gateway` (`tinyllama-qlora@fe8a4ea1ffed`). For M11 calibration, [`jobs/evaluation/evaluate_verdict.py`](../jobs/evaluation/evaluate_verdict.py) evaluates the 24-row [`eval/verdict-calibration-draft.jsonl`](../eval/verdict-calibration-draft.jsonl) dataset. All 24 rows are marked human-reviewed; strict official evaluation reports 24/24 predictions matching the expected verdicts (accuracy 1.0000, macro F1 1.0000). cal-04 (differentiation 3.5) predicts GO; cal-15 (differentiation 2.0) predicts NO-GO. These are verdict-calibration results, not retrieval metrics or proof of real-world performance.

## 5. Verification

Local checks run on 2026-12-09 (branch `feat/complete-gpu-qlora-and-gaps`):

- Python: **328 tests passed** (including M3 orchestrator state machine/retries/budget/replay, M7 monthly niche trends, M8 operative Skeptic, M10 retry + hosted fallback, M11 verdict calibration guard, and K8s manifest tests); Ruff passed; 9 UI tests passed.
- Verdict calibration: `python -m jobs.evaluation.evaluate_verdict --input eval/verdict-calibration-draft.jsonl --official` passed with **24 rows, 24 human-reviewed, baseline accuracy 1.0000, and macro F1 1.0000**. The updated calibration and verdict-engine test modules passed **19 tests** on Python 3.14.6. No retrieval metrics were calculated in this validation.
- Latest UI checks on `feat/final-submission-ui-polish`: `npm run test:ui` passed **10 browser tests**, including quick navigation and narrow-screen layout.
- Latest Compose smoke on the running local project: after rebuilding the gateway from this branch, `scripts/smoke_compose.py --base-url http://127.0.0.1:8000 --timeout 180` saved a profile, returned five Discover ideas, produced deterministic six-dimension Validate results, and retrieved the run trace. This used the heuristic scorer; it does not establish a QLoRA-backed run or current Kubernetes deployment.
- Retrieval gates: `validate_review` passed (19 queries / 95 labels); `eval.retrieval.evaluate` passed (`Recall@5=1.0`, `MRR@5=1.0` on the 20-query fixture).
- Docker & Compose: all 10 service images built (`idea-validator/<service>:v1.0.0`) and Compose configuration validation passed. A final heuristic-mode rerun saved a profile, returned five Discover ideas, produced deterministic six-score Validate output with `INSUFFICIENT_EVIDENCE`, and retrieved the run trace.
- UI evidence: two retained screenshots, [`idea-generator-home.png`](./idea-generator-home.png) and [`idea-generator-validation.png`](./idea-generator-validation.png); latest quick-navigation and responsive behavior are covered by the 10 passing browser tests above.
- Kubernetes (`friend-k8s` Minikube + Calico CNI + `metrics-server`, documented in [`k8s-verification-evidence-2026-12-09.md`](./k8s-verification-evidence-2026-12-09.md)): 10/10 pod readiness probes passed, Calico NetworkPolicy denied `gateway` egress and allowed `tools` egress to `api.github.com:443`, `retrieval-verdict-eval` Job completed (`1/1`), `ingestion-schedule` CronJob created, live `kubectl top` + HPA CPU targets observed (`gateway 3%/70%`, `scorer 2%/70%`, `verdict 2%/70%`), and controlled `gateway` rollout + `kubectl rollout undo` restored `v1.0.0`.

PR #68 through PR #73 are merged to `main`. PR #69 and PR #70 passed the
`test`, 10 Docker image builds, and SonarCloud checks; PR #71 passed its test
and 10 Docker image checks. PR #73 passed its `test`, 10 Docker image checks,
and SonarCloud analysis before merge. PR #73 merge commit is
`a406d671fe2c1d3f7e4a4ba25a79dae6b37c172e`. These GitHub checks are not
Jenkins execution evidence.

## 6. Deployment and operational evidence

Historical local-cluster evidence in
[`validation-evidence.md`](./validation-evidence.md) records a 10/10 service
readiness smoke test, blocked gateway egress / allowed tools egress, and a
controlled gateway rollback in December 2026. These results are historical
and do not verify the currently configured cluster.

The latest local Compose smoke used the already-running Compose project and
heuristic scorer after rebuilding its gateway from the current feature branch.
It passed profile save, five-result Discover, deterministic six-dimension
Validate, and trace retrieval. The smoke creates a synthetic account and run
in the existing local database; no volumes were deleted. This is not a
QLoRA-backed run and does not verify Kubernetes behavior.

The currently configured Kubernetes context is `idea-lab-p7`, but its active
workload layout differs from this repository's manifests, so no rollout,
NetworkPolicy probe, or other cluster mutation was performed. Read-only checks
show the Metrics API is unavailable (`kubectl top` fails) and the gateway HPA
cannot fetch pod CPU metrics (`<unknown>/70%`); autoscaling is therefore not
verified. Jenkins success/failure runs, current target-cluster readiness,
NetworkPolicy behavior, rollout/rollback, live metrics scraping, and a
model-backed end-to-end trace still need evidence.

## 7. Responsible-use and team records

The repository includes an AI-usage log and design decision records. Data
collection uses public sources and a controlled tools service; no credentials
or model weights should be committed. Fizza Fatima and Hamza Ahmad confirmed
their respective contributions and joint final-review approval on 2026-12-05;
their recorded approval is available in
[`contributions.md`](./contributions.md). Rehearse the final demo and preserve
the approved report with the final submission package.

## 8. Remaining requirements before final submission

1. Run the Jenkins pipeline on the actual authorized Jenkins service and preserve its genuine console log or screenshots. No Jenkins URL or credentials are configured in this workspace, and no live Jenkins run is claimed. The Jenkinsfile also requires an agent with registry access, `IMAGE_PREFIX`, and authorized Kubernetes deployment credentials. GitHub Actions results do not substitute for this evidence.
2. Obtain genuine signatures from Fizza Fatima and Hamza Ahmad, then replace the unsigned PDF draft with a signed final PDF. Their recorded team approval is not itself a signature; signature fields must remain blank until they sign.

The application is ready for demo rehearsal based on the local Compose smoke described above. Demo readiness does not resolve either sign-off requirement.
