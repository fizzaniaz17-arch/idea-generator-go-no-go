# Fine-tuning pipeline

The fine-tuning dataset is separate from the retrieval fixtures and verdict examples. Do not
derive human scores from the heuristic scorer or mark synthetic labels as human-checked.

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

The command requires at least 300 training examples across all six dimensions, makes a reproducible
80/20 split by `idea_id`, and requires at least 60 `human_checked` examples in the test split.
It writes `train.jsonl`, `test.jsonl`, and a `manifest.json` to the output directory. Reviewers
should inspect the split manifest and labels before training. Input and output paths must resolve
inside the repository workspace.

The training run remains a separate deliverable: train a 1B–3B open model with LoRA/QLoRA,
merge the adapter, quantify if needed, and serve behind `/score`, `/health`, and `/ready`.
Record base, fine-tuned and hosted-model agreement, valid JSON rate, real evidence-ID rate,
latency and cost. Never commit model weights or credentials.

## Local LoRA training and evaluation

The checked-in pipeline uses `TinyLlama/TinyLlama-1.1B-Chat-v1.0` and a LoRA adapter.
The adapter is saved separately from the base weights and can be loaded by the
inference/evaluation code. Evaluation runs base and adapted models over the
same human-checked test rows and reports score MAE, RMSE, within-one-point
agreement, JSON validity, evidence-ID precision, latency, and per-dimension
scores. Its comparison section reports measured fine-tuned-minus-base deltas;
it does not assert an improvement. Local inference cost is unavailable and no
hosted-model comparison is implied.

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
The Quadro M1200 is compute capability 5.0; 4-bit QLoRA is not used. The
1.1B FP16 base weights are about 2.2 GB before training state, so this is a
conservative edge-of-capacity run rather than a guarantee of fit. If the
actual free VRAM is insufficient, use `--device cpu` with the same model and
adapter method. CPU training avoids the GPU memory limit but will be
substantially slower. No automatic model substitution or silent CPU fallback
is performed when an explicitly requested CUDA device is unsupported.

Training outputs, downloaded model caches, and prepared split files are local
artifacts and must not be committed. `training_config.json` records the base
model revision, training/validation idea IDs, seed, LoRA settings, hardware,
and training log history. Evaluation requires at least 60 human-checked test
rows; any unchecked rows in the test split are explicitly excluded from metrics.
