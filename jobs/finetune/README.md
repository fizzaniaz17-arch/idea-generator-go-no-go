# Fine-tuning pipeline

The fine-tuning dataset is separate from the retrieval fixtures and verdict examples. Do not
derive human scores from the heuristic scorer or mark synthetic labels as human-checked.

## Current dataset readiness

The committed student dataset has 384 synthetic records across 64 ideas: 306 training records
across 51 ideas and 78 held-out records across 13 ideas, with all six dimensions per idea. All 78
held-out records are human-reviewed and approved; all 306 training records remain unchecked. The
preparation command honors complete `suggested_split` assignments and uses a deterministic
idea-grouped 80/20 fallback only when no assignments are present. Partial or conflicting metadata
is rejected.

The labels and scenarios remain synthetic; human review does not establish real-world demand,
competitor validation, or market validation. Official QLoRA training and evaluation have now been
completed on an RTX A2000 Laptop GPU using an isolated Python 3.11.9 environment and a 4-bit NF4
configuration. The run is distinct from the original FP16 LoRA setup and its 16 GB VRAM guidance.
See [`../../docs/submission-evidence-2026-12-06.md`](../../docs/submission-evidence-2026-12-06.md)
for the exact configuration, provenance, resource use, results, and limitations. The older
Quadro M1200 readiness records below are historical evidence from a different machine, not the
hardware used for the completed run.

Each JSONL row in the scorer dataset has this shape:

```json
{
  "example_id": "idea-001-demand",
  "idea_id": "idea-001",
  "idea": {"problem": "A concise problem statement"},
  "profile": {},
  "evidence": [{"evidence_id": "card-001#c0", "text": "Verbatim or summarized evidence"}],
  "dimension": "demand_pain",
  "rubric_version": "demand_pain@v3",
  "label": {
    "score": 3,
    "reason": "Why this score follows from the supplied information.",
    "evidence_ids": ["card-001#c0"]
  },
  "human_checked": true
}
```

`idea_id` is the group key used to prevent ideas leaking between training and test sets.
Evidence IDs cited by a label must be present in that row. Empty evidence is allowed when
the example represents a lack of evidence. A label must include a score from 0–5, a rationale,
and zero or more valid evidence IDs.

Prepare splits from a curated JSONL file:

```powershell
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared
```

The command requires at least 300 training examples across all six dimensions and at least 60
`human_checked` examples in the test split. It honors complete, consistent `suggested_split`
assignments; only datasets with no split assignments use the reproducible 80/20 split by `idea_id`.
Partial or conflicting assignments fail rather than silently reshuffling the evaluation set. It
writes `train.jsonl`, `test.jsonl`, and a `manifest.json` to the output directory. Reviewers should
inspect the split manifest and labels before training. Input and output paths must resolve inside
the repository workspace.

## Product Hunt market-reference packet

The current corpus can seed an annotation packet from 64 distinct, launched Product Hunt
products:

```powershell
python -m jobs.finetune.build_annotation_sheet
```

This writes `eval/scorer-annotation.csv` with 384 rows (one row per idea and rubric dimension).
The deterministic default split has 306 training rows and 78 test rows. The sheet includes
similarity-selected cards as evidence leads, with their source URLs. Similarity is only a way to
find material to inspect; it does not prove demand or that a card is a direct competitor. These
are existing products, not student-submitted concepts, and no student profile, time budget, or
learning priorities are present. Rebuilding the packet preserves the same deterministic Product
Hunt record IDs and URLs while adding explicit source-type provenance fields; labels stay blank.

Use the version-3 scoring anchors in `rubrics/`. Fill `score` (0–5), `reason`, and
`evidence_ids_json` for every row. Cite only evidence IDs present in that row; use `[]` when the
judgment is not supported by any supplied evidence. Mark `human_checked` as `true` only after a
person has checked the score and rationale. Missing profile or project details must be called
out in the reason rather than guessed. The score and reason columns are intentionally blank;
this packet is not yet a training dataset.

After a person completes and reviews labels, convert and validate the CSV. Blank labels are
intentionally rejected.

```powershell
python -m jobs.finetune.convert_annotation_sheet `
  --input eval/scorer-annotation.csv `
  --output eval/scorer-market-reference-labelled-set.jsonl
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-market-reference-labelled-set.jsonl `
  --output-dir jobs/finetune/market-reference-prepared
