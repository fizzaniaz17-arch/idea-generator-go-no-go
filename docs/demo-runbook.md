# Demo runbook

**Target:** a 5-minute project demonstration using the local Docker Compose app.
**Readiness:** the Compose acceptance smoke passed on 2026-12-09. Rehearse once
on the machine and network that will be used for the presentation.

## Before the demo

1. From the repository root, start Docker Desktop and use the existing
   local-only `.env` configuration. Confirm the project services are healthy:

   ```powershell
   docker compose up -d
   docker compose ps
   ```

2. Confirm gateway readiness in PowerShell:

   ```powershell
   (Invoke-WebRequest http://127.0.0.1:8000/ready).Content
   ```

   Do not begin if the gateway is not ready or its database/cache dependencies
   are unavailable.

3. Use a fresh demo-only account and synthetic profile details. Do not enter
   personal or production credentials. Have the account email/password ready
   locally; do not put them in slides, screenshots, logs, or this runbook.
4. Open `http://127.0.0.1:8000/` in a clean browser tab. Keep the terminal
   available as a fallback for the smoke command:

   ```powershell
   python scripts/smoke_compose.py --base-url http://127.0.0.1:8000 --timeout 180
   ```

   This creates a synthetic local account and run records.

## Five-minute walkthrough

1. **Purpose (30 seconds):** explain that the app helps students discover and
   validate project ideas. Its verdict engine is deterministic; it can return
   GO, PIVOT, NO-GO, or INSUFFICIENT EVIDENCE rather than guessing when support
   is weak.
2. **Profile (45 seconds):** create/sign in to the demo-only account, enter a
   course-project goal, a small weekly time budget, team size, education
   interests, and available technology. Save the profile.
3. **Discover (60 seconds):** search the `education` niche with a small budget.
   Point out the returned idea cards and their evidence-backed scores. Treat
   results as decision support, not guarantees of market success.
4. **Validate (90 seconds):** use the prefilled study-planning example or enter
   “Campus project handoff planner,” describing a tool that helps student
   teams assign follow-up tasks after meetings. Submit it with an education
   tag. Walk through the six dimensions, evidence and reasons, then the
   deterministic verdict. The rehearsed local smoke returned
   `INSUFFICIENT_EVIDENCE`; explain that this is the intended safe outcome when
   evidence is insufficient, not a failed run.
5. **Trace and history (60 seconds):** show the run progress/trace and saved
   idea history. If time allows, point out that the UI supports comparison and
   follow-up versions.
6. **Close (15 seconds):** summarize the evidence-to-decision flow and name one
   limitation honestly: the local Compose smoke used the heuristic scorer, not
   the RTX 5060 QLoRA runtime.

## Demo guardrails

- The verified local smoke saved a profile, returned five Discover ideas,
  produced identical six-dimension Validate results on repeat, and retrieved
  the run trace.
- Do not claim that the demo is using QLoRA unless the active scorer readiness
  response confirms the QLoRA model. The latest verified Compose smoke used
  the heuristic scorer.
- Do not present historical Kubernetes or Jenkins records as a current live
  deployment or Jenkins run. No live Jenkins evidence is verified yet.
- Keep the unsigned submission PDF and signature status separate from the
  product walkthrough. The code merge and successful GitHub checks do not
  constitute final submission sign-off.

## If something goes wrong

- If `/ready` fails, do not improvise with a broken live stack. Show the
  application architecture and use the recorded smoke output as test evidence,
  clearly labeling it as a prior local run.
- If Discover returns no ideas, try the education niche once, then continue to
  Validate and explain that Discover depends on available local evidence.
- If Validate returns `INSUFFICIENT_EVIDENCE`, show the reasons and explain the
  abstention behavior; do not change inputs until a preferred verdict appears.
