# Source-derived retrieval review

## Dataset and scope

`source-queries.jsonl` contains 19 reviewed source-derived query candidates.
Each query preserves its reviewed ID, final wording, and original seed-card
mapping. `source-query-decisions.jsonl` records all 20 decisions, including
the rejected `source-q020`. These are reviewed source-derived prompts, not
observed user searches. The decision log records query suitability only; it
does not provide relevance labels for retrieved candidates.
The query file is approved and frozen for this review; its SHA-256 is recorded
in the manifest.

The generated `source-derived-review.csv` contains the results of the existing
knowledge-base search over the captured `eval/cards.snapshot.json` corpus.
Nothing in this dataset changes or replaces the separate synthetic benchmark
or the earlier root-level retrieval review files.

## Retrieval procedure and evidence

From the repository root, run:

```powershell
python -m eval.retrieval.source_derived.prepare_source_review
```

The script loads and validates the captured corpus, verifies every query's
seed card, and calls `services.kb.src.main.search` for each query with a
default limit of five. Search uses the existing hybrid implementation:
normalized BM25 keyword score, hashed-token embedding cosine score, and
reranking score, combined with weights 0.55, 0.25, and 0.20. The KB returns
the best chunk per card and deterministically sorts equal scores by card ID
and chunk index. No source filter is applied.

Retrieval rank and score are copied from the ordered KB results; rankings and
scores are not edited. Seed IDs record query provenance only. A matching seed
is not automatically considered relevant and is not removed from results.
Each row retains card source metadata, timestamps, score components, evidence
ID, and the exact retrieved chunk text. `evidence_quote` is reserved for the
reviewer's manually selected supporting quote and therefore starts blank,
along with all other annotation columns.

The adjacent manifest records the corpus, query, and decision-log hashes,
retrieval configuration, verified seeds, candidate count, and pending review
status. It separately records query-set approval, preparation validation,
human-review progress, strict annotation-validation status, and final metric
status. At preparation time, structural validation allows blank labels;
strict final annotation validation is marked not run, and metrics are marked
not calculated. Search rankings are deterministic for the same corpus and
code; the retrieval timestamp is run metadata and will differ on a later run.

The generator writes only to this source-derived directory and refuses to
overwrite an existing CSV or manifest. Choose a new output path to preserve a
prior run. An input seed missing from the corpus is a hard error naming the
missing query and seed; the script never silently skips it or substitutes a
different card.

## Candidate annotation

Use the established 0–2 relevance scale:

- **2 — Relevant:** directly addresses the main need expressed by the query.
- **1 — Partially relevant:** related to the query but misses an important
  requirement or offers only indirect value.
- **0 — Not relevant:** does not materially help address the query.

For every label, reviewers must provide a concise factual `evidence_quote`,
their reviewer identity, the actual review date (`YYYY-MM-DD`), and a
`rationale` explaining the match or gap. Open and inspect the source when
possible; do not infer unsupported features from the product name or query
seed. Leave a row unlabeled if its source evidence is insufficient, and
resolve uncertainty with another reviewer before entering a judgment.

The CSV columns `retrieval_quote` and `retrieval_evidence_id` preserve the
retriever's returned chunk and evidence reference. They are not substitutes
for a reviewer's `evidence_quote`.

## Validation and scoring

Validate that the generated file is structurally valid while labels are
pending:

```powershell
python -m eval.retrieval.validate_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv `
  --allow-pending
```

After annotation, run strict validation and compute P@5 and nDCG@5:

```powershell
python -m eval.retrieval.validate_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv
python -m eval.retrieval.score_review `
  --csv eval/retrieval/source_derived/source-derived-review.csv `
  --k 5
```

The scoring command also performs strict validation before calculating
metrics, and its report includes the completed annotation count and strict
validation status. Do not report retrieval-quality metrics until labels are
complete and strict validation passes. Top-five judgments do not establish
exhaustive relevance ground truth, so Recall@5 must not be reported.

The raw scorer JSON for the completed review is preserved in
`source-derived-score.json`. For this run, `source-q007` ("How do I schedule
containers reliably across a production cluster?") has no relevant candidate
among its five retrieved results.

### Metric definitions

- **Precision@5:** for each query, count candidates in ranks 1–5 with a
  relevance label greater than 0 and divide by 5. The reported value is the
  macro-average across all queries.
- **nDCG@5:** for each query, calculate DCG from ranks 1–5 using gain
  `2^relevance_label - 1` (labels 0, 1, and 2 therefore have gains 0, 1, and
  3) and discount `log2(rank + 1)`. Divide by ideal DCG, formed by sorting that
  query's judged candidate labels in descending order, then macro-average
  across queries. A query with no relevant candidates has nDCG@5 of 0.

These are retrieval-component metrics only. They do not measure the overall
Idea Generator or the quality of its go/no-go predictions.
