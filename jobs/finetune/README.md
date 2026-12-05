# Fine-tuning pipeline

The fine-tuning dataset is separate from the retrieval fixtures and verdict examples. Do not
derive human scores from the heuristic scorer or mark synthetic labels as human-checked.

Each JSONL row in the scorer dataset has this shape:

```json
{
  "example_id": "idea-001-demand",
  "idea_id": "idea-001",
  "idea": {"problem": "A concise problem statement"},
  "profile": {},
  "evidence": [{"evidence_id": "card-001#c0", "text": "Verbatim or summarized evidence"}],
  "dimension": "demand_pain",
  "rubric_version": "demand_pain@v3",
  "label": {
    "score": 3,
    "reason": "Why this score follows from the supplied information.",
    "evidence_ids": ["card-001#c0"]
  },
  "human_checked": true
}
```

`idea_id` is the group key used to prevent ideas leaking between training and test sets.
Evidence IDs cited by a label must be present in that row. Empty evidence is allowed when
the example represents a lack of evidence. A label must include a score from 0–5, a rationale,
and zero or more valid evidence IDs.

Prepare splits from a curated JSONL file:

```powershell
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared
```

The command requires at least 300 training examples across all six dimensions, makes a reproducible
80/20 split by `idea_id`, and requires at least 60 `human_checked` examples in the test split.
It writes `train.jsonl`, `test.jsonl`, and a `manifest.json` to the output directory. Reviewers
should inspect the split manifest and labels before training. Input and output paths must resolve
inside the repository workspace.

The training run remains a separate deliverable: train a 1B–3B open model with LoRA/QLoRA,
merge the adapter, quantify if needed, and serve behind `/score`, `/health`, and `/ready`.
Record base, fine-tuned and hosted-model agreement, valid JSON rate, real evidence-ID rate,
latency and cost. Never commit model weights or credentials.
