# AI review of scorer test annotations — 2026-12-06

## Review status

This is an AI-authored audit, not human review. It does **not** satisfy the
dataset's `human_checked` requirement. The source branch was
`member2/scorer-student-annotation` at `f99c94273fd34443624b4c542287bb229a483225`.
All 78 held-out records were examined across the six v3 dimensions, with the
scenario facts, profile, label rationale, and cited evidence IDs checked
against the rubric. All records describe synthetic scenarios; none is real
market validation or an actual student submission.

The source had 78 test records in 13 idea groups and zero human-checked rows.
The source `human_checked` flags remain false. The source commit's `annotator`
field is not treated as proof of individual human approval.

## Per-example score audit

Scores are shown in this order: demand/pain, competition, differentiation,
feasibility, risk, learning. Every cell represents one individually examined
dimension label (78 labels total). Except for the explicitly listed learning
findings below, the reasons were consistent with the structured synthetic
facts and the cited scenario/demand evidence. “Consistent” means internally
consistent with this fictional benchmark only; it does not validate any
real-world claim.

| Test idea ID | Scenario | Demand | Competition | Differentiation | Feasibility | Risk | Learning | AI review |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `synthetic-student-bilingual-campus-guide-weak` | Weak | 1 | 0 | 1 | 1 | 1 | 5* | Learning label corrected: exact priority match |
| `synthetic-student-campus-energy-observations-redundant` | Redundant | 1 | 0 | 0 | 1 | 3 | 1 | Learning fit is ambiguous; retain for human review |
| `synthetic-student-club-expense-reconciliation-unrealistic` | Unrealistic | 0 | 0 | 0 | 0 | 0 | 1 | Consistent with supplied synthetic facts |
| `synthetic-student-club-expense-reconciliation-weak` | Weak | 1 | 0 | 1 | 1 | 1 | 5* | Learning label corrected: exact priority match |
| `synthetic-student-club-site-security-check-unrealistic` | Unrealistic | 0 | 0 | 0 | 0 | 0 | 1 | Consistent with supplied synthetic facts |
| `synthetic-student-club-site-security-check-weak` | Weak | 1 | 0 | 1 | 1 | 1 | 5* | Learning label corrected: exact priority match |
| `synthetic-student-course-team-planning-strong` | Strong | 5 | 5 | 5 | 5 | 5 | 5 | Consistent with supplied synthetic facts |
| `synthetic-student-internship-application-tracker-redundant` | Redundant | 1 | 0 | 0 | 1 | 3 | 1 | Learning fit is ambiguous; retain for human review |
| `synthetic-student-library-seat-status-incomplete` | Incomplete | 0 | 2.5 | 2.5 | 2.5 | 2.5 | 2.5 | Neutral values are reasoned unknowns, not measured outcomes |
| `synthetic-student-library-seat-status-unrealistic` | Unrealistic | 0 | 0 | 0 | 0 | 0 | 1 | Consistent with supplied synthetic facts |
| `synthetic-student-public-transport-feedback-strong` | Strong | 5 | 5 | 5 | 5 | 5 | 5 | Consistent with supplied synthetic facts |
| `synthetic-student-public-transport-feedback-unrealistic` | Unrealistic | 0 | 0 | 0 | 0 | 0 | 1 | Consistent with supplied synthetic facts |
| `synthetic-student-surplus-meal-coordination-weak` | Weak | 1 | 0 | 1 | 1 | 1 | 5* | Learning label corrected: exact priority match |

## Findings and corrections

Four test learning labels in the supplied CSV/JSONL were internally
contradictory: each scored learning fit as 1 and said the priorities did not
match, while `skills_to_learn` and `profile.learning_priorities` both
explicitly contained `advanced machine learning`. The v3 learning anchor
defines 5 as directly teaching high-priority portfolio skills. The AI review
therefore corrected those four synthetic labels from 1 to 5, with a rationale
stating the exact match. The builder now applies the same rule to every weak
scenario; 12 corresponding training labels were also corrected to keep
regeneration deterministic. The CSV and derived JSONL were regenerated from
the updated builder. The separate market-reference CSV was not used.

Two redundant-scenario learning labels remain ambiguous: “web interface
basics” is related to “user interface design,” but the supplied rationale
calls the fit limited. No score was changed for either case; a human reviewer
should decide whether that is a meaningful portfolio match.

No demand, competition, differentiation, feasibility, or risk label was
changed in the test set. Synthetic signal counts, market scans, capacity
estimates, and risk checklists were treated as fictional premises only. Where
the label cites the synthetic scenario, that ID exists in the same example;
the demand labels cite the provided simulated-signal IDs. No held-out record
was used for training or hyperparameter selection.

## Remaining approval

This audit cannot turn AI review into human review. At least 60 of the 78 test
rows still need genuine human approval before official preparation and
evaluation can pass. A human reviewer should specifically examine the two
ambiguous learning labels and confirm or revise the four AI corrections, then
commit the approval in the annotation source. No `human_checked` value was
changed by this audit.
