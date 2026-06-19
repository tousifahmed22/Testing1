"""Shared enums/constants for the trust & integrity feature set."""

EXPERIENCE_LEVELS = ["entry", "junior", "mid", "senior", "lead", "executive"]

LOCATION_TYPES = ["fully_remote", "hybrid", "onsite"]

POSTER_TYPES = ["internal", "agency"]

JOB_CATEGORIES = [
    "Engineering", "Product", "Design", "Sales", "Marketing",
    "Operations", "Customer Support", "Finance", "HR", "Healthcare", "Other",
]

REJECTION_REASONS = [
    "overqualified",
    "missing_required_skill",
    "experience_mismatch",
    "role_filled_internally",
    "budget_or_role_on_hold",
    "better_candidate_selected",
    "ats_filtered",
    "other",
]

REJECTION_REASON_LABELS = {
    "overqualified": "The hiring team felt your experience exceeds what this role calls for.",
    "missing_required_skill": "Your application was missing one or more required skills for this role.",
    "experience_mismatch": "Your experience level didn't align with what this role requires.",
    "role_filled_internally": "This role was filled by an internal candidate.",
    "budget_or_role_on_hold": "This role's budget changed or the position was put on hold.",
    "better_candidate_selected": "The hiring team moved forward with a candidate whose background better matched the role.",
    "ats_filtered": "Your application was filtered before human review.",
    "other": None,  # falls back to AI-softened free text
}

VALID_STATUSES = [
    "applied",
    "under_review",
    "shortlisted",
    "offer_extended",
    "hired",
    "rejected",
    "closed_ghosted",
]
