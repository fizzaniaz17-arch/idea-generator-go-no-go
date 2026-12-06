# Fine-tuning and submission evidence — 2026-12-06

## Dataset and human review

The official source is `eval/scorer-labelled-set.jsonl`. It contains 384
synthetic annotation records for 64 idea scenarios, with one record per idea
and scoring dimension. The fixed idea-level split contains 306 training records
across 51 ideas and 78 held-out records across 13 ideas. Each idea has all six
rubric dimensions; the train and test idea IDs are disjoint.

Merged PR #63 records personal approval of all 78 held-out labels. Those rows
have `human_checked=true`; all 306 training rows remain unchecked. Human
review confirms the annotations, not real-world market demand or validation.
The source JSONL and canonical training CSV were checked for matching records
and review/split values during this laptop inspection.
The source JSONL SHA-256 recorded with the official run was
`d7fd266e99757ebabc5eeb132fb3f9242d0f3dbfd13c97a159bab4418c904389`.
The isolated branch's generated `train.jsonl`, `test.jsonl`, and manifest
reproduce the assigned split exactly: 306/78 records, 51/13 ideas, 0/306 and
78/78 reviewed rows, six dimensions per idea, and no idea leakage. The prepared
held-out JSONL SHA-256 is
`0513dabc9693244ebbc42d2b82d9f8377a3333cb8d46eb024100c485e521d3be`.

## Pipeline

The fine-tuning pipeline validates annotation JSONL against the scoring
dimensions, rubric version, evidence references, provenance, and idea-level
split assignments. `prepare_dataset.py` writes train/test JSONL and a manifest;
`train.py` accepts the prepared training file and manifest. PR #64 adds a
trainer preflight that verifies the actual prepared `test.jsonl`, its manifest
counts and idea IDs, and the actual human-reviewed row count before loading
model weights. Provisional synthetic training uses a separate output directory
and is not official evaluation.

At training time, the original local checkout was `main` at
`69f331a6de1e24258d8a3cfedd8c2700f8e6956e`. The experiment worktree used PR #64
head `0e081fb98f903363a7493bf4fcf6f9ff1f897281`, and the exact prepared
train/test files and manifest were verified there before model loading. PR #64
was later merged into `main`; the current remote main head is
`c17e0dcaf991706733fcffc35e2900bc076b0ca0`, whose history contains the PR #64
preflight and PR #65 provenance/threshold commits. PR #65 (head
`c69d9141072b1823d2025435e52992cf7413709e`) was merged on 2026-12-06. The
original local `main` checkout remains at its earlier commit and was not changed
by this work.

The official run was performed on
`experiment/official-qlora-2026-12-06`, based at the time on
`0e081fb98f903363a7493bf4fcf6f9ff1f897281`. It adds non-lowerable 300/60
CLI/API floors, an optional NF4 QLoRA path, short-run loss/gradient/update
checks, run metadata, and adapter/data provenance checks before evaluation.
Focused tests, Ruff, CUDA/NF4 and paged-optimizer smoke checks, the genuine
feasibility step, full training, and provenance-checked evaluation completed.
PR #66 was merged at head `ee42cf42b651001a0517a8a245c241a4eb3b3417`; its CI
checks passed. At the time this training evidence was recorded, the experiment branch had five
follow-up commits beyond remote `main`: `1c84014268ba4bd8bce210603ac4f490553ce24f`,
`7611cb9bf2bf7698409e35d01322c7ca01db47bc`,
`76078e33f286a2449816ad2a2c5312bba20ced55`,
`0ad4014c10b0019b0b977a2a990dbc8d4d64f720`, and
`05587767a4d6ab1645e23abd8ff2dcb20f4688a2`. These follow-up commits are not
in `main`; full CI has not run on them. Local verification reported 264 Python
tests passing and Ruff passing. Subsequent retrieval-review workflow and
submission-documentation updates are also branch-local; their focused review
tests and validators pass, but full CI has not run on those updates.

