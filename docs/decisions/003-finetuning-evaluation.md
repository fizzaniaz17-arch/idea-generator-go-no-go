# Keep fine-tuning labels evidence-grounded

**Status:** Proposed; data curation and training pending.

**Context:** Fine-tuning needs examples that can be audited against the
six-dimension scoring rubric, and evaluation must not leak ideas between splits.

**Decision:** Record one rubric-versioned score per idea and dimension, with a
reason and references only to evidence included in that example. Split by
`idea_id`, not by row, and require at least 300 training rows plus 60 explicitly
human-checked test rows. Compare base, fine-tuned, and hosted models on the same
held-out examples.

**Evidence:** The `member2/scorer-finetune` branch's
`jobs/finetune/prepare_dataset.py` validates scores, rubric versions, evidence
IDs, dimensions, idea-level splits, and the human-check count. It validates and
splits data; it does not create labels or train a model.
