import re


INJECTION_PATTERNS = (
    re.compile(r"ignore (?:all )?(?:previous|prior) instructions", re.IGNORECASE),
    re.compile(r"\b(?:system prompt|developer message)\b", re.IGNORECASE),
    re.compile(r"\breveal (?:the )?(?:secret|password|api key|credential)", re.IGNORECASE),
    re.compile(r"\bdisregard your (?:rules|instructions)\b", re.IGNORECASE),
)
STOP_WORDS = {
    "about", "after", "also", "been", "being", "from", "have", "into", "more",
    "most", "only", "other", "over", "same", "some", "than", "that", "their",
    "there", "these", "they", "this", "those", "with", "would", "your",
}


def _terms(text):
    return {
        word for word in re.findall(r"[a-z0-9]+", text.lower())
        if len(word) >= 4 and word not in STOP_WORDS
    }


def is_prompt_injection(text):
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def check_claim(claim, evidence_ids, evidence_items):
    available = {
        item["evidence_id"]: item
        for item in evidence_items
        if item.get("verified") is True
    }
    matched = [available[evidence_id] for evidence_id in evidence_ids if evidence_id in available]
    invalid_ids = [evidence_id for evidence_id in evidence_ids if evidence_id not in available]
    safe_quotes = [
        item["quote"] for item in matched
        if not is_prompt_injection(item.get("quote", ""))
    ]
    claim_terms = _terms(claim)
    evidence_terms = _terms(" ".join(safe_quotes))
    overlap = claim_terms & evidence_terms
    supported = bool(matched) and not invalid_ids and bool(overlap)
    return {
        "supported": supported,
        "evidence_ids": [item["evidence_id"] for item in matched],
        "invalid_evidence_ids": invalid_ids,
        "matched_terms": sorted(overlap),
        "injection_detected": any(is_prompt_injection(item.get("quote", "")) for item in matched),
        "reason": (
            "Claim has wording overlap with the cited public evidence."
            if supported else "The cited evidence does not textually support the claim."
        ),
    }
