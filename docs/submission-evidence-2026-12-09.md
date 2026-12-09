# Fine-Tuning, 3-Way Evaluation, and Live Scorer Evidence — 2026-12-09

## 1. RTX 5060 QLoRA Training Run

- **GPU & Driver:** NVIDIA GeForce RTX 5060 Laptop GPU (`sm_120`, 8,518,369,280 bytes total VRAM; 7,385,120,768 bytes free before load), NVIDIA driver `621.47`.
- **Environment:** Isolated Python `3.12.14` environment (`%LOCALAPPDATA%\friend-project-qlora-py312`) with `torch==2.7.1+cu128`, `transformers==4.52.4`, `peft==0.15.2`, `accelerate==1.7.0`, `bitsandbytes==0.50.2`, `safetensors==0.8.0`.
- **Base Model:** `TinyLlama/TinyLlama-1.1B-Chat-v1.0` at pinned revision `fe8a4ea1ffedaf415f4da2f062534de366a451e6`.
- **Quantization & LoRA Config:** 4-bit NF4 (`bnb_4bit_quant_type=nf4`, `double_quant=true`, `compute_dtype=float16`), LoRA `r=8`, `lora_alpha=16`, `lora_dropout=0.05`, `paged_adamw_8bit`, `gradient_checkpointing=true` (`use_reentrant=false`), `batch_size=1`, `gradient_accumulation_steps=8`, `epochs=3.0`, `learning_rate=0.0002`, `max_length=512`, `max_target_tokens=224`, `seed=42`.
- **Dataset & Split Provenance:**
  - Source dataset (`eval/scorer-labelled-set.jsonl`, 384 rows / 64 ideas) SHA-256: `d7fd266e99757ebabc5eeb132fb3f9242d0f3dbfd13c97a159bab4418c904389`
  - Prepared split (`jobs/finetune/prepared/`: 306 train rows across 51 ideas -> 300 fit / 6 internal validation; 78 held-out test rows across 13 disjoint ideas, all `human_checked=true`)
  - `test_data_sha256`: `0513dabc9693244ebbc42d2b82d9f8377a3333cb8d46eb024100c485e521d3be`
- **Training Outcome:**
  - Mode: `official` (`training_run_id: bb4f8a75c3c8463ca9a0ab7e43bd23ab`)
  - Optimizer steps: `114` in `269.8215` seconds (`train_loss: 0.2622`, epoch-3 `eval_loss: 0.001841`)
  - Adapter directory (`jobs/finetune/runs/official-rtx5060-2026-12-09/adapter`, also staged gitignored at `models/adapter/`): `adapter_sha256 = 2755d5eb8259ffa8bfe5ada68e804e3339e943be90e664ce419a9648b23602ff` (`adapter_model.safetensors` SHA-256 = `8d748a2b00e946fc3aeee6d0b00a4b12ee4c0ade1a95dbbe4e9e33f14eea3941`)
  - Training config (`models/training_config.json`): `training_config_sha256 = c134442c7fd805da386f8b1206dfbce1935e30df10067a4f3cccc7a10ae452bd`

## 2. Three-Way Held-Out Evaluation (`jobs/finetune/evidence/evaluation-rtx5060-2026-12-09.json`)

Evaluated deterministically across all **78 human-checked held-out records** (`13` disjoint ideas × `6` v3 dimensions, `max_new_tokens=128`, `0` unchecked rows). The 3rd comparator was **`qwen2.5:7b` served locally via Ollama's OpenAI-compatible `/v1/chat/completions` endpoint** (`http://127.0.0.1:11434/v1`) and is explicitly labeled as a local larger open-model reference rather than a paid cloud API (`cost_per_score_usd: null`); cloud OpenAI-compatible endpoints remain configurable via `HOSTED_MODEL_API_BASE_URL`, `HOSTED_MODEL_API_KEY`, and `HOSTED_MODEL_NAME`.

