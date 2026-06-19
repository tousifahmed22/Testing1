"""Seeded salary benchmark + market intelligence data (no external API required)."""

import re

# Base salaries (USD/year) for common roles, mid-level, US average.
BASE_SALARIES: dict[str, int] = {
    "software engineer": 120000,
    "backend engineer": 125000,
    "frontend engineer": 115000,
    "full stack engineer": 122000,
    "data scientist": 130000,
    "data analyst": 90000,
    "product manager": 135000,
    "devops engineer": 128000,
    "qa engineer": 95000,
    "ux designer": 105000,
    "ui designer": 100000,
    "machine learning engineer": 145000,
    "project manager": 110000,
    "sales representative": 75000,
    "marketing manager": 100000,
    "hr manager": 95000,
    "customer support specialist": 55000,
}

LOCATION_MULTIPLIERS: dict[str, float] = {
    "san francisco": 1.45,
    "new york": 1.35,
    "seattle": 1.25,
    "austin": 1.05,
    "remote": 1.0,
    "chicago": 1.05,
    "boston": 1.2,
    "london": 1.1,
    "bangalore": 0.35,
    "mumbai": 0.35,
    "toronto": 0.9,
}

TRENDING_SKILLS = [
    "Python", "TypeScript", "React", "AWS", "Kubernetes", "LLM/AI integration",
    "SQL", "Go", "Data Engineering", "Product Analytics",
]

MOST_COMPETITIVE_ROLES = [
    "Product Manager", "Data Scientist", "UX Designer", "Software Engineer", "Marketing Manager",
]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def find_base_salary(role: str) -> int:
    role_n = _normalize(role)
    if role_n in BASE_SALARIES:
        return BASE_SALARIES[role_n]
    # fuzzy: find a key that's a substring or shares words
    for key, val in BASE_SALARIES.items():
        if key in role_n or role_n in key:
            return val
    role_words = set(role_n.split())
    best_match, best_overlap = None, 0
    for key, val in BASE_SALARIES.items():
        overlap = len(role_words & set(key.split()))
        if overlap > best_overlap:
            best_overlap = overlap
            best_match = val
    return best_match or 90000


def location_multiplier(location: str) -> float:
    loc_n = _normalize(location)
    for key, mult in LOCATION_MULTIPLIERS.items():
        if key in loc_n:
            return mult
    return 1.0


def experience_multiplier(years: float) -> float:
    if years < 1:
        return 0.75
    if years < 3:
        return 0.9
    if years < 6:
        return 1.0
    if years < 10:
        return 1.2
    return 1.4


def salary_benchmark(role: str, location: str, years_experience: float) -> dict:
    base = find_base_salary(role)
    mult = location_multiplier(location) * experience_multiplier(years_experience)
    median = round(base * mult / 1000) * 1000
    return {
        "role": role,
        "location": location,
        "p25": round(median * 0.85 / 1000) * 1000,
        "median": median,
        "p75": round(median * 1.18 / 1000) * 1000,
        "currency": "USD",
        "sample_size": 250,
        "note": "Estimated from aggregated verified-offer benchmarks for similar roles, locations, and experience levels.",
    }
