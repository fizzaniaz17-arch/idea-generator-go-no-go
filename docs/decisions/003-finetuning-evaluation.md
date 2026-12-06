# Keep fine-tuning labels evidence-grounded

**Status:** The December 6 QLoRA run and base-versus-fine-tuned evaluation are
documented as complete, but their adapter and run artifacts are unavailable in
this checkout and the run is not independently reproducible here. An optional
OpenAI-compatible hosted evaluator is implemented and tested on the completion
branch. A live hosted comparison is blocked until provider configuration is
available. Final team sign-off remains outstanding.

**Context:** Fine-tuning needs examples that can be audited against the
six-dimension scoring rubric, and evaluation must not leak ideas between splits.

**Decision:** Record one rubric-versioned score per idea and dimension, with a
reason and references only to evidence included in that example. Split by
`idea_id`, not by row, and require at least 300 training rows plus 60 explicitly
human-checked test rows. Compare base, fine-tuned, and hosted models on the same
held-out examples.

**Evidence:** Merged PR #63 contains the approved human reviews. The
`experiment/official-qlora-2026-12-06` branch and PR #67 brought the training
pipeline and run evidence into `main`; the experiment branch includes the
300/60 floors and provenance checks. The documented run used 306 training rows
across 51 ideas and evaluated on 78 reviewed held-out rows across 13 disjoint
ideas. It did not use held-out labels for training or model selection. The
original adapter, run configuration, provenance, and saved evaluation report
were not found in the accessible checkout or any of the 39 remote branch
trees, so these metrics remain historical documentation rather than a
reproduced run. No live hosted comparison was run: this environment has no
configured hosted endpoint, model name, or API key. See
[`submission-evidence-2026-12-06.md`](../submission-evidence-2026-12-06.md)
for configuration, hashes, results, and limitations, and
[`../../jobs/finetune/README.md`](../../jobs/finetune/README.md) for the hosted
comparison instructions. PR #64 and PR #67 were subsequently merged into
`main`; the later 42-decision retrieval CSV remains on the review/completion
branch and has not been merged into `main`.
