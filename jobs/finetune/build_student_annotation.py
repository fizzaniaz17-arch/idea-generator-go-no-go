import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from jobs.finetune.build_annotation_sheet import (
    ANNOTATION_COLUMNS,
    DEFAULT_SEED,
    _select_evidence,
    _suggested_test_ideas,
    _vectors,
)
from jobs.finetune.prepare_dataset import DIMENSIONS

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ANNOTATOR = "Hamza Ahmad"
SCENARIO_TYPE = "synthetic_student_scenario"
CSV_COLUMNS = ANNOTATION_COLUMNS

DOMAINS: tuple[dict[str, Any], ...] = (
    {
        "slug": "course-team-planning",
        "name": "Course-team planning",
        "problem": "Undergraduate teams lose decisions and deadlines across chat threads.",
        "solution": "A shared project board that turns meeting notes into assigned tasks.",
        "segment": "small undergraduate course teams",
        "differentiator": "offline-first minutes and role-aware task handoffs",
        "skills": ["API design", "database modeling"],
        "technology": ["Python", "SQLite", "web browser"],
        "risk": "The prototype stores team notes, so access control matters.",
        "terms": "student project team planning notes tasks deadlines collaboration",
    },
    {
        "slug": "surplus-meal-coordination",
        "name": "Campus meal surplus",
        "problem": "Students may not learn about same-day surplus meals before they are discarded.",
        "solution": "A campus-only board for dining services to post surplus portions and pickup windows.",
        "segment": "students seeking low-cost meals at one campus",
        "differentiator": "time-bounded pickup slots verified by campus dining staff",
        "skills": ["web APIs", "data modeling"],
        "technology": ["Python", "SQLite", "email"],
        "risk": "Food allergy and safe-handling information must not be guessed.",
        "terms": "campus food surplus meals reservation marketplace students",
    },
    {
        "slug": "accessible-web-checks",
        "name": "Accessible web checks",
        "problem": "Student clubs publish pages with keyboard and screen-reader barriers.",
        "solution": "A local checklist that scans a submitted page and explains fixable accessibility issues.",
        "segment": "student organizations maintaining small websites",
        "differentiator": "plain-language results paired with keyboard-only reproduction steps",
        "skills": ["web testing", "accessibility"],
        "technology": ["JavaScript", "Playwright", "local browser"],
        "risk": "Automated checks can miss accessibility barriers and must not claim certification.",
        "terms": "web accessibility keyboard screen reader testing student websites",
    },
    {
        "slug": "dependency-change-explainer",
        "name": "Dependency change explainer",
        "problem": "Student developers struggle to see which project files a dependency update may affect.",
        "solution": "A static report that maps package changes to imports and tests in one repository.",
        "segment": "students maintaining small Python repositories",
        "differentiator": "offline dependency impact map without uploading repository contents",
        "skills": ["Python tooling", "static analysis"],
        "technology": ["Python", "Git", "local files"],
        "risk": "Repository contents may be sensitive; processing stays local in the scenario.",
        "terms": "developer tools dependency update impact analysis repository imports",
    },
    {
        "slug": "campus-route-access",
        "name": "Campus route accessibility",
        "problem": "People with mobility constraints may not know which campus routes have reported barriers.",
        "solution": "A moderated map of step-free routes and recently reported obstacles.",
        "segment": "campus visitors who need step-free routes",
        "differentiator": "reports include observation date and an accessibility confidence note",
        "skills": ["geospatial data", "API design"],
        "technology": ["Python", "OpenStreetMap", "web browser"],
        "risk": "Route reports can be stale and should not be presented as guaranteed safe access.",
        "terms": "accessible campus navigation step free routes mobility",
    },
    {
        "slug": "wellbeing-resource-map",
        "name": "Wellbeing resource map",
        "problem": "Students can have difficulty finding official support resources and opening hours.",
        "solution": "A directory that routes students to verified university and community resources.",
        "segment": "students looking for non-emergency support information",
        "differentiator": "source-dated service details with clear emergency escalation links",
        "skills": ["content design", "web development"],
        "technology": ["Python", "SQLite", "web browser"],
        "risk": "The product must not diagnose, collect sensitive stories, or replace emergency services.",
        "terms": "student wellbeing support resource directory university",
    },
    {
        "slug": "club-expense-reconciliation",
        "name": "Student-club expense tracking",
        "problem": "Small student clubs reconcile shared purchases using scattered receipts and messages.",
        "solution": "A simple receipt ledger that assigns expenses and exports a reimbursement summary.",
        "segment": "student clubs with a small number of monthly purchases",
        "differentiator": "transparent split calculations and a privacy-preserving export",
        "skills": ["database modeling", "test automation"],
        "technology": ["Python", "SQLite", "CSV"],
        "risk": "Receipts may contain personal or payment details and need careful handling.",
        "terms": "student club shared expenses receipt reimbursement app",
    },
    {
        "slug": "repair-shop-bookings",
        "name": "Neighborhood repair bookings",
        "problem": "Small repair shops may coordinate appointments through calls and paper notes.",
        "solution": "A lightweight booking page with a shop-managed calendar and reminders.",
        "segment": "one neighborhood repair shop with a small staff",
        "differentiator": "a low-bandwidth appointment flow with manual confirmation",
        "skills": ["web APIs", "user testing"],
        "technology": ["Python", "SQLite", "email"],
        "risk": "Contact details need access limits and opt-in reminders.",
        "terms": "small repair shop appointment scheduling booking",
    },
    {
        "slug": "public-transport-feedback",
        "name": "Transit barrier reporting",
        "problem": "Commuters may have no simple way to report recurring accessibility barriers on a route.",
        "solution": "A civic report form that groups public transit barrier reports by stop and date.",
        "segment": "transit riders reporting non-emergency access barriers",
        "differentiator": "reports show status and age rather than claiming an issue is resolved",
        "skills": ["data visualization", "API design"],
        "technology": ["Python", "PostgreSQL", "web browser"],
        "risk": "Reports can expose location patterns; moderation and privacy controls are needed.",
        "terms": "public transit accessibility barrier reporting civic application",
    },
    {
        "slug": "small-farm-irrigation-log",
        "name": "Small-farm irrigation log",
        "problem": "Small growers may record irrigation decisions in disconnected notebooks.",
        "solution": "A manual log that combines crop, weather observations, and planned watering.",
        "segment": "small growers who want a record, not automated control",
        "differentiator": "human-entered observations with a visible source and no automatic valve control",
        "skills": ["data modeling", "weather API integration"],
        "technology": ["Python", "CSV", "public weather API"],
        "risk": "Weather estimates are uncertain and should not be presented as agronomic advice.",
        "terms": "small farm irrigation planning log weather agriculture",
    },
    {
        "slug": "library-seat-status",
        "name": "Library seat status",
        "problem": "Students may walk between library floors before finding an available study area.",
        "solution": "A voluntary, aggregate occupancy view for a small set of study zones.",
        "segment": "students choosing a study zone in one library",
        "differentiator": "coarse zone counts without identifying or tracking individuals",
        "skills": ["privacy by design", "data visualization"],
        "technology": ["Python", "SQLite", "manual check-in"],
        "risk": "Occupancy collection must avoid surveillance and precise user tracking.",
        "terms": "library study seat availability occupancy students",
    },
    {
        "slug": "internship-application-tracker",
        "name": "Internship application tracker",
        "problem": "Students lose track of application deadlines and follow-up dates across portals.",
        "solution": "A private tracker for manually entered roles, deadlines, and application status.",
        "segment": "students applying to a limited number of internships",
        "differentiator": "user-controlled reminders without scraping job portals",
        "skills": ["web development", "data modeling"],
        "technology": ["Python", "SQLite", "email"],
        "risk": "Personal application notes should remain private and exportable.",
        "terms": "internship application tracker deadlines students",
    },
    {
        "slug": "lab-equipment-booking",
        "name": "Lab equipment booking",
        "problem": "Student lab groups can conflict over shared equipment reservations.",
        "solution": "A single-lab reservation calendar with staff approval and usage history.",
        "segment": "one teaching lab with a small equipment inventory",
        "differentiator": "approval rules and conflict visibility for shared teaching equipment",
        "skills": ["database modeling", "authorization"],
        "technology": ["Python", "PostgreSQL", "web browser"],
        "risk": "The system must not override official safety or equipment training rules.",
        "terms": "university lab equipment booking reservation",
    },
    {
        "slug": "bilingual-campus-guide",
        "name": "Bilingual campus guide",
        "problem": "New students may struggle to find current campus-service information in a familiar language.",
        "solution": "A bilingual directory that links each answer to an official university page.",
        "segment": "new students who prefer Urdu or English campus information",
        "differentiator": "human-reviewed translations with a visible last-checked date",
        "skills": ["content management", "localization"],
        "technology": ["Python", "SQLite", "official web pages"],
        "risk": "Outdated or mistranslated directions can mislead students.",
        "terms": "bilingual university campus guide Urdu English services",
    },
    {
        "slug": "club-site-security-check",
        "name": "Student-club site safety checklist",
        "problem": "Volunteer web maintainers may miss basic configuration and dependency warnings.",
        "solution": "A defensive, local checker for public headers and known dependency advisories.",
        "segment": "student volunteers maintaining their own small websites",
        "differentiator": "read-only checks with actionable fixes and no exploit attempts",
        "skills": ["secure coding", "dependency management"],
        "technology": ["Python", "public metadata", "local reports"],
        "risk": "Checks must remain read-only and avoid probing systems without authorization.",
        "terms": "website security headers dependency scanner defensive tool",
    },
    {
        "slug": "campus-energy-observations",
        "name": "Campus energy observations",
        "problem": "Students cannot easily compare publicly available energy-efficiency information across buildings.",
        "solution": "A dashboard that visualizes published campus energy figures with provenance.",
        "segment": "students studying sustainability at one university",
        "differentiator": "source-linked observations that distinguish missing data from low usage",
        "skills": ["data visualization", "data quality"],
        "technology": ["Python", "CSV", "public reports"],
        "risk": "Missing or inconsistent records must not be presented as verified savings.",
        "terms": "campus energy usage sustainability dashboard public data",
    },
)