| Metric (78 held-out rows) | Base (`TinyLlama-1.1B`) | Fine-Tuned QLoRA (`TinyLlama-1.1B`) | Comparator (`Ollama qwen2.5:7b`) |
|---|---:|---:|---:|
| Valid JSON rate | 21.79% (17/78) | **97.44% (76/78)** | 93.59% (73/78) |
| MAE (valid outputs only) | 1.1765 | **0.0000** (76 outputs) | 0.6644 (73 outputs) |
| RMSE (valid outputs only) | 1.7489 | **0.0000** (76 outputs) | 1.1302 (73 outputs) |
| Within ±1 point (valid outputs) | 88.24% | **100.00%** | 75.34% |
| Evidence-ID precision | 92.86% (13/14) | **100.00% (71/71)** | **100.00% (78/78)** |
| Mean latency (s / call) | 2.748 | 2.827 | **2.241** |
| Cost per score (USD) | `null` (local GPU) | `null` (local GPU) | `null` (local Ollama) |

### Per-Dimension Breakdown

| Dimension (13 rows each) | Base Valid JSON / MAE | QLoRA Valid JSON / MAE | Ollama `qwen2.5:7b` Valid JSON / MAE |
|---|---:|---:|---:|
| `demand_pain` | 38.46% / 0.8000 | 84.62% / 0.0000 | 100.00% / 0.2308 |
| `competition` | 61.54% / 1.3750 | 100.00% / 0.0000 | 100.00% / 0.3462 |
| `differentiation` | 30.77% / 1.2500 | 100.00% / 0.0000 | 100.00% / 0.8077 |
| `feasibility` | 0.00% / `null` | 100.00% / 0.0000 | 61.54% / 0.8125 |
| `risk` | 0.00% / `null` | 100.00% / 0.0000 | 100.00% / 1.4231 |
| `learning` | 0.00% / `null` | 100.00% / 0.0000 | 100.00% / 0.4231 |

### Explicit Non-Improvement Cases (`non_improvement_examples`)

Fine-tuning did **not** succeed on **2 of 13 `demand_pain` rows** (`synthetic-student-course-team-planning-strong::demand_pain` and `synthetic-student-public-transport-feedback-strong::demand_pain`, both gold score `5.0`). In both cases, echoing 6 verbose `#demand-1`..`#demand-6` evidence IDs consumed the `max_new_tokens=128` generation limit before the closing `reason`/`score` JSON tokens were emitted, causing invalid truncated JSON (`valid_json: false`, matching base TinyLlama's failure to produce valid JSON on those same two rows). In contrast, `qwen2.5:7b` achieved `100.00%` valid JSON on `demand_pain` (`MAE=0.2308`).

## 3. Live QLoRA Scorer & Compose End-to-End Verification

- **Direct QLoRA Scorer (`services/scorer/src/main.py` on RTX 5060):**
  - `GET /ready` returned `{"status": "ready", "model": "tinyllama-qlora@fe8a4ea1ffed", "fallback_configured": true}`.
  - `POST /score-all` scored all 6 dimensions with `model="tinyllama-qlora@fe8a4ea1ffed"`, `fallback_used=false`, `failures=[]`, and cited only valid payload evidence IDs.
- **End-to-End Compose Smoke (`scripts/smoke_compose.py`, `UPSTREAM_TIMEOUT_SECONDS=45`):**
  - `gateway` routed 7 live `POST /score-all` batches (5 Discover ideas + 2 repeated Validate runs) to the RTX 5060 QLoRA scorer (`200 OK`), saved profile, completed Discover and deterministic Validate (`INSUFFICIENT_EVIDENCE` when KB snapshot lacks sufficient verified corroborating sources), and recorded run traces.
  - Captured 6 browser screenshots in `docs/screenshots/` (`01-auth-profile.png` through `06-history-comparison.png`).

## 4. Artifact Locations (Gitignored)

The trained adapter and config are staged outside Git so the team can copy them to a GPU demo machine:

- `models/adapter/` + `models/training_config.json`
- `jobs/finetune/runs/official-rtx5060-2026-12-09/`
- Prepared split: `jobs/finetune/prepared/`
