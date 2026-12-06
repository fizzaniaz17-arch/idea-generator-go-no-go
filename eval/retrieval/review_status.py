AUTOMATED_RATIONALE_PREFIX = "AI-assisted from captured snapshot text:"


def is_human_reviewed(row: dict[str, str]) -> bool:
    rationale = (row.get("rationale") or "").strip()
    return not rationale.startswith(AUTOMATED_RATIONALE_PREFIX)
