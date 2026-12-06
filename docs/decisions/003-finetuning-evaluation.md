# Keep fine-tuning labels evidence-grounded

**Status:** Implemented on the isolated official QLoRA experiment branch;
training and base-versus-fine-tuned evaluation are complete. Hosted-model
comparison and final team sign-off remain outstanding.

**Context:** Fine-tuning needs examples that can be audited against the
six-dimension scoring rubric, and evaluation must not leak ideas between splits.

**Decision:** Record one rubric-versioned score per idea and dimension, with a
reason and references only to evidence included in that example. Split by
`idea_id`, not by row, and require at least 300 training rows plus 60 explicitly
human-checked test rows. Compare base, fine-tuned, and hosted models on the same
held-out examples.

**Evidence:** Merged PR #63 contains the approved human reviews. The isolated
`experiment/official-qlora-2026-12-06` branch retains the 300/60 floors and
validates the actual held-out file and adapter provenance. The run used 306
training rows across 51 ideas and evaluated on 78 reviewed held-out rows across
13 disjoint ideas. It completed NF4 QLoRA and base-versus-fine-tuned evaluation;
it did not use held-out labels for training or model selection. No hosted-model
comparison was run. See
[`submission-evidence-2026-12-06.md`](../submission-evidence-2026-12-06.md)
for configuration, hashes, results, and limitations. PR #64 was subsequently
merged into `main`, which now contains its reviewed-holdout preflight. PR #66
was merged at `ee42cf42b651001a0517a8a245c241a4eb3b3417`; follow-on documentation
and retrieval-evaluator commits on the experiment branch are not yet in `main`.
