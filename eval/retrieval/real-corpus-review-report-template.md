# Real-corpus retrieval review report

> **Status: 42 user-approved decisions; 58 AI-assisted labels remain
> unapproved.** Query-set suitability remains to be confirmed. The automated
> labels are not human verification.

## Benchmark identity

- Corpus: `eval/cards.snapshot.json`
- Corpus SHA-256: `b454bfb2c765eccd91d22054cc093562fae23c89acea1936e83bec9609896775`
- Query input: `eval/retrieval/queries.jsonl`
- Query SHA-256: `f3c51b6b5853ae58622b8c5a8418953aefbe027df94c52f7f1943b5b12a61a3d`
- Query provenance: 20 existing synthetic fixture queries reused verbatim; not
  source-derived or observed user searches.
- Retrieval implementation/revision: `services.kb.src.main.search` at
  `review/manual-retrieval-progress-2026-12-07` commit
  `d756e1025ac76d5d70ed4ad26a3d5bdea8b1e1aa`
- Review CSV and manifest: `eval/retrieval/real-corpus-review.csv` and
  `eval/retrieval/real-corpus-review.manifest.json`

## Review coverage

- Queries: 20
- Retrieved candidates: 100 (top 5 per query)
- Populated labels: 100 (57 rated 0, 42 rated 1, 1 rated 2)
- Explicitly user-approved decisions: 42
- AI-assisted labels not explicitly approved: 58
- Labels pending: 0
- Reviewer field: Hamza Ahmad for all rows; this field does not prove human
  review. The stored review date remains 2026-12-06.
- Query suitability approved by: pending
- Candidate source distribution: see the generated manifest.

## Metrics

| Metric | Result | Notes |
|---|---:|---|
| Precision@5 (macro) | 0.4300 | Grade > 0 counts as relevant; denominator is 5 per query |
| nDCG@5 (macro) | 0.7565 | Graded gains: `2^label - 1`; evaluated within the reviewed top-5 window |
| Recall@5 | Not computed | Top-5-only judgments are not exhaustive corpus ground truth |

Two queries had no relevant candidate among their five results. The metrics
combine human-approved and AI-assisted labels; they are not independent human
ground-truth results. Strict CSV validation confirms structural completeness
only, not human verification. Do not apply the synthetic fixture's Recall@5
quality gate to this separate graded relevance review without a documented,
appropriate ground-truth design.

## Limitations and interpretation

- This query set is a pilot based on synthetic fixture query text. It does not
  establish quality for source-derived or actual user queries.
- The corpus snapshot is imbalanced: 1,302 Product Hunt, 100 GitHub, and 98
  Hacker News records.
- Live URL spot-checking was blocked: direct requests for the nine grade-2
  Product Hunt URLs returned HTTP 403; a browser check of Tuckmark showed a
  Cloudflare security challenge. The 33 grade-1 Product Hunt URLs were not
  individually fetched. Labels therefore reflect captured snapshot text only,
  not live-page confirmation.
- No semantic encoder or persistent vector index is evaluated; the current KB
  uses BM25, feature-hash cosine similarity, and a title/exact-term reranker.
- The original labels were assigned by Copilot from captured snapshot titles,
  summaries, and text at the user's request; 42 were later explicitly approved
  by the user, while 58 remain unapproved. The live-page checks described above
  were incomplete and did not verify candidate content.
- Scores are exploratory pilot results based on a mix of user-approved and
  AI-assisted labels, not a claim about actual user-query or production
  retrieval quality.

## Reproducibility

```powershell
python -m eval.retrieval.validate_review --csv eval/retrieval/real-corpus-review.csv
python -m eval.retrieval.score_review --csv eval/retrieval/real-corpus-review.csv --k 5
```
