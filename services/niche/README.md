# Niche and Trend Analysis

The `/analyze` endpoint summarizes the validated knowledge-base snapshot by
niche, collection-date window, recurring terms, and source coverage.

```http
POST /analyze
Content-Type: application/json

{
  "niches": ["education"],
  "window_days": 30,
  "min_support": 2
}
```

`niches` is optional, `window_days` is bounded from 7 to 365, and `min_support`
is the minimum number of distinct cards required for a recurring-term
candidate. The response includes source counts, missing sources, date coverage,
trend counts, and card-linked candidate evidence.

When cards have no explicit niche tags, the service uses a fixed keyword
taxonomy and marks unmatched cards as unclassified. It does not infer a niche
from model output. Trends compare equal-length windows based on `fetched_at`;
they measure snapshot collection activity, not market demand. Recurring
adjacent terms are only evidence-linked candidates for human review, not
validated market gaps.

Run the focused tests from the repository root:

```powershell
python -m pytest -q tests/test_niche.py
```
