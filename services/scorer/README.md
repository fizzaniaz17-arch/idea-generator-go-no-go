# Scoring Service

The service scores six versioned rubric dimensions: demand pain, competition,
differentiation, feasibility, risk, and learning. `POST /score` evaluates one
dimension; `POST /score-all` returns all six in stable rubric order.

The default model label is `heuristic-scorer@v1`. The service can also load the
official TinyLlama QLoRA adapter when explicitly configured. It verifies the
adjacent training configuration, official training mode, pinned base-model
revision, and adapter directory hash before loading. A missing, provisional,
or modified adapter prevents the configured model service from becoming ready;
it does not silently switch to the heuristic scorer.

To enable the optional runtime in Compose, place the official run's `adapter/`
directory and its `training_config.json` under `models/` (for example
`models/adapter/` and `models/training_config.json`), then set
`SCORER_MODEL_BACKEND=qlora` and `SCORER_INSTALL_MODEL_RUNTIME=true` in `.env`
and rebuild the scorer. Do not commit the model files; `models/` is ignored.
The runtime uses the immutable base revision recorded by the training run.
Model scoring is serialized per process to avoid concurrent access to one
loaded model. When the model is active, `score-all` reports `parallel: false`.

The fine-tuned model predicts a score, rationale, and evidence IDs. It does not
produce calibrated confidence, so the existing deterministic confidence and
feature calculations remain separate from its score. Invalid model output or
unknown evidence citations are surfaced as a per-dimension neutral fallback
with explicit failure metadata; final verdicts remain deterministic.

Scorer requests include the idea title/problem, available profile context, and
text for verified evidence so the fine-tuned model receives the same categories
of input used during training. Evidence citations are validated against the
submitted IDs. Missing competitor counts, differentiators, risk flags, and
build estimates remain explicit unknowns rather than fabricated values.

Rubric v3 remains the default for existing annotations and adapters. A v4
adapter may be trained from examples carrying `rubric_version: <dimension>@v4`;
its training configuration records supported rubric versions, and the scorer
uses the corresponding versioned anchors and fictional worked examples. The
current official adapter supports v3 only, so v4 requests are rejected until a
matching adapter is trained and verified.

Run focused tests from the repository root:

```powershell
python -m pytest -q tests/test_scorer.py tests/test_scorer_model_backend.py
```
