# Scorer fine-tuning implementation and execution status — 2026-12-06

**Pipeline prepared and GPU stack verified. Model training/evaluation remain blocked on the real reviewed dataset.**

## Repository and coordination

- Repository: `fizzaniaz17-arch/idea-generator-go-no-go`
- Branch: `member2/scorer-finetune-readiness`
- Starting point: `origin/main` at `1c730424665d1c35aff30dee02a051ec8bb797d6`
- Dataset request: [issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58)
- Pull request: [#59](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/59)
- Member 1 was asked on issue #58 for the two dataset paths, exact source branch/SHA, CSV schema, review status, and split/leakage confirmation. No reply or dataset commit is available yet.

## Isolated training environment

Environment: `%LOCALAPPDATA%\idea-generator-finetune-py313` using Python 3.13.7.
No packages were installed into the system Python or project `.venv`.

| Component | Verified value |
|---|---|
| GPU | NVIDIA Quadro M1200 |
| VRAM | 4,294,836,224 bytes total; 3,541,313,127 bytes free when captured |
| Driver | 573.71 |
| Driver CUDA compatibility | 12.8 |
| PyTorch | `2.7.1+cu118` |
| PyTorch CUDA runtime | 11.8 |
| CUDA available | Yes |
| GPU compute capability | 5.0 |
| SM 5.0 included in installed PyTorch wheel | Yes (`sm_50`) |
| Transformers | `4.52.4` |
| PEFT | `0.15.2` |
| Accelerate | `1.7.0` |
| Hugging Face Xet transfer client | `1.8.0` |
| Pydantic / PyYAML | `2.10.4` / `6.0.2` |
| 4-bit QLoRA compute support | No; this device is below the supported compute capability |

The recorded machine-readable probe is
[`environment-setup-2026-12-06.json`](./environment-setup-2026-12-06.json).
The resolved package lock is
[`requirements-lock-2026-12-06.txt`](./requirements-lock-2026-12-06.txt).
The selected model's CUDA load/LoRA-attachment smoke evidence is
[`model-smoke-2026-12-06.json`](./model-smoke-2026-12-06.json).
The configured model is `TinyLlama/TinyLlama-1.1B-Chat-v1.0` with FP16 LoRA on CUDA,
gradient checkpointing, batch size 1, gradient accumulation 8, sequence length
512, and rank 8. The training command checks the wheel architecture and free
VRAM before moving model weights to the GPU. Its estimated base weights are
about 2.2 GB; with a 768 MiB training reserve it is close to this machine's
usable VRAM and remains subject to the runtime preflight. If that memory check
fails, the same model/adapter pipeline has an explicit `--device cpu` mode;
CPU training will be much slower. The base checkpoint at revision
`fe8a4ea1ffedaf415f4da2f062534de366a451e6` was downloaded to the external
Hugging Face cache, loaded in FP16 on the GPU, and generated a short generic
smoke response. The expected LoRA target modules attached successfully with
6,307,840 trainable adapter parameters; base-plus-adapter allocated memory was
2,227,425,792 bytes. The smoke prompt was not a scorer example and generated an
out-of-range score of 10, so it is explicitly not evaluation evidence. No
training optimizer step or peak training-memory run has been done.

## Pipeline implemented

- `jobs/finetune/modeling.py`: prompts built from the six actual v3 rubric YAML
  files, JSON-target parsing, adapter/base model loading, deterministic
  generation.
- `jobs/finetune/train.py`: accepts only prepared `train.jsonl` with its
  manifest, validates idea IDs against the recorded train/test groups,
  deterministically separates validation ideas, requires at least 300 fit
  examples and all six dimensions, applies LoRA, saves the adapter, config,
  checkpoint state, and training log history.
- `jobs/finetune/evaluate.py`: uses only human-checked held-out test rows,
  compares base and adapted models on identical rows, excludes unchecked rows,
  reports aggregate/per-dimension MAE and within-one-point rate, RMSE, JSON
  validity, evidence-ID precision, latency, and measured model deltas.
  Hosted-model cost is not fabricated; it is recorded as unavailable.
- `jobs/finetune/check_environment.py`: records Python, installed ML versions,
  CUDA availability/architecture, GPU memory, and QLoRA capability.
- `jobs/finetune/prepare_dataset.py`: split manifest now records exact
  train/test idea IDs so the training loader can reject overlap.
- `jobs/finetune/requirements.txt` and `jobs/finetune/README.md`: pinned
  training stack and PowerShell reproduction commands.
- `tests/test_finetune_pipeline.py`: focused rubric, split, parser, metric,
  training/test separation, and unreviewed-row exclusion tests.

Prepared data and run/checkpoint folders are git-ignored. Model weights and
adapters must remain outside source control.

## Dataset status and blocker

As of this check, both required sources are absent from this checkout and
fetched repository branches:

- `jobs/finetune/scorer-annotation.csv`
- `eval/scorer-labelled-set.jsonl`

The only existing `eval/labelled-set.jsonl` row is an unrelated legacy verdict
example and is not scorer data. No CSV headers or converter implementation are
available to safely infer a conversion schema. No labels were generated or
marked `human_checked`; no local application records were reused as
annotations. Therefore row validity, six-dimension coverage in the dataset,
the required >=300 training examples, >=60 human-checked test examples,
human approval, and real-data split leakage cannot yet be verified.

The dataset owner has been directly requested on issue #58 to provide the
canonical files and exact branch/commit SHA, confirm v3 dimension and label
quality, identify genuinely reviewed rows, and confirm the grouped split.

## Checks run

```text
python -m pytest -q tests/test_finetune_dataset.py tests/test_finetune_pipeline.py tests/test_scorer.py
33 passed

python -m ruff check jobs/finetune tests/test_finetune_dataset.py tests/test_finetune_pipeline.py tests/test_scorer.py
All checks passed!

Isolated PyTorch probe and 16x16 CUDA matmul smoke test:
torch 2.7.1+cu118; CUDA 11.8; CUDA available True
architecture list includes sm_50; device Quadro M1200; capability (5, 0)
GPU matmul smoke-test sum 4096.0

Isolated Transformers/PEFT/Trainer import and TrainingArguments API check
passed.

Training/evaluation/environment CLI --help checks passed in the isolated env.
Workspace path guard rejects an output path outside the repository.
```

Dataset preparation still correctly stops at the absent input:

```text
python jobs/finetune/prepare_dataset.py --input eval/scorer-labelled-set.jsonl --output-dir jobs/finetune/prepared
error: [Errno 2] No such file or directory: 'D:\\5th semester\\SCD\\SCD Project\\eval\\scorer-labelled-set.jsonl'
```

No training run, checkpoint, loss curve, base evaluation, fine-tuned
evaluation, latency measurement, or hosted-model comparison exists yet.
The base-model load and generic generation were smoke-tested only; no
human-checked scorer test examples were evaluated. There are no measured
scoring results to support an improvement claim.

## Reproduction after the dataset arrives

From the repository root in PowerShell:

```powershell
$python = "$env:LOCALAPPDATA\idea-generator-finetune-py313\Scripts\python.exe"
& $python -m jobs.finetune.prepare_dataset `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared `
  --seed 42
& $python -m jobs.finetune.train `
  --train-file jobs/finetune/prepared/train.jsonl `
  --output-dir jobs/finetune/runs/tinyllama-1.1b-seed42 `
  --model-name TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --device auto `
  --seed 42
& $python -m jobs.finetune.evaluate `
  --test-file jobs/finetune/prepared/test.jsonl `
  --base-model TinyLlama/TinyLlama-1.1B-Chat-v1.0 `
  --model-revision (Get-Content jobs/finetune/runs/tinyllama-1.1b-seed42/training_config.json | ConvertFrom-Json).base_model_commit `
  --adapter jobs/finetune/runs/tinyllama-1.1b-seed42/adapter `
  --output jobs/finetune/evidence/tinyllama-1.1b-seed42-evaluation.json `
  --device auto
```

The first command must pass before training. The training loader independently
rejects a test filename, requires the generated split manifest and disjoint
idea-ID sets, and trains only the fitting rows. Evaluation requires at least
60 human-checked test examples and never includes unchecked labels in metrics.
