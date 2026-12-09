# Hamza's Laptop Handoff

**Status: branches published and clean-clone verified; model-backed demo still
blocked.** The source-derived and handoff branches are now on GitHub. A clean
clone of `handoff/hamza-laptop-demo` at
`687dbfeef393ed4a68e1f68b4fc6c336de85487d` passed the local checks and
heuristic-mode Compose smoke described below. The official QLoRA training
branch is preserved, but its trained adapter artifact is not available
locally or remotely. This does not verify the demo on Hamza's laptop.

## Branches and transfer status

| Purpose | Branch | Verified revision | Status |
|---|---|---|---|
| Frozen source-derived retrieval evaluation | `feature/source-derived-retrieval-evaluation` | `890097f0387598a4806f1e585bc6646b0cd7b931` | Published on GitHub; includes the approved review and stored analysis. |
| Laptop/demo integration candidate | `handoff/hamza-laptop-demo` | `687dbfeef393ed4a68e1f68b4fc6c336de85487d` (clean-clone-tested revision) | Published on GitHub; this revision passed the clean-clone checks below. Check the remote ref for later documentation-only updates. |
| Official QLoRA training work | `experiment/official-qlora-2026-12-06` | `e06f2646282fb8a66e3e3dc3160549a1d7cd69ae` | Present on GitHub and preserved; the training evidence was merged into `main` at `76e791f69a870ee09e7c0942f01fc5a7f5da3c6e`. |

The two GitHub refs were verified against the local branch hashes. The QLoRA
branch and `main` were not rewritten or merged as part of this handoff. The
clean-clone-tested revision above predates this documentation status refresh;
use the current `handoff/hamza-laptop-demo` branch head when cloning.

Three untracked root-level retrieval packet files are intentionally excluded
from the handoff because the nested `eval/retrieval/source_derived/` files are
the authoritative frozen evaluation:

- `eval/retrieval/source-derived-queries.jsonl`
- `eval/retrieval/source-derived-review.csv`
- `eval/retrieval/source-derived-review.manifest.json`

They remain unchanged in the local worktree. Ignored local caches, `node_modules`,
and `idea_validator.db` are also not part of the transfer.

The intended clone command is:

```powershell
git clone --branch handoff/hamza-laptop-demo --single-branch https://github.com/fizzaniaz17-arch/idea-generator-go-no-go.git
Set-Location idea-generator-go-no-go
git rev-parse HEAD
```

Confirm the branch and exact current commit with:

```powershell
git ls-remote origin refs/heads/handoff/hamza-laptop-demo
git rev-parse HEAD
```

The printed hashes should match.

## Laptop and software

Target hardware: Intel Core i7-13620H, 8 GB RAM, Intel UHD integrated graphics,
512 GB SSD. No NVIDIA GPU is assumed.

Install:

- Windows 11 with PowerShell.
- Git for Windows.
- Docker Desktop with the Linux container backend and Docker Compose v2.
- Python 3.12 for local tests and scripts.
- Node.js 22 for the UI tests (`npm ci` uses the committed lockfile).
- Git LFS is not needed for the current repository. It has no tracked LFS
  objects; do not assume it will provide the adapter.

## Environment and ordinary Compose demo

From the cloned repository root:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set a private, local-only `POSTGRES_PASSWORD` in `.env`. Never commit `.env` or
copy its contents into an issue, log, or chat. For the standard heuristic
scorer demo, leave `SCORER_MODEL_BACKEND=heuristic` and
`SCORER_INSTALL_MODEL_RUNTIME=false`.

Start and check the application:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs --tail 100 gateway scorer
```

Open `http://127.0.0.1:8000`. Keep the Compose project running while using the
browser. To stop it without deleting persisted data:

```powershell
docker compose down
```

The complete Compose stack may be memory-constrained on an 8 GB machine. Close
other memory-heavy applications and start the heuristic-mode demo first. Do not
use `docker compose down -v` on a project whose database data must be retained.

## Adapter availability and installation

The documented December 6 training run reports TinyLlama
`TinyLlama/TinyLlama-1.1B-Chat-v1.0`, rubric v3, and a completed base-versus-
fine-tuned evaluation. The run output directory, adapter, raw trainer logs,
and raw evaluation JSON are absent from this checkout. GitHub has the
training/provenance reports but no adapter files or run directory. The remote
repository has no Git LFS objects or release assets containing the model.
Therefore **there is currently no adapter to install or load**. Do not retrain
it or silently treat the heuristic scorer as the trained model.

