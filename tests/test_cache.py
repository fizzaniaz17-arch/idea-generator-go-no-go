from services.common.cache import versioned_verdict_key


def test_verdict_cache_key_includes_profile_rubric_and_evidence_versions():
    idea = {"id": "idea-1", "title": "Study planner"}
    profile = {
        "skills": ["python"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 1,
        "compute": "laptop",
        "goal": "course_project",
        "interests": ["education"],
    }
    evidence = [{"evidence_id": "card-1#c0", "verified": True}]
    key = versioned_verdict_key(idea, profile, "r1", evidence)
    assert key == versioned_verdict_key(idea, profile, "r1", evidence)
    assert key != versioned_verdict_key(idea, {**profile, "goal": "startup"}, "r1", evidence)
    assert key != versioned_verdict_key(idea, profile, "r2", evidence)
    assert key != versioned_verdict_key(idea, profile, "r1", [{"evidence_id": "card-2#c0"}])
