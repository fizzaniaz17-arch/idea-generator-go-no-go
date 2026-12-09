# Idea Generator with Go / No-Go

**Submission report draft — 2026-12-09**<br>
**Status: not final.** Live adapter inference, current target-cluster evidence,
and team sign-offs are still pending. An isolated local Compose smoke passed
with the heuristic scorer; it does not verify QLoRA deployment.
This draft deliberately distinguishes implementation and historical results
from checks that were not run in the current environment.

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

The scorer dataset contains 384 synthetic records for 64 idea scenarios. Its
fixed idea-level split has 306 training records and 78 held-out records; all 78
held-out labels were reviewed, with no idea leakage. Official QLoRA training
and a base-model comparison are recorded in
[`submission-evidence-2026-12-06.md`](./submission-evidence-2026-12-06.md).

On those 78 reviewed synthetic examples, valid JSON increased from 18/78 for
the base model to 76/78 for the fine-tuned model. The reported fine-tuned MAE
of 0.0000 is conditional on those 76 valid outputs, not all 78. The small
synthetic evaluation set does not establish real-world generalization. A
hosted-model comparison has not been run.

The final verdict remains deterministic. An optional scorer runtime now checks
the official training mode, pinned base revision, and adapter hash, and the
gateway forwards idea/profile context and verified evidence text. The adapter
artifact is not present in this checkout, so no application-level model
inference or deployment is claimed. The default scorer remains the heuristic
backend until the artifact is supplied and a live run is verified.

## 5. Verification

Local checks run on 2026-12-09:

- Python: 292 tests passed; one existing Starlette deprecation warning.
- Ruff: passed.
- Browser/UI: 9 tests passed.
- Docker Compose configuration validation: passed.
- Scorer Docker image: built and imported in heuristic mode. This did not load
  the QLoRA adapter or test the full multi-service stack.
- Isolated Compose acceptance smoke: all seven required services became
  healthy; profile save succeeded, Discover returned five ideas, repeated
  Validate requests returned identical six-dimension scores and the
  `INSUFFICIENT_EVIDENCE` verdict, and the run trace was available. This used
  `heuristic-scorer@v1`, not the QLoRA adapter.
- After the Compose smoke exposed missing gateway ideation-service
  configuration, `IDEATION_URL` was added to Compose, `.env.example`, and the
  Kubernetes application ConfigMap. The targeted manifest suite passes
  (7 tests), and Compose configuration validation passes.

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
or model weights should be committed. The
[`contributions.md`](./contributions.md) table intentionally has pending
member sign-offs. Team members must confirm contributions, review the final
demo, and approve this report before submission.

## 8. Required completion before final submission

1. Provide the official adapter and verify an integrated, evidence-cited
   Discover/Validate workflow while retaining deterministic verdict behavior.
2. Obtain access to the intended Kubernetes staging context and capture
   current readiness, NetworkPolicy, rollout/rollback, and metrics evidence;
   also capture Jenkins runs. The local heuristic-mode Compose smoke is
   complete, but does not replace these checks.
3. Complete any required hosted-model comparison only with an approved,
   no-cost method.
4. Capture the remaining required UI screenshots, confirm the contribution
   table, and obtain team approval for the final report.
