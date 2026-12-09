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
distribution. At Hamza Ahmad's request, Copilot has now assigned AI-assisted
labels using the captured source names, summaries, and text. The CSV reviewer
field is `Hamza Ahmad`; the rationales, manifest, and AI-use log disclose that
the judgments were AI-assisted and based on the snapshot. The user reports
faculty permission for this agent-assisted review. Live page content was not
verified: requests for the nine grade-2 Product Hunt URLs returned HTTP 403, a
browser check of Tuckmark showed a Cloudflare security challenge, and the 33
grade-1 URLs were not individually fetched. Do not describe the ratings as
independent human verification.

The project owner should still decide whether these existing fixture queries
are suitable for the intended search task. Their suitability was not
independently approved before the AI-assisted labels were assigned. If
source-derived or observed user queries are required, supply those queries and
regenerate the CSV from that JSONL instead of treating this pilot as the final
benchmark.

## Earlier root-level source-derived packet

**Authoritative review file:** the final approved source-derived set is now
`source_derived/source-derived-review.csv` (19 approved queries, 95 candidates).
The root-level `source-derived-review.csv` described below is an earlier
20-query/100-candidate packet and is not the final frozen-set evaluation.
The selected root-level CSV lacks the required `evidence_quote` review field.
Preserve it if already being reviewed, but do not use it for the final metrics.
Do not copy its judgments into the final dataset without checking each query
and candidate; q018 has revised wording and q020 was rejected.

`source-derived-queries.jsonl` contains 20 candidate search queries written by
paraphrasing actual snapshot records; each query records its seed
`source_card_id`. This earlier set is not the approved and frozen 19-query
set. These generated prompts are not observed user searches. For the final
query wording, decisions, metadata, review protocol, and status, use
[`source_derived/source-derived-review-guide.md`](source_derived/source-derived-review-guide.md).

## Rating scale

- **2 — directly relevant and useful:** the source substantially addresses the
  query's main need or is a useful match for its intended audience.
- **1 — partially or indirectly useful:** the source is meaningfully related
  but misses an important need, audience, or capability.
- **0 — not relevant:** the source does not materially help with the query.

Do not copy a synthetic fixture label into this CSV. If the captured source text
is insufficient to judge, leave the label blank and note the blocker; do not
guess. If the instructor requires human confirmation of AI-assisted ratings,
Hamza should verify the source URLs and update the labels before claiming human
review.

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

## Final dataset validation and scoring

Use the authoritative 19-query CSV and follow the exact ordered process in
[`source_derived/source-derived-review-guide.md`](source_derived/source-derived-review-guide.md).
The only pre-review validation is structural validation with pending labels
allowed:

```powershell
python -m eval.retrieval.validate_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv `
  --allow-pending
```

Only after all 95 candidates have human labels, evidence, reviewer/date, and
rationales should strict validation run, followed by scoring:

```powershell
python -m eval.retrieval.validate_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv
python -m eval.retrieval.score_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv `
  --k 5
```

The scoring command performs strict validation before calculating macro P@5
and graded nDCG@5 (`2^grade - 1` gains), and reports annotation count and
validation status. It does not report Recall@5 because top-five judgments are
not exhaustive ground truth.