When the training owner supplies the exact official run artifact, keep it out
of source control and use this layout:

```text
models/
  adapter/
    adapter_model.safetensors
    adapter_config.json
  training_config.json
```

The trained adapter's recorded `adapter_model.safetensors` SHA-256 is
`99b9f9b4ae8f6bc87d9336129d065065ad9e28ddb1a64399e911f913fab53d58`. The
recorded adapter-directory hash is
`1d45cfccce68f9f45087a40a1cb5eb51816f82337f985d608e278a7b4907a581`; the
recorded training-config hash is
`6e6bad6ea3b16efef4e6ab93003b88bceeaf04afeb720390637679c07f1ef71b`. These
are values reported by the December 6 evidence, not hashes re-verified on
Hamza's laptop. Compare them with the supplied run before enabling the model.
The base tokenizer is fetched from the pinned public TinyLlama revision; no
adapter tokenizer file is currently available to check.

After the artifact and hashes have been independently confirmed, set these
values in the local `.env` and rebuild:

```dotenv
SCORER_MODEL_BACKEND=qlora
SCORER_INSTALL_MODEL_RUNTIME=true
SCORER_ADAPTER_PATH=/models/adapter
SCORER_MODEL_DEVICE=auto
```

```powershell
docker compose up --build -d scorer gateway
docker compose ps
Invoke-RestMethod http://127.0.0.1:8012/ready
```

The runtime checks the official training mode, base-model revision, rubric
version and adapter hash. It rejects missing or mismatched artifacts rather
than silently loading the heuristic backend. The documented official adapter
is v3 only; it does not demonstrate rubric v4.

## CPU and GPU limitations

The target Intel UHD graphics is not a CUDA device. The official NF4 QLoRA
training run used CUDA and cannot be reproduced on this iGPU. The scorer code
has a CPU inference path, but it loads the 1.1B base model in float32 when
CUDA is unavailable. The base weights alone are approximately 4.4 GB before
Python, model runtime, adapter, operating system, and the other Compose
services. CPU-only model inference on an 8 GB laptop is therefore **not
verified and not a reliable full-stack demo configuration**. No latency or
memory benchmark was measured on the target laptop.

Use the deterministic heuristic backend for the local Compose demonstration.
If the rubric requires a live QLoRA demonstration, obtain the artifact and test
on a machine with sufficient memory and a supported NVIDIA CUDA GPU; otherwise
report the model-backed demo as blocked. Do not claim that Intel UHD provides
CUDA acceleration.

## Demo and verification sequence

After cloning the published branch:

1. Follow the environment and Compose startup steps above.
2. Confirm the gateway and scorer are healthy with `docker compose ps`.
3. Open `http://127.0.0.1:8000`, save a profile, run Discover, and run Validate.
4. From a second PowerShell window in the repository, run:

   ```powershell
   python scripts/smoke_compose.py --base-url http://127.0.0.1:8000 --timeout 180
   ```

5. Run the local checks:

   ```powershell
   python -m pytest -q
   python -m ruff check .
   npm test
   docker compose --env-file .env.example config --quiet
   ```

The clean-clone verification passed at commit
`687dbfeef393ed4a68e1f68b4fc6c336de85487d`: 292 Python tests, Ruff, 9 UI
tests, Compose configuration validation, and an isolated Compose build/smoke.
The smoke waited for gateway health, saved a profile, returned five Discover
ideas, returned identical six-dimension Validate scores and
`INSUFFICIENT_EVIDENCE` on repeat, and retrieved the run trace. It used the
heuristic scorer. This verifies the published repository checkout, not the
missing QLoRA artifact or Hamza's hardware.

## Troubleshooting

- **Branch not found during clone:** confirm the exact branch spelling and
  visibility with `git ls-remote --heads origin`.
- **Docker command cannot connect:** start Docker Desktop and ensure its Linux
  container engine is running.
- **Port already allocated:** stop the process using port 8000 (and the
  service ports listed in `docker-compose.yml`) or coordinate a documented
  port change; do not change ports only on one laptop.
- **Database or services are unhealthy:** inspect `docker compose ps` and
  `docker compose logs --tail 100 postgres gateway scorer`; check that `.env`
  contains a local `POSTGRES_PASSWORD`.
- **Model startup says adapter/config/hash is missing:** return to heuristic
  mode. Obtain the complete official run files and verify their hashes before
  retrying QLoRA mode.
- **Out-of-memory or slow CPU inference:** stop QLoRA mode, restart using the
  default heuristic backend, and do not infer model quality from a failed or
  incomplete run.
