# Idea Generator with Go / No-Go

**CS4032 — Software Construction and Development**  
**Repository:** https://github.com/fizzaniaz17-arch/idea-generator-go-no-go

An interactive multi-agent system that helps students discover suitable project ideas and validate them with evidence-backed Go / PIVOT / NO-GO / INSUFFICIENT EVIDENCE results.

## Team

| Role | GitHub name |
|---|---|
| Member 1 — Repository owner | `fizzaniaz17-arch` |
| Member 2 — Collaborator | _Add GitHub username_ |

Both members must write code, review the other member's pull requests, maintain the AI-usage log, and be able to explain every module.

## Work division

### Member 1

Owns the application, orchestration, decision engine, and application testing:

- M1: Gateway, login, profile, UI, API input validation, and live progress
- M2: PostgreSQL models, migrations, Redis cache, repositories, and services
- M3: Discover and Validate state machines, parallel agents, retries, budgets, and replay
- M11: Deterministic verdict engine, gates, weights, thresholds, sensitivity, and what-if
- M12: Claim critic and guardrails
- Verdict-engine, API, UI, guardrail, and integration tests
- Gateway and verdict documentation

**Primary folder ownership**

```text
services/gateway/
services/profile/
services/orchestrator/
services/verdict/
services/critic/
tests/
config/
rubrics/
```

### Member 2

Owns data collection, retrieval, AI scoring, observability, and deployment:

- M4: Three scout sources, scheduling, and source failure handling
- M5: Controlled internet tool layer, allow-list, robots.txt, sanitization, and rate limits
- M6/M6i: Idea cards, deduplication, chunking, embeddings, and hybrid retrieval
- M7: Niches, trends, gaps, and coverage reports
- M8: Ideator, Gap Analyst, and Skeptic
- M9/M10: Parallel scorers and fine-tuned scoring model
- M10t/M13: Fine-tuning pipeline, traces, budgets, evaluation, drift, and metrics
- M14: Docker, Compose, Kubernetes, GitHub Actions, Jenkins, and deployments

**Primary folder ownership**

```text
services/scouts/
services/tools/
services/kb/
services/niche/
services/ideation/
services/scorer/
services/model/
services/agentops/
jobs/
eval/
k8s/
.github/workflows/
```

Shared files require a separate issue and pull request, even for small edits:

- `README.md`
- `docker-compose.yml`
- root dependency manifests
- `.env.example`
- shared JSON schemas
- submission report and evidence

## Implementation phases

1. **Skeleton (both members):** repository, local setup, gateway, health endpoints, and one Docker image.
2. **Thin vertical slice (both members):** submit an idea, retrieve evidence, produce a score, and return a verdict.
3. **Discover workflow (Member 1 + Member 2):** profile, niches, gap ideas, debate, and ranked results.
4. **RAG and scoring (Member 2):** ingestion, retrieval, six rubrics, scorers, and fine-tuning pipeline.
5. **Verdict and experience (Member 1):** all gates, what-if, challenge, history, comparison, and live traces.
6. **AgenticOps and platform (Member 2):** budgets, replay, evaluation, metrics, Kubernetes, CI/CD, and rollout.
7. **Documentation and submission (both members):** report, screenshots, AI log, DDRs, contribution table, and demo rehearsal.

## Recommended first milestone

Deliver one working vertical slice:

1. User can register and save a profile.
2. User can submit an idea.
3. The system retrieves at least three seeded evidence cards.
4. Four dimensions are scored.
5. M11 returns a deterministic verdict.
6. `/health`, `/ready`, `/runs/{id}`, and `/runs/{id}/trace` work.
7. Gateway and verdict services run in Docker.
8. Unit tests and component tests pass.

## Start development

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn services.gateway.src.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## Docker

```powershell
Copy-Item .env.example .env
# Edit .env and set a local-only POSTGRES_PASSWORD.
docker compose up --build
```

## Tests

```powershell
python -m pytest -q
python -m ruff check .
```

## Git workflow

Never push directly to `main`. Protect `main` so changes require:

- A pull request
- A successful required status check
- At least one approving review from the other member

Use conventional commits:

```text
feat(verdict): add duplicate gate
fix(kb): deduplicate cards by URL
test(scouts): cover source timeout
docs(readme): divide team responsibilities
```

Branch names:

```text
member1/<short-task>
member2/<short-task>
```

One issue must exist for every task, and each pull request must reference its issue.

## Pull request checklist

- [ ] The issue number is included.
- [ ] Only the intended module or document is changed.
- [ ] Tests are added or updated.
- [ ] No API keys or passwords are committed.
- [ ] `/health` and `/ready` remain functional where applicable.
- [ ] Trace and evidence behavior is preserved.
- [ ] The other member reviewed and approved the PR.

## Requirements outside module ownership

The following must be completed jointly and evidenced at submission:

- Protected `main`, pull requests, merge-conflict PR, and green/failing CI runs
- Green/failing Jenkins runs
- Fine-tuning dataset and comparison
- Retrieval quality gate
- AgenticOps traces and replay
- Kubernetes deployment, rollback, NetworkPolicy test, and dashboard
- Report, screenshots, AI-usage log, design decisions, and contribution table

See [the detailed team work plan](TEAM_WORK_PLAN.md) and [architecture decisions](docs/decisions/) before starting.

Member 1 should follow [MEMBER1_ROADMAP.md](MEMBER1_ROADMAP.md) for issue, branch, test and pull-request sequencing.