def _persona(
    quality: str,
    domain: dict[str, Any],
    domain_index: int,
) -> dict[str, Any]:
    priorities = list(domain["skills"])
    if quality == "strong":
        hours_per_week = 10 + domain_index % 3
        weeks_available = 12
        team_size = 2 if domain_index % 2 == 0 else 1
        return {
            "persona_origin": "synthetic",
            "student_level": "intermediate",
            "skills": [priorities[0], "HTML"],
            "skill_levels": {priorities[0]: "intermediate", "HTML": "beginner"},
            "learning_priorities": priorities,
            "hours_per_week": hours_per_week,
            "weeks_available": weeks_available,
            "team_size": team_size,
            "compute": "laptop",
            "available_technology": list(domain["technology"]),
            "project_budget_usd": 50 + 10 * (domain_index % 4),
        }
    if quality == "weak":
        return {
            "persona_origin": "synthetic",
            "student_level": "beginner",
            "skills": ["HTML"],
            "skill_levels": {"HTML": "beginner"},
            "learning_priorities": ["advanced machine learning", "startup marketing"],
            "hours_per_week": 7,
            "weeks_available": 8,
            "team_size": 1,
            "compute": "laptop",
            "available_technology": ["laptop", "free-tier hosting"],
            "project_budget_usd": 10,
        }
    if quality == "incomplete":
        return {
            "persona_origin": "synthetic",
            "student_level": None,
            "skills": None,
            "skill_levels": {},
            "learning_priorities": None,
            "hours_per_week": None,
            "weeks_available": None,
            "team_size": None,
            "compute": None,
            "available_technology": None,
            "project_budget_usd": None,
        }
    if quality == "unrealistic":
        return {
            "persona_origin": "synthetic",
            "student_level": "beginner",
            "skills": ["basic Python"],
            "skill_levels": {"basic Python": "beginner"},
            "learning_priorities": ["database fundamentals"],
            "hours_per_week": 5,
            "weeks_available": 6,
            "team_size": 1,
            "compute": "laptop",
            "available_technology": ["laptop"],
            "project_budget_usd": 20,
        }
    return {
        "persona_origin": "synthetic",
        "student_level": "beginner",
        "skills": ["HTML", "basic Python"],
        "skill_levels": {"HTML": "beginner", "basic Python": "beginner"},
        "learning_priorities": ["user interface design"],
        "hours_per_week": 6,
        "weeks_available": 8,
        "team_size": 1,
        "compute": "laptop",
        "available_technology": ["laptop", "free-tier hosting"],
        "project_budget_usd": 15,
    }