PR #67 is open. Its first CI run passed the Python test job and all ten Docker
builds, while SonarCloud reported path-handling and complexity findings in the
new retrieval-review utilities. Those findings were addressed by constraining
review file paths to the repository and extracting focused validation helpers;
the latest local run passed 272 Python tests and Ruff. SonarCloud and full CI
must pass on the follow-up commit before merge.

## Model configuration

The existing documented setup is TinyLlama
`TinyLlama/TinyLlama-1.1B-Chat-v1.0`, FP16 base weights, LoRA rank 8, alpha 16,
dropout 0.05, batch size 1, gradient accumulation 8, gradient checkpointing,
512-token maximum length, three epochs, and AdamW. This 16 GB-VRAM setup is not
silently changed.

The completed experimental QLoRA configuration used NF4 4-bit base weights,
double quantization, FP16 compute, LoRA, gradient checkpointing, batch size 1,
and a paged 8-bit optimizer. It is reported separately from the original FP16
LoRA configuration; the documented setup was not silently changed.

## Environment investigation

- Windows 11 Pro; Intel i7-11850H; 15.72 GiB RAM, 5.51 GiB available at the
  latest check.
- NVIDIA RTX A2000 Laptop GPU, compute capability 8.6; 4096 MiB total, 3965
  MiB free before CUDA initialization; NVIDIA driver 596.71, reporting CUDA
  13.2.
- Python 3.11.9 is used in an isolated virtual environment; the machine's
  Python 3.14.7 and 3.15.0 installations remain separate.
- The system drive had 61.4 GiB free before model download and training.
- Installed isolated stack: PyTorch 2.7.1+cu128 (CUDA runtime 12.8),
  Transformers 4.52.4, PEFT 0.15.2, Accelerate 1.7.0, bitsandbytes 0.50.2,
  Safetensors 0.8.0, Hugging Face Hub 0.36.2, and Tokenizers 0.21.4.
- CUDA initializes on the SM86 GPU and PyTorch includes `sm_86`. At the start
  of the smoke test, 3,458,465,792 bytes (about 3,299 MiB) were free out of
  4,294,508,544 bytes (4,096 MiB). A small NF4 forward/backward kernel test and
  a paged AdamW 8-bit update both passed. This validates the software kernels,
  not TinyLlama's peak training memory.
- Official bitsandbytes documentation currently lists Windows x86-64 CUDA
  wheels targeting SM86 and NF4 support from compute capability 6.0; this is
  platform-level compatibility evidence. NF4 and paged-optimizer smoke tests
  passed on this laptop; the actual full-run peak memory is recorded below.

## Tests and CI evidence

- In the isolated worktree, Ruff passed; 62 focused fine-tuning, dataset,
  annotation, and provisional-evaluation tests passed. After the final
  checkpointing/warmup correction, the 27 pipeline and provisional tests were
  rerun and passed.
- Merged PR #63 reports 28 targeted Python tests passing, including CSV/JSONL
  parity and the approved held-out annotations.
- PR #64's latest check runs passed the test job, ten Docker builds, and
  SonarCloud analysis. Its PR description reports 235 Python tests, 9 UI
  tests, Ruff, SonarCloud, and 10 Docker builds passing.
- PR #65 (head `c69d9141072b1823d2025435e52992cf7413709e`) was merged on
  2026-12-06. Its threshold/provenance changes complement PR #64's actual
  held-out-file preflight.
- Existing `docs/validation-evidence.md` and
  `jobs/finetune/evidence/dataset-validation-f99c942-2026-12-06.json` describe
  earlier snapshots and are superseded on review status by merged PR #63 and
  the current source JSONL verification.

## Actual training status

