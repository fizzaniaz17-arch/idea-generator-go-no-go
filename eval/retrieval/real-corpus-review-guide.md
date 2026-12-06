# Real-corpus retrieval relevance review

## What this review contains

`real-corpus-review.csv` contains the first five results from the KB's existing
retrieval implementation for each of the 20 query strings in
`queries.jsonl`. Those query strings are reused verbatim from the existing
synthetic evaluator fixture; its `relevant_card_ids` are deliberately ignored.
They are not source-derived queries or observed user searches, so this pilot
must not be described as representative real-user retrieval quality.

The candidates are actual records returned from `eval/cards.snapshot.json`.
The adjacent manifest records corpus/query SHA-256 hashes, counts, and source
distribution. Copilot initially assigned AI-assisted labels using the captured
source names, summaries, and text. As of 2026-12-07, the user has explicitly
approved 42 decisions; the other 58 labels remain AI-assisted and unapproved.
The CSV reviewer field is `Hamza Ahmad` for all rows, but that attribution does
not establish that every row was human-reviewed. The manifest and AI-use log
record the distinction. Strict validation checks structural completeness, not
human approval. The user reports faculty permission for this agent-assisted
review. Live page content was not verified: requests for the nine grade-2
Product Hunt URLs returned HTTP 403, a browser check of Tuckmark showed a
Cloudflare security challenge, and the 33 grade-1 URLs were not individually
fetched. Do not describe the 58 remaining AI-assisted ratings as human
verification.

The project owner should still decide whether these existing fixture queries
are suitable for the intended search task. Their suitability was not
independently approved before the AI-assisted labels were assigned. If
source-derived or observed user queries are required, supply those queries and
regenerate the CSV from that JSONL instead of treating this pilot as the final
benchmark.

## Rating scale

- **2 — directly relevant and useful:** the source substantially addresses the
  query's main need or is a useful match for its intended audience.
- **1 — partially or indirectly useful:** the source is meaningfully related
  but misses an important need, audience, or capability.
- **0 — not relevant:** the source does not materially help with the query.

Do not copy a synthetic fixture label into this CSV. If the captured source text
is insufficient to judge, leave the label blank and note the blocker; do not
guess. If independent live-source confirmation is required for the 58
unapproved labels, Hamza should verify the source URLs before claiming those
items as reviewed.

## Provisional batch screening

`batch-screening-assessments.jsonl` retains the provisional assessments first
prepared for 94 candidates when six manual decisions had been approved. The
derived provisional CSV, summary, and shortlist are regenerated against the
current review CSV and include only the 58 AI-assisted, unapproved candidates;
assessments corresponding to the 42 explicitly approved decisions are omitted
from those current outputs. All 58 remaining candidates currently screen as
obvious mismatches (provisional score 0), so the ambiguous/promising human
shortlist is empty. This remains an automated screen, not human verification.
Regenerate derived outputs with `python -m eval.retrieval.screen_review
--force`; the flag only replaces its three derived output CSVs. The source
assessment JSONL and original review CSV are not changed by the screening
command. Do not copy screening recommendations into `real-corpus-review.csv`
without explicit approval.

## Reviewer steps

1. Review the query text and decide whether it represents a plausible query for
   the intended product. Record concerns for the project owner; do not silently
   rewrite query text.
2. Open each `source_url`. Use `source_name` and `source_summary` only as
   navigation context; judge the source itself, not just keyword overlap.
3. Enter `0`, `1`, or `2` in `relevance_label`.
4. Enter your name or agreed reviewer ID, the review date as `YYYY-MM-DD`, and
   a short rationale that mentions the matching or missing user need.
5. If uncertain, discuss the case with a second reviewer before entering a
   label. Leave it blank until resolved.

### Borderline examples (guidance only; not benchmark records)

- A query asks for volunteer shift matching; a candidate is about volunteer
  profiles but says nothing about scheduling. It may be **1** only if the
  profiles materially help complete the shift-matching task; otherwise use **0**.
- A query asks for private offline notes; a candidate offers notes but requires
  cloud-only storage. That misses a central constraint and should not receive
  **2** merely because both mention notes.
- A query and source share words but solve unrelated problems. Keyword overlap
  alone is **0**, not **1**.

## Validation and scoring

From the repository root, prepare the CSV and its manifest:

```powershell
python -m eval.retrieval.prepare_review
```

Input and output paths must resolve inside the repository root. Copy external
query files into the repository before using them.

The generator refuses to overwrite an existing review CSV or manifest unless
`--force` is passed. Never regenerate over completed human reviews; use a new
output path or preserve a reviewed copy first.

Validate the intentionally pending file:

```powershell
python -m eval.retrieval.validate_review --csv eval/retrieval/real-corpus-review.csv --allow-pending
```

After reviewers finish, run strict validation and compute P@5/nDCG@5:

```powershell
python -m eval.retrieval.validate_review --csv eval/retrieval/real-corpus-review.csv
python -m eval.retrieval.score_review --csv eval/retrieval/real-corpus-review.csv --k 5
```

The scoring command reports macro Precision@K and graded nDCG@K over the
reviewed retrieval window (`2^grade - 1` gains). It also reports metrics only
for queries whose entire top-K window has explicit human decisions; these
partial-sample metrics are clearly scoped and are not a representative
benchmark. Overall metrics include both human-approved and AI-assisted labels
and must be described as mixed-label pilot results. It does not report
Recall@K: judging only the returned top five does not identify relevant sources
elsewhere in the 1,500-card corpus. Recall requires a separate exhaustive
relevant-source ground truth for every query.
