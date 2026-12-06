# Demo and viva guide

## Demo goal

Show the end-to-end student workflow and explain how evidence, deterministic
decision rules, and validation boundaries affect the result. Do not present
synthetic fixtures, AI-assisted retrieval labels, or historical model metrics
as live evidence.

## Suggested 5–7 minute walkthrough

1. **Orient the audience.** Explain that the app helps discover and assess
   project ideas; it returns Go, Pivot, No-Go, or Insufficient Evidence rather
   than treating a model score as a decision.
2. **Show profile and Discover.** Use a non-sensitive demo profile. Explain
   how profile constraints inform idea discovery and how retrieved evidence
   supports idea gaps.
3. **Show Validate.** Submit one prepared demo idea, review evidence and the
   six scoring dimensions (`demand_pain`, `competition`, `differentiation`,
   `feasibility`, `risk`, and `learning`), and show the deterministic verdict
   and its gates. Point out evidence IDs and any missing evidence.
4. **Show interaction and traceability.** If the demo environment is running,
   demonstrate clarification/approval, run progress, and the saved trace or
   history. Explain that budgets and replay are application controls, not
   evidence that a market claim is true.
5. **Close with evaluation scope.** Distinguish the synthetic retrieval
   benchmark from the captured-snapshot pilot. State that 42 retrieval
   decisions are explicitly user-approved; the other 58 are AI-assisted and
   unapproved. The validator checks structure, not human approval.

## Environment and honest fallback

The local Python and UI suites pass, Compose configuration parses, and the
Kubernetes manifests are syntactically valid. The Docker Linux engine and a
Kubernetes context are unavailable in the completion environment, so do not
claim a fresh container build, live deployment, HPA scale-out, or live
AgenticOps check. If the stack cannot be started for the presentation, use the
existing UI screenshots and test results, clearly labeled as captured
evidence rather than a live demo.

The optional hosted-model evaluator has tests and configurable OpenAI-compatible
endpoint support, but no provider is configured. The original QLoRA adapter
and saved evaluation report are absent from this checkout. Report the documented
historical training/evaluation results as historical evidence only; do not
claim a newly run base/fine-tuned/hosted comparison.

## Likely viva questions

### Why are there six scoring dimensions but four scorer groups?

The four groups are an implementation/work breakdown. Their combined output
covers six rubric dimensions: demand/pain, competition, differentiation,
feasibility, risk, and learning. The verdict engine validates and consumes all
six dimensions.

### What does the retrieval validator prove?

It proves that the review file has the expected schema and complete labels.
It does not prove that every label was manually reviewed. There are 42
explicitly approved decisions and 58 AI-assisted, unapproved labels.

### Are the retrieval scores representative?

No. The real-corpus pilot reuses 20 synthetic fixture queries and captured
snapshot text. The 100 candidates are retrieved top-five rows, not exhaustive
ground truth; live URLs and query suitability were not independently reviewed.
Recall@5 is therefore not computed, and the pilot is not a representative
human benchmark.

### What does the prepared-data hash mismatch mean?

The current source JSONL hash differs byte-for-byte from the historical run's
recorded source hash. However, its 384 records exactly match the combined
prepared 306/78 split, the idea IDs do not overlap, and the prepared test hash
matches the recorded test hash. This supports split content and isolation, but
does not prove the historical source bytes or recover the missing model run.

### Why is hosted evaluation not reported as complete?

The integration exists and is tested, but no endpoint, API key, or hosted model
is configured. A live result is only claimable after a successful run. Provider
data-retention terms must also be reviewed before sending evaluation examples.

### What are the principal remaining blockers?

The original adapter and saved run outputs are unavailable; hosted credentials
are not configured; Docker image builds and live Kubernetes checks cannot run
without their local services. These limits are recorded rather than replaced
with inferred or fabricated results.