def _make_scenario(
    domain: dict[str, Any],
    domain_index: int,
    quality: str,
) -> dict[str, Any]:
    idea_id = f"synthetic-student-{domain['slug']}-{quality}"
    if quality == "strong":
        title = f"{domain['name']} focused MVP"
        description = (
            f"A 1-campus MVP for {domain['segment']}: {domain['solution']} "
            "The synthetic scenario includes six simulated independent feedback "
            "signals across two fictional channels and a narrow, testable workflow."
        )
        target_segment = domain["segment"]
        estimated_hours = 60 + 5 * (domain_index % 4)
        competitor_count = 1
        saturated = False
        underserved = True
        differentiators = [domain["differentiator"]]
        unaddressed_gap = True
        risk_blocker = False
        risk_flags: list[str] | None = []
        mitigations: list[str] | None = []
        skills_to_learn = list(domain["skills"])
        market_assumption = (
            "Synthetic market scan: one weak adjacent product is assumed; "
            "a narrow underserved segment is specified."
        )
        gap_assumption = (
            f"Synthetic comparison notes describe a documented gap: {domain['differentiator']}."
        )
        risk_assumption = (
            "Synthetic checklist reports no known legal, privacy, safety, or platform blocker."
        )
        demand_records = [
            (
                f"{idea_id}#demand-{signal}",
                "fictional campus interview" if signal <= 4 else "fictional course forum",
                (
                    f"Simulated independent signal {signal}: a fictional participant describes "
                    f"the recurring problem '{domain['problem']}'. This is not a real interview "
                    "or research result."
                ),
            )
            for signal in range(1, 7)
        ]
    elif quality == "weak":
        title = f"{domain['name']} generic dashboard"
        description = (
            f"A broad dashboard for {domain['problem']} It adds a standard list and "
            "notifications but does not define a narrow workflow or underserved group."
        )
        target_segment = None
        estimated_hours = 70 + 10 * (domain_index % 3)
        competitor_count = 8
        saturated = True
        underserved = False
        differentiators = ["A dashboard and reminder notifications"]
        unaddressed_gap = False
        risk_blocker = None
        risk_flags = [domain["risk"]]
        mitigations = []
        skills_to_learn = ["advanced machine learning"]
        market_assumption = (
            "Synthetic market scan: eight direct incumbents and no documented underserved segment."
        )
        gap_assumption = "Synthetic comparison finds only a generic dashboard feature and no documented gap."
        risk_assumption = f"Synthetic risk note: {domain['risk']} Mitigation is not supplied."
        demand_records = [
            (
                f"{idea_id}#demand-1",
                "fictional archived comment",
                f"One simulated, old, unverified mention refers to '{domain['problem']}'. "
                "It is intentionally weak scenario evidence, not a real post.",
            )
        ]
    elif quality == "incomplete":
        title = f"{domain['name']} early proposal"
        description = (
            f"A student proposal says, 'Build an app for {domain['problem']}' "
            "but provides no workflow, user segment, estimate, validation notes, "
            "competitor review, risk assessment, or learning goals."
        )
        target_segment = None
        estimated_hours = None
        competitor_count = None
        saturated = None
        underserved = None
        differentiators = None
        unaddressed_gap = None
        risk_blocker = None
        risk_flags = None
        mitigations = None
        skills_to_learn = None
        market_assumption = "No competitor research or market assessment was supplied."
        gap_assumption = "No differentiation claim or gap analysis was supplied."
        risk_assumption = "No risk review was supplied."
        demand_records = []
    elif quality == "unrealistic":
        title = f"{domain['name']} all-in-one automation platform"
        description = (
            f"A first project that attempts to automate {domain['problem']} across "
            "every institution, scrape private records, train a large custom model, "
            "and replace existing service systems in one release."
        )
        target_segment = "all students and institutions"
        estimated_hours = 1000 + 100 * (domain_index % 4)
        competitor_count = 12
        saturated = True
        underserved = False
        differentiators = []
        unaddressed_gap = False
        risk_blocker = True
        risk_flags = [
            "Requires private records and unapproved integrations.",
            "Project scope includes a large custom model and multiple institution-wide workflows.",
        ]
        mitigations = []
        skills_to_learn = ["distributed systems", "large-scale machine learning"]
        market_assumption = (
            "Synthetic market scan: twelve direct incumbents and no documented underserved segment."
        )
        gap_assumption = "Synthetic comparison reports no meaningful gap or differentiator."
        risk_assumption = (
            "Synthetic risk review identifies a blocking privacy and authorization issue: "
            "private records and unapproved integrations are required."
        )
        demand_records = []
    else:
        title = f"{domain['name']} duplicate feature clone"
        description = (
            f"A student proposes a clone of a familiar product for {domain['problem']}, "
            "with the same standard dashboard and no new target segment or workflow."
        )
        target_segment = domain["segment"]
        estimated_hours = 80
        competitor_count = 9
        saturated = True
        underserved = False
        differentiators = ["A different color theme"]
        unaddressed_gap = False
        risk_blocker = False
        risk_flags = ["Documented integration terms need review."]
        mitigations = ["Use documented public interfaces only."]
        skills_to_learn = ["web interface basics"]
        market_assumption = (
            "Synthetic market scan: nine direct incumbents and no documented underserved segment."
        )
        gap_assumption = "Synthetic comparison reports a cosmetic difference only and no documented gap."
        risk_assumption = (
            "Synthetic risk review identifies manageable integration terms uncertainty "
            "and supplies a public-interface-only mitigation."
        )
        demand_records = [
            (
                f"{idea_id}#demand-1",
                "fictional archived comment",
                f"One simulated, old, unverified mention refers to '{domain['problem']}'. "
                "It is not a real post or customer interview.",
            )
        ]

    profile = _persona(quality, domain, domain_index)
    if quality == "strong":
        availability = (
            profile["hours_per_week"]
            * profile["weeks_available"]
            * profile["team_size"]
        )
        feasibility_assumption = (
            f"Synthetic build estimate is {estimated_hours} hours; the synthetic "
            f"team capacity is {availability} hours."
        )
    elif quality == "weak":
        availability = (
            profile["hours_per_week"]
            * profile["weeks_available"]
            * profile["team_size"]
        )
        feasibility_assumption = (
            f"Synthetic build estimate is {estimated_hours} hours; the synthetic "
            f"team capacity is {availability} hours."
        )
    elif quality == "incomplete":
        feasibility_assumption = "Build estimate and student capacity are both unknown."
    elif quality == "unrealistic":
        availability = (
            profile["hours_per_week"]
            * profile["weeks_available"]
            * profile["team_size"]
        )
        feasibility_assumption = (
            f"Synthetic build estimate is {estimated_hours} hours; the synthetic "
            f"team capacity is only {availability} hours."
        )
    else:
        availability = (
            profile["hours_per_week"]
            * profile["weeks_available"]
            * profile["team_size"]
        )
        feasibility_assumption = (
            f"Synthetic build estimate is {estimated_hours} hours; the synthetic "
            f"team capacity is {availability} hours."
        )

    learning_assumption = (
        "Synthetic student learning priorities: "
        + (
            ", ".join(profile["learning_priorities"])
            if profile.get("learning_priorities")
            else "not supplied"
        )
        + ". Proposed learning outcomes: "
        + (", ".join(skills_to_learn) if skills_to_learn else "not supplied")
        + "."
    )
    context_id = f"{idea_id}#scenario"
    context_text = "\n".join(
        (
            "SCENARIO ORIGIN: synthetic student scenario; not a real submission, interview, "
            "survey, customer statement, or market research.",
            f"Domain: {domain['name']}. Quality case: {quality}.",
            f"Problem and proposal: {description}",
            f"Target segment: {target_segment or 'not supplied'}.",
            f"Market assumption: {market_assumption}",
            f"Differentiation assumption: {gap_assumption}",
            f"Feasibility assumption: {feasibility_assumption}",
            f"Risk assumption: {risk_assumption}",
            learning_assumption,
            f"Synthetic project budget: {profile.get('project_budget_usd')}. "
            "Budget is context only; the version-3 feasibility anchor is based on time capacity.",
        )
    )
    evidence = [
        {
            "evidence_id": context_id,
            "text": context_text,
            "source": "Synthetic scenario specification",
            "source_type": "synthetic_scenario",
            "url": "",
        }
    ]
    evidence.extend(
        {
            "evidence_id": evidence_id,
            "text": text,
            "source": source,
            "source_type": "synthetic_scenario",
            "url": "",
        }
        for evidence_id, source, text in demand_records
    )

    idea = {
        "scenario_id": idea_id,
        "scenario_type": SCENARIO_TYPE,
        "scenario_quality": quality,
        "domain": domain["name"],
        "title": title,
        "description": description,
        "problem": domain["problem"],
        "target_segment": target_segment,
        "estimated_hours": estimated_hours,
        "direct_competitor_count": competitor_count,
        "market_saturated": saturated,
        "underserved_segment": underserved,
        "differentiators": differentiators,
        "unaddressed_gap": unaddressed_gap,
        "risk_blocker": risk_blocker,
        "risk_flags": risk_flags,
        "mitigations": mitigations,
        "skills_to_learn": skills_to_learn,
        "source": "synthetic",
        "source_note": "Synthetic benchmark scenario; not a real student submission.",
    }
    return {
        "idea_id": idea_id,
        "idea": idea,
        "profile": profile,
        "evidence": evidence,
        "quality": quality,
        "context_id": context_id,
        "demand_evidence_ids": [item[0] for item in demand_records],
    }