The pinned TinyLlama revision was downloaded only after the CUDA/NF4 and paged
optimizer smoke tests passed. An initial one-step attempt exposed that
`Trainer` reset checkpointing to reentrant mode; the next exposed that a
one-step 5% warmup yields a zero learning rate. Both were fixed in the isolated
trainer. A final genuine QLoRA feasibility step then completed on the official
training split (300 fit rows and 6 internal validation rows, all from the
306-record training split): finite loss `1.6987`, finite gradient norm
`1.5027`, and LoRA parameters changed. The optimizer step took `8.5161` seconds.
This is a feasibility adapter, not a completed full training run or evaluation.

The feasibility adapter and metadata are in
`jobs/finetune/runs/official-qlora-feasibility-step-2026-12-06/`. Its adapter
SHA-256 is
`50078757b3055689920e3a923342155a85ad2434bdf87cdd08e9251c25d15c7e`.
Configuration metadata marks it `training_mode=feasibility`, so official
evaluation correctly rejects it.

The full official QLoRA run completed in
`jobs/finetune/runs/official-qlora-full-2026-12-06/`. It used the same prepared
split, the pinned base revision
`fe8a4ea1ffedaf415f4da2f062534de366a451e6`, NF4 with double quantization and
FP16 compute, LoRA rank 8 / alpha 16 / dropout 0.05, batch size 1, gradient
accumulation 8, gradient checkpointing, paged AdamW 8-bit, sequence length
512, and three epochs. The trainer completed 114 optimizer steps in
`560.6137` seconds, with 114 finite training-loss records and three finite
internal validation-loss records (six examples drawn only from the training
split). No held-out labels were used for training or model selection.

Command:

```powershell
C:\Users\mmube\AppData\Local\idea-generator-qlora-py311\Scripts\python.exe -u -m jobs.finetune.train --train-file jobs/finetune/prepared/train.jsonl --output-dir jobs/finetune/runs/official-qlora-full-2026-12-06 --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 --device cuda --qlora-4bit --epochs 3 --learning-rate 0.0002 --gradient-accumulation-steps 8 --minimum-train-examples 300 --max-length 512 --max-target-tokens 224 --gradient-checkpointing
```

The final adapter SHA-256 is
`1d45cfccce68f9f45087a40a1cb5eb51816f82337f985d608e278a7b4907a581`.
This is the hash of the adapter directory contents; the
`adapter_model.safetensors` file SHA-256 is
`99b9f9b4ae8f6bc87d9336129d065065ad9e28ddb1a64399e911f913fab53d58`.
Training provenance records base commit
`0e081fb98f903363a7493bf4fcf6f9ff1f897281` plus the uncommitted experiment
source patch SHA-256
`4bc9b7d6a7dd8ec1980bff03c7dc17f44eb1f30ce27c1abc82d5a81f8bfc4574`.
The training configuration SHA-256 is
`6e6bad6ea3b16efef4e6ab93003b88bceeaf04afeb720390637679c07f1ef71b`;
the embedded training provenance SHA-256 is
`7e1830e0154800c210d7c063c110575c1ac176409b024fbaeb79b94dad4e9f2e`.
The run monitor recorded peak GPU use of 1,685 MiB (2,281 MiB free), a peak
temperature of 68 C, and a minimum 3,890,328 KiB of available system RAM.
Training completed without CUDA OOM or low-memory stop.

The adapter provenance and dataset hashes have been verified against the
actual artifact and prepared files. Base-vs-fine-tuned evaluation completed on
the exact same 78 reviewed held-out records with deterministic decoding,
`max_new_tokens=128`, the same prompt/rubric, and the same NF4 base revision.
The report is
`jobs/finetune/runs/official-qlora-full-2026-12-06/evaluation.json`;
evaluation took `666.75` seconds.
The evaluation report SHA-256 is
`4a01383626099b07aa2cfecfbf54c9df4f4158a46613d3e971438efa29cee962`.

Evaluation command:

