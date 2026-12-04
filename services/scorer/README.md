# Scoring Service

The service provides a deterministic baseline for the six versioned rubric
dimensions: demand pain, competition, differentiation, feasibility, risk, and
learning. Each dimension has its own validated feature and score schema.

`POST /score` evaluates one rubric dimension. `POST /score-all` evaluates all
six dimensions concurrently and returns results in stable rubric order.
Scores remain between 0 and 5, include confidence and rubric version, and
carry through evidence IDs supplied with the request.

Competitor counts, differentiators, risk flags, skill priorities, and build
estimates must be explicit inputs. Missing information receives a neutral,
low-confidence score rather than a fabricated favorable assessment. The
current model label is `heuristic-scorer@v1`; this is not a trained 1B–3B
model and is not the M10 fine-tuning deliverable.

Run focused tests from the repository root:

```powershell
python -m pytest -q tests/test_scorer.py
```