def _label_records(scenario: dict[str, Any]) -> dict[str, dict[str, Any]]:
    quality = scenario["quality"]
    profile = scenario["profile"]
    idea = scenario["idea"]
    context_id = scenario["context_id"]
    available_hours = (
        profile["hours_per_week"] * profile["weeks_available"] * profile["team_size"]
        if all(
            profile.get(field) is not None
            for field in ("hours_per_week", "weeks_available", "team_size")
        )
        else None
    )
    if quality == "strong":
        return {
            "demand_pain": {
                "score": 5,
                "reason": (
                    "The synthetic scenario supplies six independent simulated signals "
                    "across two fictional channels, matching the rubric's 5 anchor. "
                    "This is a synthetic benchmark fact, not real demand evidence."
                ),
                "evidence_ids": scenario["demand_evidence_ids"],
            },
            "competition": {
                "score": 5,
                "reason": (
                    "The synthetic market assessment specifies one weak adjacent competitor "
                    "and a named underserved segment, consistent with the few/weak competitor anchor. "
                    "The market scan itself is fictional."
                ),
                "evidence_ids": [context_id],
            },
            "differentiation": {
                "score": 5,
                "reason": (
                    f"The scenario documents a named segment and a distinct gap-filling feature "
                    f"({idea['differentiators'][0]}). This comparison is synthetic, not a verified "
                    "market claim."
                ),
                "evidence_ids": [context_id],
            },
            "feasibility": {
                "score": 5,
                "reason": (
                    f"The scoped build estimate is {idea['estimated_hours']} hours against "
                    f"{available_hours} synthetic team-hours, giving substantial capacity margin."
                ),
                "evidence_ids": [context_id],
            },
            "risk": {
                "score": 5,
                "reason": (
                    "The scenario's synthetic checklist reports no known legal, privacy, "
                    "safety, or platform blocker. It is not a real compliance review."
                ),
                "evidence_ids": [context_id],
            },
            "learning": {
                "score": 5,
                "reason": (
                    "Both stated learning outcomes match the synthetic student's high-priority "
                    f"skills: {', '.join(idea['skills_to_learn'])}."
                ),
                "evidence_ids": [context_id],
            },
        }
    if quality == "weak":
        learning_skills = idea.get("skills_to_learn") or []
        learning_priorities = {
            priority.casefold()
            for priority in profile.get("learning_priorities") or []
        }
        learning_matches = bool(learning_skills) and all(
            skill.casefold() in learning_priorities
            for skill in learning_skills
        )
        return {
            "demand_pain": {
                "score": 1,
                "reason": (
                    "Only one simulated, old, unverified mention is supplied, matching the "
                    "rubric's single weak/old signal anchor; it is not real research."
                ),
                "evidence_ids": scenario["demand_evidence_ids"],
            },
            "competition": {
                "score": 0,
                "reason": (
                    "The synthetic market assessment says eight direct incumbents and no "
                    "visible underserved gap, matching the saturated-market anchor."
                ),
                "evidence_ids": [context_id],
            },
            "differentiation": {
                "score": 1,
                "reason": (
                    "The proposal offers a generic dashboard without a named segment or "
                    "documented gap; the scenario describes only a minor feature difference."
                ),
                "evidence_ids": [context_id],
            },
            "feasibility": {
                "score": 1,
                "reason": (
                    f"The synthetic capacity is {available_hours} hours versus "
                    f"{idea['estimated_hours']} estimated hours, "
                    "so the scope is close to or beyond the available time."
                ),
                "evidence_ids": [context_id],
            },
            "risk": {
                "score": 1,
                "reason": (
                    f"The synthetic scenario identifies an unresolved risk "
                    f"({idea['risk_flags'][0]}) and supplies no mitigation."
                ),
                "evidence_ids": [context_id],
            },
            "learning": {
                "score": 5 if learning_matches else 1,
                "reason": (
                    "The proposed learning outcomes directly match the synthetic student's "
                    f"high-priority skills: {', '.join(learning_skills)}."
                    if learning_matches
                    else (
                        "The synthetic student's priorities do not match the proposal's only "
                        "stated learning outcome, so the portfolio-learning fit is limited."
                    )
                ),
                "evidence_ids": [context_id],
            },
        }
    if quality == "incomplete":
        return {
            "demand_pain": {
                "score": 0,
                "reason": "No independent demand-validation signal is supplied; stating a problem alone does not demonstrate recurring pain.",
                "evidence_ids": [],
            },
            "competition": {
                "score": 2.5,
                "reason": "Competitor count and market saturation are not supplied, so the opportunity is indeterminate.",
                "evidence_ids": [context_id],
            },
            "differentiation": {
                "score": 2.5,
                "reason": "No target segment, differentiator, or gap analysis is supplied; a neutral score avoids assuming absence.",
                "evidence_ids": [context_id],
            },
            "feasibility": {
                "score": 2.5,
                "reason": "Build estimate and student capacity are both missing, so feasibility cannot be assessed.",
                "evidence_ids": [context_id],
            },
            "risk": {
                "score": 2.5,
                "reason": "No risk review or mitigation details are supplied; no safety conclusion can be inferred.",
                "evidence_ids": [context_id],
            },
            "learning": {
                "score": 2.5,
                "reason": "Student priorities and learning outcomes are missing, so learning fit is unknown.",
                "evidence_ids": [context_id],
            },
        }
    if quality == "unrealistic":
        return {
            "demand_pain": {
                "score": 0,
                "reason": "No independent demand evidence is supplied for the broad, multi-institution proposal.",
                "evidence_ids": [],
            },
            "competition": {
                "score": 0,
                "reason": "The synthetic market assessment states twelve incumbents and no visible gap.",
                "evidence_ids": [context_id],
            },
            "differentiation": {
                "score": 0,
                "reason": "No meaningful differentiator or unaddressed gap is documented.",
                "evidence_ids": [context_id],
            },
            "feasibility": {
                "score": 0,
                "reason": (
                    f"The {idea['estimated_hours']}-hour scope is far beyond the synthetic "
                    f"student capacity of {available_hours} hours."
                ),
                "evidence_ids": [context_id],
            },
            "risk": {
                "score": 0,
                "reason": "The scenario requires private records and unapproved integrations, an explicit blocking privacy/authorization risk.",
                "evidence_ids": [context_id],
            },
            "learning": {
                "score": 1,
                "reason": "The large-model and distributed-systems goals do not match the synthetic student's stated database-learning priority, leaving limited learning fit.",
                "evidence_ids": [context_id],
            },
        }
    return {
        "demand_pain": {
            "score": 1,
            "reason": "Only one simulated, old, unverified mention is supplied; it is not real demand research.",
            "evidence_ids": scenario["demand_evidence_ids"],
        },
        "competition": {
            "score": 0,
            "reason": "The synthetic market assessment reports nine direct incumbents and no visible gap.",
            "evidence_ids": [context_id],
        },
        "differentiation": {
            "score": 0,
            "reason": "A color-theme change is cosmetic and the scenario documents no meaningful gap.",
            "evidence_ids": [context_id],
        },
        "feasibility": {
            "score": 1,
            "reason": (
                f"The {idea['estimated_hours']}-hour estimate is beyond the synthetic "
                f"capacity of {available_hours} hours, so completion is close to or beyond available time."
            ),
            "evidence_ids": [context_id],
        },
        "risk": {
            "score": 3,
            "reason": "The scenario lists integration-terms uncertainty and a documented-public-interface mitigation.",
            "evidence_ids": [context_id],
        },
        "learning": {
            "score": 1,
            "reason": "The only stated outcome is a basic interface skill, which does not match the synthetic student's UI-design priority strongly enough for a higher fit.",
            "evidence_ids": [context_id],
        },
    }


