# Evidence-Backed Ideation

The `/generate` endpoint builds idea hypotheses only from recurring-term
signals in the validated knowledge-base snapshot. It returns evidence cards,
a Gap Analyst summary, a Skeptic review, and a bounded Ideator/Gap Analyst/
Skeptic discussion.

```http
POST /generate
Content-Type: application/json

{
  "niches": ["education"],
  "min_support": 2,
  "max_ideas": 5,
  "max_rounds": 3
}
```

Debate rounds are limited to three. Every proposed idea includes card-linked
evidence IDs. If no recurring signal meets the evidence threshold, the service
returns an empty idea list rather than synthesizing an unsupported idea.

This is a deterministic baseline, not an LLM agent implementation. Repeated
terms do not establish unmet demand, market size, willingness to pay, or
competitive position. The Skeptic makes those evidence limits explicit; human
validation is still required.

Run focused tests from the repository root:

```powershell
python -m pytest -q tests/test_ideation.py
```
