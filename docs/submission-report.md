# Idea Generator with Go / No-Go

**Submission report draft — 2026-12-09 (updated after GPU QLoRA, K8s & module completion)**<br>
**Status: PR #68 merged into `main`; team approvals recorded, final PDF and Jenkins evidence pending.**
Official RTX 5060 QLoRA training/3-way evaluation, live QLoRA-backed Compose smoke, 6 UI screenshots, and isolated Minikube (`friend-k8s`) verification are complete on merged commit `3da4043`. Fizza Fatima and Hamza Ahmad confirmed their contributions and joint final-review approval on 2026-12-05. Human approval of two held duplicate-gate scenarios, live Jenkins evidence, and the final PDF remain pending.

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

The final verdict remains deterministic (`services/verdict/src/engine.py`). The scorer runtime supports retry-once on malformed output plus a configurable OpenAI-compatible fallback (`HostedFallbackScorer`), and enforces official training mode, pinned base revision, rubric version, and adapter SHA-256 verification. The trained adapter is staged locally (gitignored) in `models/adapter/` and verified end-to-end with `gateway` (`tinyllama-qlora@fe8a4ea1ffed`). For M11 calibration, [`jobs/evaluation/evaluate_verdict.py`](../jobs/evaluation/evaluate_verdict.py) and the 24-row [`eval/verdict-calibration-draft.jsonl`](../eval/verdict-calibration-draft.jsonl) dataset contain 22 approved rows and two held duplicate-gate rows (`cal-04` and `cal-15`) awaiting team resolution.

## 5. Verification

Local checks run on 2026-12-09 (branch `feat/complete-gpu-qlora-and-gaps`):

- Python: **328 tests passed** (including M3 orchestrator state machine/retries/budget/replay, M7 monthly niche trends, M8 operative Skeptic, M10 retry + hosted fallback, M11 verdict calibration guard, and K8s manifest tests); Ruff passed; 9 UI tests passed.
- Retrieval gates: `validate_review` passed (19 queries / 95 labels); `eval.retrieval.evaluate` passed (`Recall@5=1.0`, `MRR@5=1.0` on the 20-query fixture).
- Docker & Compose: all 10 service images built (`idea-validator/<service>:v1.0.0`), Compose configuration validation passed, and `scripts/smoke_compose.py` passed end-to-end against the live RTX 5060 QLoRA scorer (`UPSTREAM_TIMEOUT_SECONDS=45`).
- UI Screenshots: 6 end-to-end screenshots captured via Playwright in [`docs/screenshots/`](./screenshots/).
- Kubernetes (`friend-k8s` Minikube + Calico CNI + `metrics-server`, documented in [`k8s-verification-evidence-2026-12-09.md`](./k8s-verification-evidence-2026-12-09.md)): 10/10 pod readiness probes passed, Calico NetworkPolicy denied `gateway` egress and allowed `tools` egress to `api.github.com:443`, `retrieval-verdict-eval` Job completed (`1/1`), `ingestion-schedule` CronJob created, live `kubectl top` + HPA CPU targets observed (`gateway 3%/70%`, `scorer 2%/70%`, `verdict 2%/70%`), and controlled `gateway` rollout + `kubectl rollout undo` restored `v1.0.0`.

GitHub Actions has both successful and failed historical PR checks. The
successful latest run for PR #67 is
[run 95](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/actions/runs/47683953590).
A failed platform PR check is
[run 62](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/actions/runs/47536631570).
The latest recorded CI run predates the published handoff branch. The handoff
branch has local test evidence but no new GitHub Actions run recorded yet.

## 6. Deployment and operational evidence

Historical local-cluster evidence in
[`validation-evidence.md`](./validation-evidence.md) records a 10/10 service
readiness smoke test, blocked gateway egress / allowed tools egress, and a
controlled gateway rollback in December 2026. These results are historical
and do not verify the currently configured cluster.

An isolated local Compose acceptance workflow has now passed in heuristic mode. The
test project and its named volumes were removed afterward. This is not a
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

## 8. Required completion before final submission

1. Team members review and approve `eval/verdict-calibration-draft.jsonl` (marking `human_reviewed: true` after verifying labels) and run `python -m jobs.evaluation.evaluate_verdict --official`.
2. Decide whether the frozen 19-query source-derived retrieval set needs a 20th approved query in a separate versioned run (do not alter `eval/retrieval/source_derived/`).
3. Open/review PR on GitHub so `pr-checks.yml` runs on the updated branch, capture live Jenkins run, sign `docs/contributions.md`, and export the final ≤10-page PDF report.