```

The converter refuses blank or malformed labels. The preparation step then enforces the 300-row
training minimum and at least 60 human-checked examples in the test split. Never mark unreviewed
labels as human-checked.

## Synthetic student scenario packet

The primary scorer scenarios are student-focused and clearly identified as synthetic. Rebuild the
student packet and the market-reference sheet with:

```powershell
python -m jobs.finetune.build_student_annotation
python -m jobs.finetune.build_annotation_sheet
```

Freshly generated outputs (not the persisted, reviewed packet):

- `jobs/finetune/scorer-annotation.csv`: 64 synthetic scenarios × six v3 dimensions (384 labeled
  rows), attributed to `Hamza Ahmad`; a newly generated sheet starts with all `human_checked`
  values `false`.
- `eval/scorer-annotation-review.md`: generated row-group review triage, score distributions, and
  missing scenario information.
- `eval/scorer-annotation.csv`: 64 launched Product Hunt products × six dimensions (384
  blank-label market-reference rows), preserving URLs and provenance.

Do not run the student packet builder over the committed reviewed CSV, JSONL, or review report:
it regenerates unchecked annotations and would overwrite the persisted human review.

Each student scenario includes synthetic scenario evidence, and where text similarity finds a
Product Hunt card, it is included as a separately identified market-reference lead. Similarity does
not prove demand or that a card is a direct competitor. No simulated person, interview, or research
result is real.

Convert the student packet to the scorer JSONL format:

```powershell
python -m jobs.finetune.convert_annotation_sheet `
  --input jobs/finetune/scorer-annotation.csv `
  --output eval/scorer-labelled-set.jsonl
```

The converter accepts multiple CSV inputs, but refuses blank labels. Do not include the blank
market-reference sheet in JSONL until its rows have defensible scores, reasons, and citations. It
validates the six v3 dimensions, label range, reason, evidence IDs, evidence source metadata,
scenario provenance, duplicate IDs, and review flags.

The committed student packet contains 306 training rows and 78 held-out rows, grouped by `idea_id`.
All 78 held-out rows have been human-reviewed and approved; none of the 306 training rows is marked
human-checked. Do not change their scores, rationales, review flags, or split assignments without
the dataset owner's explicit review.

For a dataset with at least 60 genuinely human-checked test rows, prepare the grouped split:

```powershell
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared
```

The preparation step requires at least 300 training rows, all six dimensions in both splits, at
least 60 human-checked test rows, and no idea-ID leakage. These gates are satisfied by the current
committed dataset after preparing the split. The official training run is complete; see the
submission evidence for its exact command and artifacts.

### Provisional synthetic-only training for unchecked datasets

The following optional path applies only to a separate, entirely unchecked provisional dataset.
It rejects human-reviewed rows, prepares only existing `suggested_split=train` rows, never writes
the test examples, and does not permit official held-out evaluation. Do not use it for the current
reviewed dataset; use the official preparation path above.

```powershell
python -m jobs.finetune.prepare_provisional
```

For an eligible provisional input, this writes
`jobs/finetune/prepared/provisional/train.jsonl` and a manifest recording both disjoint idea-ID
sets. The held-out example labels are not copied. The data are synthetic and all
`human_checked` values must remain false.

The 306-row training partition needs a smaller *internal training-validation* fraction to retain
the trainer's 300-fit-row minimum. The default 10% holds six of 51 training ideas out, leaving only
270 fit rows. For a provisional run, 1% holds out one whole idea (six rows), leaving exactly 300
fit rows:

```powershell
python -m jobs.finetune.train `
  --train-file jobs/finetune/prepared/provisional/train.jsonl `
  --output-dir jobs/finetune/runs/tinyllama-1.1b-provisional-seed42 `
  --model-name TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 `
  --device auto `
  --seed 42 `
  --validation-fraction 0.01