def _all_scenarios() -> list[dict[str, Any]]:
    scenarios = []
    for domain_index, domain in enumerate(DOMAINS):
        stress_quality = "unrealistic" if domain_index % 2 == 0 else "redundant"
        for quality in ("strong", "weak", "incomplete", stress_quality):
            scenarios.append(_make_scenario(domain, domain_index, quality))
    return scenarios


def _write_review_report(
    path: Path,
    scenarios: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    test_idea_ids: set[str],
) -> None:
    distributions = {
        dimension: Counter(
            str(row["label"]["score"])
            for row in rows
            if row["dimension"] == dimension
        )
        for dimension in DIMENSIONS
    }
    straightforward = [item["idea_id"] for item in scenarios if item["quality"] == "strong"]
    incomplete = [item["idea_id"] for item in scenarios if item["quality"] == "incomplete"]
    weak_signal = [
        item["idea_id"]
        for item in scenarios
        if item["quality"] in {"weak", "redundant"}
    ]
    no_demand = [
        item["idea_id"]
        for item in scenarios
        if item["quality"] in {"incomplete", "unrealistic"}
    ]
    report_lines = [
        "# Scorer annotation review report",
        "",
        "This report accompanies the v3 annotation sheet. All scenarios are explicitly synthetic; "
        "they are not real student submissions, interviews, surveys, or market research. "
        "All `human_checked` fields remain `false` pending Hamza Ahmad's review.",
        "",
        "## Summary",
        "",
        f"- Synthetic student scenarios: {len(scenarios)}.",
        f"- Dimension annotations: {len(rows)}.",
        f"- Test examples: {len(test_idea_ids) * len(DIMENSIONS)} across {len(test_idea_ids)} idea groups.",
        "- Minimum manual test review required by the preparation pipeline: 60 rows. Review all "
        f"{len(test_idea_ids) * len(DIMENSIONS)} suggested test rows for a complete held-out set.",
        f"- Straightforward-to-audit scenario groups: {len(straightforward)} strong cases "
        f"({len(straightforward) * len(DIMENSIONS)} rows); their evidence is still synthetic.",
        "",
        "## Score distribution",
        "",
        "| Dimension | Score counts |",
        "|---|---|",
    ]
    for dimension, counts in distributions.items():
        report_lines.append(
            f"| {dimension} | "
            + ", ".join(f"{score}: {count}" for score, count in sorted(counts.items()))
            + " |"
        )
    report_lines.extend(
        [
            "",
            "## Rows straightforward to audit",
            "",
            "The following strong scenario groups include explicit synthetic demand signals, "
            "market assumptions, a bounded estimate, a risk note, and matched learning priorities. "
            "Their scores follow the stated v3 anchors, but the assumptions are fictional and "
            "still require manual review:",
            "",
        ]
    )
    report_lines.extend(f"- `{idea_id}` (all six dimensions)" for idea_id in straightforward)
    report_lines.extend(
        [
            "",
            "## Weak or missing evidence",
            "",
            "All demand signals in this packet are simulated. They must not be described as real "
            "market research. Product Hunt URLs in the evidence column are real market-reference "
            "records, selected by text similarity; similarity alone does not establish that a "
            "product is a direct competitor or validates demand.",
            "",
            f"- Single weak simulated demand signal: {', '.join(f'`{value}`' for value in weak_signal)}.",
            f"- No demand signal supplied: {', '.join(f'`{value}`' for value in no_demand)}.",
            "- Every competition/differentiation market scan in scenario facts is synthetic. Review "
            "the linked Product Hunt references before treating any competitor claim as factual.",
            "",
            "## Uncertain rows",
            "",
            "All 78 suggested test rows are unverified. Competition and differentiation scores "
            "depend on fictional scenario market scans; approve only as synthetic benchmark labels. "
            "Demand scores derived from simulated signals also require review. The rows are grouped "
            "by `idea_id`, so do not move individual dimensions across train/test splits.",
            "",
            "## Rows needing additional information",
            "",
            "The incomplete groups intentionally omit profile, market, risk, estimate, and learning "
            "details. Their neutral labels indicate unknowns, not confirmed neutral real-world outcomes:",
            "",
        ]
    )
    report_lines.extend(f"- `{idea_id}` (all six dimensions; fill missing context before real-world use)" for idea_id in incomplete)
    report_lines.extend(
        [
            "",
            "Hamza Ahmad's actual weekly time, project duration, team size, technical proficiency, "
            "learning priorities, project budget, compute, interests, and goal remain unknown. "
            "Synthetic persona values in these examples are not Hamza Ahmad's profile.",
            "",
        ]
    )
    path.write_text("\n".join(report_lines), encoding="utf-8")


