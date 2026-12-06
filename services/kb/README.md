# Knowledge Base Retrieval

The M6 `/search` endpoint loads the validated `eval/cards.snapshot.json` card
snapshot, applies optional `sources`, `niches`, `date_from` and `date_to` filters,
chunks each card while retaining its ID, then ranks relevant chunks with a hybrid
score:

- BM25 keyword relevance
- a deterministic 256-dimensional signed feature-hash vector cosine score
- a small exact-term/title reranker

Only the best matching chunk per card is returned, with a stable
`<card_id>#c<chunk_index>` evidence ID, quote, source URL, fetch time and component
scores. An empty or missing snapshot yields an empty result set; a malformed
snapshot is an explicit service error, not a fabricated fallback result.

The feature-hash vectors are a lightweight, dependency-free retrieval baseline;
they are not pretrained semantic embeddings. Replacing them with a measured
semantic encoder and persistent vector index is still required before claiming
semantic retrieval quality on the full ingested corpus.

## Local quality evaluation

`eval/retrieval/cards.json` is a small synthetic benchmark corpus, with
hand-authored relevance labels in `eval/retrieval/queries.jsonl`. It checks the
retrieval implementation and quality-gate wiring, not performance on the future
1,500-card live-source snapshot.

From the repository root:

```powershell
python -m eval.retrieval.evaluate
python -m pytest -q eval/retrieval/test_retrieval.py
```

The gate requires at least 20 queries and Recall@5 of at least 0.85. Report
results on a separately labelled, source-derived query set before treating that
threshold as evidence of production retrieval quality.

The evaluator accepts an explicit corpus and query file, for example:

```powershell
python -m eval.retrieval.evaluate --cards eval/cards.snapshot.json --queries path/to/reviewed-source-queries.jsonl
```

Each `relevant_card_ids` value must exist in the selected corpus; the evaluator
rejects mismatched IDs instead of reporting misleading zero scores. The
source-derived query file must be independently reviewed before its metrics are
used as quality evidence.