```

This small internal validation set is not the held-out evaluation. Do not compare it as an official
result. The current reviewed dataset uses the official evaluator below; the provisional evaluator
here applies only to a separate, entirely unchecked synthetic dataset and its AI-review overlay.

Adapter evaluation requires the run's `training_config.json` and the adapter's
`training_provenance.json` sidecar. Before inference, it verifies the sidecar hash and its training
configuration, run ID, training-data and manifest hashes, fit/validation split IDs and counts,
the configured relative adapter path, and a SHA-256 digest of every adapter file. Missing or
mismatched provenance is rejected. This verifies consistency of the recorded artifacts; it is not
a signed, independent attestation that training executed exactly as recorded.

For an explicitly provisional comparison on the synthetic held-out set, record the base-model
result before training, then compare the adapter against that same baseline after training. The
evaluator reports metrics separately against the original synthetic labels and the AI-reviewed
label overlay; neither is human-reviewed evidence. The pinned revision below is the revision used
for the model smoke test:

```powershell
$python = "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe"
& $python -m jobs.finetune.evaluate_provisional `
  --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 `
  --device cuda `
  --output jobs/finetune/evidence/provisional-base-evaluation.json
& $python -m jobs.finetune.evaluate_provisional `
  --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 `
  --device cuda `
  --adapter jobs/finetune/runs/tinyllama-1.1b-provisional-seed42/adapter `
  --training-config jobs/finetune/runs/tinyllama-1.1b-provisional-seed42/training_config.json `
  --baseline-report jobs/finetune/evidence/provisional-base-evaluation.json `
  --output jobs/finetune/evidence/provisional-adapter-evaluation.json
```

These reports are only provisional synthetic-data diagnostics. They do not satisfy the official
minimum of 60 genuinely human-checked test examples and must not be presented as real-world
validation or as evidence of improvement beyond the measured metrics.

## Student profile setup

The profile UI is the `Student profile` panel on the gateway home page
(`http://127.0.0.1:8000/`). After signing in, use **Fill Hamza's confirmed identity** to populate
only Hamza Ahmad, Software Engineering, FAST-NUCES, Islamabad Campus, then click **Save profile**.
All other fields are blank until Hamza supplies them. The schema and UI separate skills from
learning priorities and provide optional skill levels, career priorities, budget, available
technology, compute, time, interests, and project goal. Unknown capacity produces an unknown
feasibility gate rather than a guessed default.

| UI field | Why needed | Example only |
|---|---|---|
| Skills and skill levels | Describe current capability without guessing. | `Python: beginner, SQL: beginner` |
| Learning priorities | Score learning fit against stated goals. | `API design, automated testing` |
| Career priorities for this project | Align the project with current career aims. | `Open-source experience` |
| Hours/week and weeks available | Compute feasibility capacity. | `6` hours/week for `10` weeks |
| Team size | Compute shared build capacity. | `2` |
| Project budget and compute | Check cost and infrastructure constraints. | `USD 25`, `laptop` |
| Available technology | Limit ideas to available tools. | `Python, SQLite, free hosting` |
| Interests and project goal | Tailor discovery and verdict weights. | `Education`, `course_project` |

Leave unknown fields empty; examples are not Hamza's information.

The December 6 QLoRA run and base-versus-fine-tuned comparison are documented in
the submission evidence. Its adapter, run configuration, provenance, and saved
evaluation report are not available in this checkout, so that historical run
cannot be reproduced here. Do not treat a later run as the December 6 run.
Evaluation now supports an optional hosted model through an OpenAI-compatible
chat-completions endpoint. It applies the same prompt builder, held-out rows,
temperature, and output-token limit as the local comparison, and records
per-example outputs and metrics. The live comparison is only complete when a
provider is configured and the command succeeds; it remains unverified here.
Never commit model weights or credentials.

### Optional hosted-model comparison

Configure these variables in the process environment using a trusted local
secret manager. The base URL must be HTTPS, except for a loopback development
endpoint. Do not put credentials in command arguments, reports, or committed
`.env` files.

```text
HOSTED_MODEL_API_BASE_URL=https://provider.example/v1
HOSTED_MODEL_API_KEY=<set locally; never commit>
HOSTED_MODEL_NAME=<provider model identifier>
```

Run the same evaluation command used for the base and optional adapter. With
the variables present, the evaluator calls
`<HOSTED_MODEL_API_BASE_URL>/chat/completions` once per reviewed test example.
Without them, the report marks the hosted comparison `not_configured`; partial
configuration fails explicitly. HTTP failures, malformed responses, and
provider errors are surfaced. Review provider data-retention terms before
sending even synthetic evaluation examples.

```powershell
python -m jobs.finetune.evaluate `
  --test-file jobs/finetune/prepared/test.jsonl `
  --base-model TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 `
  --output jobs/finetune/evidence/hosted-comparison.json `
  --device auto `
  --minimum-human-checked 60 `
  --max-new-tokens 128
```

Add `--adapter <path>` and `--training-config <path>` only when the matching
adapter and provenance-verified run configuration are available. The report
includes base/hosted and, when possible, fine-tuned/hosted metric deltas,
per-example raw outputs, latency, validity, and evidence-ID precision. Provider
cost is not inferred; `cost_per_score_usd` remains null unless separately
measured and supplied.

