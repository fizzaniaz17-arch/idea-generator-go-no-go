# Scorer annotation review report

This report accompanies the v3 annotation sheet. All scenarios are explicitly synthetic; they are not real student submissions, interviews, surveys, or market research. All 78 held-out annotation records have been human-reviewed and approved. The 306 training records remain unchecked and unchanged.

## Summary

- Synthetic student scenarios: 64.
- Dimension annotations: 384.
- Training records: 306.
- Held-out records: 78 across 13 examples, with six dimensions each; all 78/78 have been human-reviewed and approved.
- The 306 training records were not marked as human-reviewed.
- Held-out examples 10 (`synthetic-student-bilingual-campus-guide-weak`) and 11 (`synthetic-student-club-site-security-check-weak`) received approved learning-rationale corrections. Both learning scores remain 1.
- The preparation pipeline requires at least 60 manually reviewed test rows; the complete 78-row held-out set has been reviewed.
- Straightforward-to-audit scenario groups: 16 strong cases (96 rows); their evidence is still synthetic.

## Score distribution

| Dimension | Score counts |
|---|---|
| demand_pain | 0: 24, 1: 24, 5: 16 |
| competition | 0: 32, 2.5: 16, 5: 16 |
| differentiation | 0: 16, 1: 16, 2.5: 16, 5: 16 |
| feasibility | 0: 8, 1: 24, 2.5: 16, 5: 16 |
| risk | 0: 8, 1: 16, 2.5: 16, 3: 8, 5: 16 |
| learning | 1: 32, 2.5: 16, 5: 16 |

## Rows straightforward to audit

The following strong scenario groups include explicit synthetic demand signals, market assumptions, a bounded estimate, a risk note, and matched learning priorities. Their scores follow the stated v3 anchors, but the assumptions are fictional. Held-out annotations in this set are covered by the review status above; this does not validate the assumptions against real-world evidence:

- `synthetic-student-course-team-planning-strong` (all six dimensions)
- `synthetic-student-surplus-meal-coordination-strong` (all six dimensions)
- `synthetic-student-accessible-web-checks-strong` (all six dimensions)
- `synthetic-student-dependency-change-explainer-strong` (all six dimensions)
- `synthetic-student-campus-route-access-strong` (all six dimensions)
- `synthetic-student-wellbeing-resource-map-strong` (all six dimensions)
- `synthetic-student-club-expense-reconciliation-strong` (all six dimensions)
- `synthetic-student-repair-shop-bookings-strong` (all six dimensions)
- `synthetic-student-public-transport-feedback-strong` (all six dimensions)
- `synthetic-student-small-farm-irrigation-log-strong` (all six dimensions)
- `synthetic-student-library-seat-status-strong` (all six dimensions)
- `synthetic-student-internship-application-tracker-strong` (all six dimensions)
- `synthetic-student-lab-equipment-booking-strong` (all six dimensions)
- `synthetic-student-bilingual-campus-guide-strong` (all six dimensions)
- `synthetic-student-club-site-security-check-strong` (all six dimensions)
- `synthetic-student-campus-energy-observations-strong` (all six dimensions)

## Weak or missing evidence

All demand signals in this packet are simulated. They must not be described as real market research. Product Hunt URLs in the evidence column are real market-reference records, selected by text similarity; similarity alone does not establish that a product is a direct competitor or validates demand.

- Single weak simulated demand signal: `synthetic-student-course-team-planning-weak`, `synthetic-student-surplus-meal-coordination-weak`, `synthetic-student-surplus-meal-coordination-redundant`, `synthetic-student-accessible-web-checks-weak`, `synthetic-student-dependency-change-explainer-weak`, `synthetic-student-dependency-change-explainer-redundant`, `synthetic-student-campus-route-access-weak`, `synthetic-student-wellbeing-resource-map-weak`, `synthetic-student-wellbeing-resource-map-redundant`, `synthetic-student-club-expense-reconciliation-weak`, `synthetic-student-repair-shop-bookings-weak`, `synthetic-student-repair-shop-bookings-redundant`, `synthetic-student-public-transport-feedback-weak`, `synthetic-student-small-farm-irrigation-log-weak`, `synthetic-student-small-farm-irrigation-log-redundant`, `synthetic-student-library-seat-status-weak`, `synthetic-student-internship-application-tracker-weak`, `synthetic-student-internship-application-tracker-redundant`, `synthetic-student-lab-equipment-booking-weak`, `synthetic-student-bilingual-campus-guide-weak`, `synthetic-student-bilingual-campus-guide-redundant`, `synthetic-student-club-site-security-check-weak`, `synthetic-student-campus-energy-observations-weak`, `synthetic-student-campus-energy-observations-redundant`.
- No demand signal supplied: `synthetic-student-course-team-planning-incomplete`, `synthetic-student-course-team-planning-unrealistic`, `synthetic-student-surplus-meal-coordination-incomplete`, `synthetic-student-accessible-web-checks-incomplete`, `synthetic-student-accessible-web-checks-unrealistic`, `synthetic-student-dependency-change-explainer-incomplete`, `synthetic-student-campus-route-access-incomplete`, `synthetic-student-campus-route-access-unrealistic`, `synthetic-student-wellbeing-resource-map-incomplete`, `synthetic-student-club-expense-reconciliation-incomplete`, `synthetic-student-club-expense-reconciliation-unrealistic`, `synthetic-student-repair-shop-bookings-incomplete`, `synthetic-student-public-transport-feedback-incomplete`, `synthetic-student-public-transport-feedback-unrealistic`, `synthetic-student-small-farm-irrigation-log-incomplete`, `synthetic-student-library-seat-status-incomplete`, `synthetic-student-library-seat-status-unrealistic`, `synthetic-student-internship-application-tracker-incomplete`, `synthetic-student-lab-equipment-booking-incomplete`, `synthetic-student-lab-equipment-booking-unrealistic`, `synthetic-student-bilingual-campus-guide-incomplete`, `synthetic-student-club-site-security-check-incomplete`, `synthetic-student-club-site-security-check-unrealistic`, `synthetic-student-campus-energy-observations-incomplete`.
- Every competition/differentiation market scan in scenario facts is synthetic. Review the linked Product Hunt references before treating any competitor claim as factual.

## Held-out review and limitations

All 78 held-out records are approved as synthetic benchmark labels. The scenarios, demand signals, and market assumptions remain synthetic. Market-reference links are unverified leads, not proof of direct competitors. This review does not establish real-world demand, competitor validation, or market validation. The rows are grouped by `idea_id`, so do not move individual dimensions across train/test splits.

## Rows needing additional information

The incomplete groups intentionally omit profile, market, risk, estimate, and learning details. Their neutral labels indicate unknowns, not confirmed neutral real-world outcomes:

- `synthetic-student-course-team-planning-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-surplus-meal-coordination-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-accessible-web-checks-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-dependency-change-explainer-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-campus-route-access-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-wellbeing-resource-map-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-club-expense-reconciliation-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-repair-shop-bookings-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-public-transport-feedback-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-small-farm-irrigation-log-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-library-seat-status-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-internship-application-tracker-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-lab-equipment-booking-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-bilingual-campus-guide-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-club-site-security-check-incomplete` (all six dimensions; fill missing context before real-world use)
- `synthetic-student-campus-energy-observations-incomplete` (all six dimensions; fill missing context before real-world use)

Hamza Ahmad's actual weekly time, project duration, team size, technical proficiency, learning priorities, project budget, compute, interests, and goal remain unknown. Synthetic persona values in these examples are not Hamza Ahmad's profile.
