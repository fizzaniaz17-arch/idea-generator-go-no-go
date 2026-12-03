import hashlib
import json
import os

import redis


def _client():
    url = os.getenv("REDIS_URL")
    if not url:
        return None
    return redis.Redis.from_url(url, decode_responses=True)


def versioned_verdict_key(idea, profile, rubric_version, evidence):
    profile_version = {
        key: profile.get(key)
        for key in (
            "skills",
            "hours_per_week",
            "weeks_available",
            "team_size",
            "compute",
            "goal",
            "interests",
        )
    }
    key_data = {
        "idea": idea,
        "profile": profile_version,
        "rubric_version": rubric_version,
        "evidence": evidence,
    }
    digest = hashlib.sha256(
        json.dumps(key_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"verdict:{digest}"


def get_cached_verdict(key):
    client = _client()
    if client is None:
        return None
    value = client.get(key)
    return json.loads(value) if value else None


def cache_verdict(key, value):
    client = _client()
    if client is not None:
        ttl = int(os.getenv("VERDICT_CACHE_TTL_SECONDS", "3600"))
        client.set(key, json.dumps(value), ex=ttl)


def cache_ready():
    client = _client()
    if client is not None:
        return client.ping()
    return False


def cache_configured():
    return bool(os.getenv("REDIS_URL"))
