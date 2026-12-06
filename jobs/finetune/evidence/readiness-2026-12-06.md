# Scorer fine-tuning implementation and execution status — 2026-12-06

> Historical snapshot: this report records the annotation state at the earlier handoff SHA
> `f99c94273fd34443624b4c542287bb229a483225`. Its statements below that the held-out rows were
> unreviewed were accurate at that point and are superseded by merged PR #63. The current reviewed
> dataset status is documented in [`../README.md`](../README.md).

**At this historical snapshot, the pipeline and GPU stack were verified, but training/evaluation were blocked because none of the held-out rows had yet been human-checked.**

## Repository and coordination

- Repository: `fizzaniaz17-arch/idea-generator-go-no-go`
- Branch: `member2/scorer-finetune-readiness`
- Starting point: `origin/main` at `1c730424665d1c35aff30dee02a051ec8bb797d6`
- Dataset request: [issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58)
- Pull request: [#59](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/59)
- The annotation owner supplied the dataset on [`member2/scorer-student-annotation`](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/tree/member2/scorer-student-annotation) at `f99c94273fd34443624b4c542287bb229a483225`, in open [PR #60](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/pull/60).
- The handoff and review request are recorded on [issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58#issuecomment-7455941075). A reviewer was asked to personally review at least 60 of the held-out rows and provide a new exact SHA.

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

The annotation branch's actual files were checked in an isolated worktree at
the exact handoff SHA. The student CSV converts to JSONL with records matching
the committed JSONL. It contains 384 unique examples, 64 for each v3 dimension,
and a suggested split of 306 train / 78 test rows across 51 / 13 idea groups;
the train and test idea IDs are disjoint. All examples are explicitly
synthetic student scenarios. The Product Hunt CSV is a separate blank-label
reference packet and was not used.

The dataset contains zero human-checked examples, including zero of the 78
test rows. Structural `--validate-only` output reports that fact but does not
enforce training readiness. Strict preparation exits with status 2:

```text
error: Test split has 0 human-checked examples; at least 60 are required
```

The annotation converter and structural checks pass, but the dataset is not
ready for training or held-out evaluation. No review flag was changed. The
annotation team was asked on issue #58 to have a person review at least 60
test rows, update both source CSV and JSONL, and provide the new exact commit.
Machine-readable verification is in
[`dataset-validation-f99c942-2026-12-06.json`](./dataset-validation-f99c942-2026-12-06.json).

Training configuration was adjusted for this dataset's 306 training rows:
the deterministic validation holdout is one training idea (six rows), leaving
300 fit rows while keeping idea IDs disjoint. That one-idea validation set is
weak and is not a substitute for the untouched held-out test set.

## Checks run

```text
python -m pytest -q tests/test_finetune_dataset.py tests/test_finetune_pipeline.py tests/test_scorer.py
34 passed

python -m ruff check jobs/finetune tests/test_finetune_dataset.py tests/test_finetune_pipeline.py tests/test_scorer.py
All checks passed!

python -m pytest -q tests/test_finetune_annotation.py tests/test_finetune_dataset.py
28 passed on the annotation handoff worktree

Isolated PyTorch probe and 16x16 CUDA matmul smoke test:
torch 2.7.1+cu118; CUDA 11.8; CUDA available True
architecture list includes sm_50; device Quadro M1200; capability (5, 0)
GPU matmul smoke-test sum 4096.0

Isolated Transformers/PEFT/Trainer import and TrainingArguments API check
passed.

Training/evaluation/environment CLI --help checks passed in the isolated env.
Workspace path guard rejects an output path outside the repository.
```

Strict dataset preparation correctly rejects the unreviewed handoff:

```text
python jobs/finetune/prepare_dataset.py --input eval/scorer-labelled-set.jsonl --output-dir jobs/finetune/prepared
error: Test split has 0 human-checked examples; at least 60 are required
```

The source dataset is now present on PR #60, but no training run, checkpoint,
loss curve, base evaluation, fine-tuned evaluation, latency measurement, or
hosted-model comparison exists yet.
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
idea-ID sets, and trains only the fitting rows. Its default 1% validation
holdout reserves one of the 51 training ideas for this dataset. Evaluation requires at least
60 human-checked test examples and never includes unchecked labels in metrics.