```powershell
C:\Users\mmube\AppData\Local\idea-generator-qlora-py311\Scripts\python.exe -u -m jobs.finetune.evaluate --test-file jobs/finetune/prepared/test.jsonl --base-model TinyLlama/TinyLlama-1.1B-Chat-v1.0 --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 --adapter jobs/finetune/runs/official-qlora-full-2026-12-06/adapter --training-config jobs/finetune/runs/official-qlora-full-2026-12-06/training_config.json --output jobs/finetune/runs/official-qlora-full-2026-12-06/evaluation.json --device cuda --minimum-human-checked 60 --max-new-tokens 128
```

| Metric | Base model | Fine-tuned QLoRA |
|---|---:|---:|
| Valid JSON outputs | 18/78 (23.08%) | 76/78 (97.44%) |
| MAE, among valid outputs only | 1.3333 (18 outputs) | 0.0000 (76 outputs) |
| RMSE, among valid outputs only | 1.9437 (18 outputs) | 0.0000 (76 outputs) |
| Within one point, among valid outputs | 83.33% | 100.00% |
| Evidence-ID precision | 93.33% (14/15) | 100.00% (71/71) |

The reported MAE/RMSE denominators differ because invalid outputs are excluded;
the base model produced 60 invalid outputs and the adapter produced 2. Thus the
zero MAE is conditional on 76 parseable predictions, not a perfect 78/78
result. These 78 synthetic examples are a small held-out set, so results do
not establish real-world generalization; semantic overlap between quality
variants of related ideas was not separately audited. The report includes
per-dimension metrics and all comparison deltas; no metrics were tuned or
fabricated.

## Retrieval review and final local checks (2026-12-07)

The current branch is
`review/manual-retrieval-progress-2026-12-07` at
`d756e1025ac76d5d70ed4ad26a3d5bdea8b1e1aa`. The retrieval review CSV contains
100 populated labels: 42 explicitly approved by the user and 58 still
AI-assisted and unapproved. The overall score distribution is 57/42/1 for
0/1/2. Strict validation reports 100 completed labels and 20 queries, which
confirms structural completeness only; it does not establish human review.
The CSV differs from the committed baseline in 36 rows, with 64 unchanged.

The mixed-label real-corpus scoring run reports macro Precision@5 0.43 and
macro nDCG@5 0.7565; two queries have no relevant candidate in the retrieved
top five. Recall@5 is not computed because these labels do not establish
exhaustive corpus ground truth. The synthetic evaluator separately reports
Recall@5 1.0 and MRR@5 1.0 over its 20 fixture queries; this is not evidence of
real-corpus quality.

On the project virtual environment, `python -m pytest -q` passed 272 tests with
one existing Starlette deprecation warning, and `python -m ruff check .` passed
with Ruff 0.8.4. The UI suite passed all 9 tests after installing the locked
Playwright dependency. Docker Compose configuration validation passed; Docker
image builds were not run because the Docker daemon was unavailable. These are
local checks and do not replace CI.

The prepared training artifacts are present locally and are included in the
submission archive. The current tracked source JSONL hashes to
`61c7f1a3e9bf7a0c46f71db68092bf1c2bf013ebdaf08b57dea1e3e5c8f6e0c7`, which
differs byte-for-byte from the source hash recorded with the official run.
However, all 384 current source records exactly match the combined 306/78
prepared train/test records, and the prepared test JSONL hash matches the
recorded value. The `jobs/finetune/runs/` directory is absent from this
checkout, so the adapter and saved evaluation report hashes could not be
rechecked or included; the model-run metrics above remain documented historical
evidence, not a newly reproduced run.

## Completion-branch verification and acceptance status (2026-12-07)

This addendum supersedes the earlier branch-local test and review counts above.
The dedicated branch is `completion/verified-handoff-2026-12-07`, based on the
remote review branch. Its retrieval CSV contains 42 explicit user approvals
and 58 AI-assisted, unapproved labels. The strict validator reports 100
structurally complete labels across 20 queries; this is not evidence that all
100 were reviewed by a person. The automated screening output contains only
the 58 unapproved candidates (all categorized `obvious_mismatch`); its
ambiguous/promising shortlist is empty. These outputs are provisional
recommendations, not manual decisions.
The historical `batch-screening-assessments.jsonl` input still contains 94
machine assessments, including entries for 36 candidates later explicitly
approved by the user. The generator filters all 42 human-approved rows from
the current provisional CSV, summary, and shortlist; the historical input is
not itself a record of human decisions.