## Local LoRA training and evaluation

The checked-in pipeline uses `TinyLlama/TinyLlama-1.1B-Chat-v1.0` and a LoRA adapter.
The adapter is saved separately from the base weights and can be loaded by the
inference/evaluation code. Evaluation runs base and adapted models over the
same human-checked test rows and reports score MAE, RMSE, within-one-point
agreement, JSON validity, evidence-ID precision, latency, and per-dimension
scores, with per-example predictions retained in the output report. Its
comparison section reports measured fine-tuned-minus-base deltas; it does not
assert an improvement. Local inference cost is unavailable. The optional
hosted comparison is documented above and must not be described as run unless
the report contains a completed hosted result.

Use Python 3.13 in a separate environment. On Windows with the tested
CUDA 11.8 wheel:

```powershell
py -3.13 -m venv "$env:LOCALAPPDATA\idea-generator-finetune-py313"
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m pip install --upgrade pip
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m pip install `
  --index-url https://download.pytorch.org/whl/cu118 torch==2.7.1
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m pip install `
  -r jobs/finetune/requirements.txt
```

The pinned Xet client supports the Hub's large-file transfer mechanism. The
resolved package versions for the verified local environment are recorded in
`jobs/finetune/evidence/requirements-lock-2026-12-06.txt`.

Verify PyTorch CUDA support before downloading the model:

```powershell
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -c `
  "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.get_arch_list()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m jobs.finetune.check_environment `
  --output jobs/finetune/evidence/environment-setup.json
```

The strict dataset validator must pass first. It writes an 80/20 split grouped
by `idea_id`; the training program accepts only the resulting `train.jsonl`
next to its `manifest.json`. It deterministically holds out 1% of training
ideas for validation and requires at least 300 examples remain in the fitting
split. For the current annotation handoff (306 training rows across 51 ideas),
this reserves one idea (six rows), leaving exactly 300 fit rows. Validation on
one idea is weak and must be treated only as a training signal, not a reliable
generalization estimate. The separate `test.jsonl` is never opened by training:

```powershell
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m jobs.finetune.prepare_dataset `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared `
  --seed 42
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m jobs.finetune.train `
  --train-file jobs/finetune/prepared/train.jsonl `
  --output-dir jobs/finetune/runs/tinyllama-1.1b-seed42 `
  --model-name TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --model-revision fe8a4ea1ffedaf415f4da2f062534de366a451e6 `
  --device auto `
  --validation-fraction 0.01 `
  --seed 42
& "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe" -m jobs.finetune.evaluate `
  --test-file jobs/finetune/prepared/test.jsonl `
  --base-model TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --model-revision (Get-Content jobs/finetune/runs/tinyllama-1.1b-seed42/training_config.json | ConvertFrom-Json).base_model_commit `
  --adapter jobs/finetune/runs/tinyllama-1.1b-seed42/adapter `
  --output jobs/finetune/evidence/tinyllama-1.1b-seed42-evaluation.json `
  --device auto
```

Training uses batch size 1, gradient accumulation 8, gradient checkpointing,
FP16 on a supported CUDA device, and a deterministic seed. CUDA training checks
that the installed wheel contains kernels for the GPU architecture and that
base weights plus a 768 MiB reserve fit before moving the model to the GPU.
Prompts include compact dimension-specific facts and cited evidence IDs. The
trainer checks every prompt and target against the configured token budgets
and fails instead of silently truncating examples.
The historical readiness check used a Quadro M1200 (compute capability 5.0),
which could not run the NF4 QLoRA configuration. The completed official run
used a different RTX A2000 Laptop GPU and the separately documented NF4 QLoRA
configuration. The original FP16 LoRA configuration remains unchanged; consult
the submission evidence before selecting a training mode or interpreting
historical hardware records.

Training outputs, downloaded model caches, and prepared split files are local
artifacts and must not be committed. `training_config.json` records the base
model revision, training/validation idea IDs, seed, LoRA settings, hardware,
and training log history; the adapter sidecar binds the run configuration and dataset/split
identity to the adapter files. Evaluation requires at least 60 human-checked test
rows; any unchecked rows in the test split are explicitly excluded from metrics.
The 300-fit-example and 60-human-checked-evaluation minimums are mandatory floors. The training,
evaluation, and dataset-preparation APIs reject configurable values below those floors; their CLI
options cannot lower them.
