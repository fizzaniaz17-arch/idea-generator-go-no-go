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

## Product Hunt market-reference packet

The current corpus can seed an annotation packet from 64 distinct, launched Product Hunt
products:

```powershell
python -m jobs.finetune.build_annotation_sheet
```

This writes `eval/scorer-annotation.csv` with 384 rows (one row per idea and rubric dimension).
The deterministic default split has 306 training rows and 78 test rows. The sheet includes
similarity-selected cards as evidence leads, with their source URLs. Similarity is only a way to
find material to inspect; it does not prove demand or that a card is a direct competitor. These
are existing products, not student-submitted concepts, and no student profile, time budget, or
learning priorities are present. Rebuilding the packet preserves the same deterministic Product
Hunt record IDs and URLs while adding explicit source-type provenance fields; labels stay blank.

Use the version-3 scoring anchors in `rubrics/`. Fill `score` (0–5), `reason`, and
`evidence_ids_json` for every row. Cite only evidence IDs present in that row; use `[]` when the
judgment is not supported by any supplied evidence. Mark `human_checked` as `true` only after a
person has checked the score and rationale. Missing profile or project details must be called
out in the reason rather than guessed. The score and reason columns are intentionally blank;
this packet is not yet a training dataset.

After a person completes and reviews labels, convert and validate the CSV. Blank labels are
intentionally rejected.

```powershell
python -m jobs.finetune.convert_annotation_sheet `
  --input eval/scorer-annotation.csv `
  --output eval/scorer-market-reference-labelled-set.jsonl
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-market-reference-labelled-set.jsonl `
  --output-dir jobs/finetune/market-reference-prepared
```

The converter refuses blank or malformed labels. The preparation step then enforces the 300-row
training minimum and at least 60 human-checked examples in the test split. Never mark unreviewed
labels as human-checked.

## Synthetic student scenario packet

The primary scorer scenarios are student-focused and clearly identified as synthetic. Rebuild the
student packet and the market-reference sheet with:

```powershell
python -m jobs.finetune.build_student_annotation
python -m jobs.finetune.build_annotation_sheet
```

Outputs:

- `jobs/finetune/scorer-annotation.csv`: 64 synthetic scenarios × six v3 dimensions (384 labeled
  rows), attributed to `Hamza Ahmad`; all `human_checked` values remain `false`.
- `eval/scorer-annotation-review.md`: row-group review triage, score distributions, and missing
  scenario information.
- `eval/scorer-annotation.csv`: 64 launched Product Hunt products × six dimensions (384
  blank-label market-reference rows), preserving URLs and provenance.

Each student scenario includes synthetic scenario evidence, and where text similarity finds a
Product Hunt card, it is included as a separately identified market-reference lead. Similarity does
not prove demand or that a card is a direct competitor. No simulated person, interview, or research
result is real.

Convert the student packet to the scorer JSONL format:

```powershell
python -m jobs.finetune.convert_annotation_sheet `
  --input jobs/finetune/scorer-annotation.csv `
  --output eval/scorer-labelled-set.jsonl
```

The converter accepts multiple CSV inputs, but refuses blank labels. Do not include the blank
market-reference sheet in JSONL until its rows have defensible scores, reasons, and citations. It
validates the six v3 dimensions, label range, reason, evidence IDs, evidence source metadata,
scenario provenance, duplicate IDs, and review flags.

The generated student packet splits 306 rows for training and 78 rows for testing, grouped by
`idea_id`. None of the 78 test rows has been human-checked. Review the rows marked `test` in
`jobs/finetune/scorer-annotation.csv`, then set `human_checked=true` only on rows personally reviewed
and approved. The converter may succeed while preparation correctly remains blocked.

After at least 60 test rows are genuinely human-checked, prepare the grouped split:

```powershell
python jobs/finetune/prepare_dataset.py `
  --input eval/scorer-labelled-set.jsonl `
  --output-dir jobs/finetune/prepared
```

The preparation step requires at least 300 training rows, all six dimensions in both splits, at
least 60 human-checked test rows, and no idea-ID leakage. Do not start fine-tuning until those
checks pass.

## Student profile setup

The profile UI is the `Student profile` panel on the gateway home page
(`http://127.0.0.1:8000/`). After signing in, use **Fill Hamza's confirmed identity** to populate
only Hamza Ahmad, Software Engineering, FAST-NUCES, Islamabad Campus, then click **Save profile**.
All other fields are blank until Hamza supplies them. The schema and UI separate skills from
learning priorities and provide optional skill levels, career priorities, budget, available
technology, compute, time, interests, and project goal. Unknown capacity produces an unknown
feasibility gate rather than a guessed default.

| UI field | Why needed | Example only |
|---|---|---|
| Skills and skill levels | Describe current capability without guessing. | `Python: beginner, SQL: beginner` |
| Learning priorities | Score learning fit against stated goals. | `API design, automated testing` |
| Career priorities for this project | Align the project with current career aims. | `Open-source experience` |
| Hours/week and weeks available | Compute feasibility capacity. | `6` hours/week for `10` weeks |
| Team size | Compute shared build capacity. | `2` |
| Project budget and compute | Check cost and infrastructure constraints. | `USD 25`, `laptop` |
| Available technology | Limit ideas to available tools. | `Python, SQLite, free hosting` |
| Interests and project goal | Tailor discovery and verdict weights. | `Education`, `course_project` |

Leave unknown fields empty; examples are not Hamza's information.

The training run remains a separate deliverable: train a 1B–3B open model with LoRA/QLoRA,
merge the adapter, quantify if needed, and serve behind `/score`, `/health`, and `/ready`.
Record base, fine-tuned and hosted-model agreement, valid JSON rate, real evidence-ID rate,
latency and cost. Never commit model weights or credentials.