def build_student_annotation(
    snapshot_path: str | Path,
    output_path: str | Path,
    review_report_path: str | Path,
    *,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    snapshot = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    if not isinstance(snapshot, list) or not all(isinstance(item, dict) for item in snapshot):
        raise ValueError("The market snapshot must contain a JSON array of card objects")
    scenarios = _all_scenarios()
    scenario_cards = {
        scenario["idea_id"]: {
            "id": scenario["idea_id"],
            "name": scenario["idea"]["title"],
            "summary": scenario["idea"]["problem"],
            "text": scenario["idea"]["description"],
            "source": "synthetic",
            "url": "",
        }
        for scenario in scenarios
    }
    vectors = _vectors(snapshot + list(scenario_cards.values()))
    test_idea_ids = _suggested_test_ideas(
        [scenario["idea_id"] for scenario in scenarios],
        seed,
    )
    output_rows = []
    for scenario in scenarios:
        market_evidence = _select_evidence(
            scenario_cards[scenario["idea_id"]],
            snapshot,
            vectors,
        )
        evidence = scenario["evidence"] + market_evidence
        labels = _label_records(scenario)
        for dimension in DIMENSIONS:
            label = labels[dimension]
            output_rows.append(
                {
                    "example_id": f"{scenario['idea_id']}::{dimension}",
                    "idea_id": scenario["idea_id"],
                    "idea": scenario["idea"],
                    "profile": scenario["profile"],
                    "evidence": evidence,
                    "dimension": dimension,
                    "rubric_version": f"{dimension}@v3",
                    "label": label,
                    "human_checked": False,
                    "annotator": ANNOTATOR,
                    "scenario_type": SCENARIO_TYPE,
                    "scenario_quality": scenario["quality"],
                    "suggested_split": (
                        "test" if scenario["idea_id"] in test_idea_ids else "train"
                    ),
                    "annotation_note": (
                        "Synthetic student scenario; not a real submission or market research. "
                        "Market-reference links are leads, not verified direct competitors."
                    ),
                }
            )

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in output_rows:
            writer.writerow(
                {
                    **{
                        key: row[key]
                        for key in (
                            "example_id",
                            "idea_id",
                            "dimension",
                            "rubric_version",
                            "suggested_split",
                            "annotation_note",
                            "scenario_type",
                            "annotator",
                        )
                    },
                    "idea_json": json.dumps(row["idea"], ensure_ascii=False, sort_keys=True),
                    "profile_json": json.dumps(
                        row["profile"],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "evidence_json": json.dumps(
                        row["evidence"],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "score": row["label"]["score"],
                    "reason": row["label"]["reason"],
                    "evidence_ids_json": json.dumps(
                        row["label"]["evidence_ids"],
                        ensure_ascii=False,
                    ),
                    "human_checked": "false",
                }
            )
    report_path = Path(review_report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    _write_review_report(report_path, scenarios, output_rows, test_idea_ids)
    score_counts = {
        dimension: dict(
            Counter(
                str(row["label"]["score"])
                for row in output_rows
                if row["dimension"] == dimension
            )
        )
        for dimension in DIMENSIONS
    }
    return {
        "scenarios": len(scenarios),
        "examples": len(output_rows),
        "train_examples": len(output_rows) - len(test_idea_ids) * len(DIMENSIONS),
        "test_examples": len(test_idea_ids) * len(DIMENSIONS),
        "test_ideas": len(test_idea_ids),
        "human_checked_examples": 0,
        "score_counts": score_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build rubric-annotated synthetic student idea scenarios."
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=Path("eval/cards.snapshot.json"),
        help="Product snapshot used only for traceable market-reference evidence",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("jobs/finetune/scorer-annotation.csv"),
        help="Student-scenario annotation CSV",
    )
    parser.add_argument(
        "--review-report",
        type=Path,
        default=Path("eval/scorer-annotation-review.md"),
        help="Review report destination",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    arguments = parser.parse_args()
    resolved_paths = [
        (PROJECT_ROOT / path).resolve()
        for path in (arguments.snapshot, arguments.output, arguments.review_report)
    ]
    if any(not path.is_relative_to(PROJECT_ROOT) for path in resolved_paths):
        parser.error("Snapshot, annotation, and review-report paths must stay inside the workspace")
    try:
        manifest = build_student_annotation(
            resolved_paths[0],
            resolved_paths[1],
            resolved_paths[2],
            seed=arguments.seed,
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
