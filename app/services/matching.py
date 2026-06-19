"""Builds candidate/job summaries and a deterministic fallback match score.

All inputs/outputs are plain dicts (MongoDB documents already serialized).
"""


def normalize_skill(skill: str) -> str:
    return skill.strip().lower()


def heuristic_match(user: dict, job: dict) -> tuple[float, list[str], list[str], str]:
    """Deterministic fallback match scoring used when the AI call is unavailable."""

    candidate_skills = {normalize_skill(s) for s in (user.get("skills") or [])}
    required = job.get("required_skills") or []
    preferred = job.get("preferred_skills") or []

    matched_required = [s for s in required if normalize_skill(s) in candidate_skills]
    missing_required = [s for s in required if normalize_skill(s) not in candidate_skills]
    matched_preferred = [s for s in preferred if normalize_skill(s) in candidate_skills]
    missing_preferred = [s for s in preferred if normalize_skill(s) not in candidate_skills]

    score = 0.0
    if required:
        score += 60 * (len(matched_required) / len(required))
    else:
        score += 60

    if preferred:
        score += 20 * (len(matched_preferred) / len(preferred))
    else:
        score += 20

    exp = user.get("years_experience") or 0
    min_exp = job.get("min_experience_years") or 0
    if exp >= min_exp:
        score += 10
    elif min_exp > 0:
        score += 10 * (exp / min_exp)

    if job.get("remote") and user.get("remote_preference"):
        score += 10
    elif not job.get("remote"):
        score += 5

    score = round(min(score, 100), 1)

    matched = matched_required + matched_preferred
    missing = missing_required + missing_preferred

    parts = []
    if matched_required:
        parts.append(f"You match on {', '.join(matched_required)}")
    if exp >= min_exp:
        parts.append(f"meet the {min_exp}+ year experience requirement")
    if job.get("remote") and user.get("remote_preference"):
        parts.append("the remote setup fits your preference")
    if missing_required:
        parts.append(f"You're missing required skills: {', '.join(missing_required)}")
    if missing_preferred:
        parts.append(f"Preferred but missing: {', '.join(missing_preferred)}")

    explanation = ". ".join(p.capitalize() for p in parts) + "." if parts else "Not enough profile data for a detailed breakdown."

    return score, matched, missing, explanation
