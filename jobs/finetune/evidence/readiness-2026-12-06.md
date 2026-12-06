# Fine-tuning readiness evidence — 2026-12-06

**Status: BLOCKED. No training or model evaluation was performed.**

## Repository

- Repository: `fizzaniaz17-arch/idea-generator-go-no-go`
- Branch: `member2/scorer-finetune-readiness`
- Starting commit: `1c730424665d1c35aff30dee02a051ec8bb797d6` (`origin/main`)
- Annotation coordination: [issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58)

## Environment observed

| Item | Observed value |
|---|---|
| OS | Windows, WDDM |
| GPU | NVIDIA Quadro M1200 |
| GPU memory | 4,096 MiB total; 0 MiB in use at inspection |
| NVIDIA driver | 573.71 |
| Driver-reported CUDA version | 12.8 |
| CUDA toolkit (`nvcc`) | Not installed |
| System Python | 3.13.7 |
| Existing `.venv` Python | 3.14.7; only `pip` is installed there |
| System RAM | 31.88 GiB total; 14.42 GiB free at inspection |
| Free space on repository drive (D:) | 54,097,018,880 bytes |

The active system Python contains the repository's general application and test
dependencies, but not `torch`, `transformers`, `peft`, `bitsandbytes`,
`datasets`, or `trl`. CUDA compute was therefore not verified through PyTorch.
The 4 GiB GPU capacity does not establish feasibility for the documented 1B–3B
LoRA/QLoRA target; hardware/model compatibility must be confirmed before a
training environment is installed or a run is attempted.

## Dataset and implementation findings

- The six v3 rubric files are present: `demand_pain`, `competition`,
  `differentiation`, `feasibility`, `risk`, and `learning`.
- The existing dataset builder and its tests are present on `main`. The builder
  expects at least 300 training examples, an 80/20 split grouped by `idea_id`,
  all six dimensions in both splits, valid reasons/evidence references, and at
  least 60 `human_checked` test examples.
- `jobs/finetune/scorer-annotation.csv` is absent from the checkout and all
  fetched Git branches/history. No CSV-to-JSONL converter was found.
- The README's expected input, `eval/scorer-labelled-set.jsonl`, is also absent.
- `eval/labelled-set.jsonl` contains one unrelated legacy `ExampleApp` verdict
  row. That row has no scorer dimension, rubric version, reason, or evidence
  fields; it is not scorer training data and must not be used or marked
  human-checked. There are no annotation CSV rows to audit because the CSV does
  not exist.
- A read-only structural check of local application records found no explicit
  human-review or annotation metadata in idea, version, run, or trace records.
  These records are not a verified scorer-label source; no record contents were
  copied or used.
- No training script, intended model configuration, or scorer model evaluation
  script is present. The existing README describes these as remaining
  deliverables.

Dataset readiness cannot be established: the number of valid training rows,
dimension coverage, evidence quality, human approval, split sizes, and
train/test leakage are all unmeasurable without the real annotation source.
No labels were created or changed.
The scorer dataset owner has been assigned the unblock request in
[issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58).

## Validation and checks

Focused checks on system Python 3.13.7:

```text
python -m pytest -q tests/test_finetune_dataset.py
12 passed in 0.27s

python -m ruff check jobs/finetune/prepare_dataset.py tests/test_finetune_dataset.py
All checks passed!
```

Running the documented dataset preparation command fails before creating a
split because its input file is missing:

```text
python jobs/finetune/prepare_dataset.py --input eval/scorer-labelled-set.jsonl --output-dir jobs/finetune/prepared
error: [Errno 2] No such file or directory: 'D:\5th semester\SCD\SCD Project\eval\scorer-labelled-set.jsonl'
```

This is a missing-prerequisite result, not a successful dataset validation.

## Training and evaluation results

| Measure | Result |
|---|---|
| Training run / checkpoint / adapter | Not run / not produced |
| Training loss or training metrics | Not available |
| Base-model evaluation | Not run |
| Fine-tuned-model evaluation | Not run |
| Hosted-model comparison | Not run |
| Loadability, latency, cost, JSON validity, evidence-ID rate | Not measured |

There are no measured results to support a claim that fine-tuning improves
scoring. Model comparisons must use the same verified, human-checked test
examples once the dataset and model implementation are available.

## Reproduction

From the repository root in PowerShell, use an environment with the repository
test dependencies installed:

```powershell
python -m pytest -q tests/test_finetune_dataset.py
python -m ruff check jobs/finetune/prepare_dataset.py tests/test_finetune_dataset.py
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared
```

The final command is expected to fail until the annotation owner supplies the
real reviewed dataset at the documented path. Do not populate `human_checked`
without actual human review. See [issue #58](https://github.com/fizzaniaz17-arch/idea-generator-go-no-go/issues/58)
for the coordination request and unblock criteria.