The prepared split was independently rechecked: 384 source records match the
combined 306 training and 78 test records exactly; 51 and 13 distinct ideas
respectively have no overlap. The prepared test file still hashes to
`0513dabc9693244ebbc42d2b82d9f8377a3333cb8d46eb024100c485e521d3be`.
This exact record/split match supports the content and split claims, but does
not erase the byte-level source-hash discrepancy or independently establish
which source bytes were used during the historical run. The missing adapter,
training configuration, provenance, saved evaluation JSON, and run logs mean
the original model run cannot be reproduced from this checkout.

### Current local checks

| Check | Result |
|---|---|
| `python -m pytest -q` | 278 passed; two deprecation warnings from the updated Starlette test client/AnyIO integration |
| `python -m ruff check .` | Passed |
| `python -m eval.retrieval.validate_review` | 100 completed, 0 pending, 20 queries; structural completeness only |
| `python -m eval.retrieval.score_review` | Mixed-label macro P@5 0.43 / nDCG@5 0.7565; two queries have no relevant top-five candidate; Recall@5 not computed |
| `python -m eval.retrieval.screen_review --force` | 58 unapproved candidates screened; 58 `obvious_mismatch`; no ambiguous/promising shortlist entries |
| `python -m pip_audit` | No known vulnerabilities after updating the isolated environment's pip to 26.3 |
| `python -m pip check` | No broken requirements |
| `npm test` | 9 passed |
| `npm audit --audit-level=low` | 0 vulnerabilities |
| `docker compose config --quiet` | Passed with a process-only, non-secret password placeholder |
| Kubernetes YAML parse | 7 files and 36 resource documents parsed |

The hash-pinned Python lock now uses FastAPI 0.140.0, Starlette 1.3.1, and
pytest 9.0.3 to address the prior Starlette/pytest advisories. Docker image
builds and live deployment were not verified: the Docker Linux engine is
unavailable. No Kubernetes context is available, so manifest parsing does not
establish a deployment, HPA scale-out, or live AgenticOps behavior. The optional
hosted evaluator is implemented and tested, but a live comparison is blocked
because no provider configuration is present; the historical adapter is also
unavailable.

### Acceptance status

| Area | Status | Evidence or limitation |
|---|---|---|
| Explicit retrieval decisions | Complete locally | 42 user-approved decisions retained; 58 labels remain AI-assisted and unapproved |
| Retrieval review structure | Complete | Strict validator passes; it checks structure, not human verification |
| Retrieval quality evidence | Partial | Captured snapshot and fixture queries only; mixed-label metrics are not a representative human benchmark |
| Prepared training data | Complete | 384 exact records, isolated 306/78 split, prepared test hash verified |
| Historical QLoRA artifact | Blocked | Adapter and saved run artifacts are absent; no claim of recovery or retraining |
| Hosted-model comparison | Implemented, live run blocked | Optional integration and tests exist; provider credentials/configuration are absent |
| Python/UI quality checks | Complete locally | 278 Python tests, Ruff, dependency audit, 9 UI tests, and npm audit pass |
| Docker/Kubernetes deployment | Partially verified | Compose configuration and static Kubernetes YAML pass; image builds and cluster deployment are unavailable |
| Completion handoff | Branch-local | Changes are confined to the dedicated completion branch; they are not merged into `main` |

## Demo and viva preparation

A short demo sequence and evidence-based viva prompts are in
[`demo-viva-guide.md`](./demo-viva-guide.md). The guide distinguishes working
application behavior from checks blocked by the unavailable local container
engine, Kubernetes context, hosted provider, and historical model artifacts.
