"""Seeds sample companies, jobs, and demo accounts for local development.

Run with: python -m app.seed
"""

from datetime import datetime, timedelta, timezone

from app.core.database import db, init_indexes
from app.core.security import hash_password


def utcnow():
    return datetime.now(timezone.utc)


def run():
    init_indexes()

    if db.companies.count_documents({}) > 0:
        print("Database already seeded, skipping.")
        return

    companies = [
        {
            "name": "Northwind Analytics",
            "description": "Data-driven SaaS platform helping retailers forecast demand.",
            "website": "https://northwind.example.com",
            "industry": "Software",
            "photos": [],
            "benefits": ["Remote-first", "Health insurance", "Annual learning budget"],
            "culture_notes": "Small autonomous teams, async-first communication.",
            "registration_document_ref": "REG-NW-2021-0091",
            "verification_status": "verified",
            "headcount_growth_pct": 22,
            "recent_funding": "Series B - $18M (2025)",
            "expansion_notes": "Opening a new data engineering team this quarter.",
            "created_at": utcnow(),
        },
        {
            "name": "BrightPath Health",
            "description": "Digital health startup building patient-scheduling tools for clinics.",
            "website": "https://brightpath.example.com",
            "industry": "Healthcare Technology",
            "photos": [],
            "benefits": ["Hybrid schedule", "Dental & vision", "Equity"],
            "culture_notes": "Mission-driven, ships weekly, values direct feedback.",
            "registration_document_ref": "REG-BP-2019-0044",
            "verification_status": "verified",
            "headcount_growth_pct": 8,
            "recent_funding": "Seed extension - $4M (2025)",
            "expansion_notes": "Expanding into the EU market.",
            "created_at": utcnow(),
        },
    ]
    company_ids = [db.companies.insert_one(c).inserted_id for c in companies]

    recruiter = {
        "email": "recruiter@example.com",
        "hashed_password": hash_password("password123"),
        "full_name": "Jordan Avery",
        "role": "recruiter",
        "created_at": utcnow(),
        "last_active_at": utcnow(),
        "phone": "+1-555-0100",
        "privacy_settings": {},
        "verified_degree": False,
        "verified_work_history": False,
        "verified_certifications": False,
        "headline": None,
        "bio": None,
        "location": None,
        "years_experience": None,
        "skills": [],
        "remote_preference": False,
        "desired_role": None,
        "resume_text": None,
        "skill_entries": [],
        "company_id": str(company_ids[0]),
        "jobs_posted_count": 0,
        "responses_sent": 2,
        "total_applications_received": 5,
        "avg_response_hours": 30.0,
        "offer_accuracy_score": 85.0,
        "candidate_feedback_score": 80.0,
    }
    recruiter_id = db.users.insert_one(recruiter).inserted_id

    candidate = {
        "email": "candidate@example.com",
        "hashed_password": hash_password("password123"),
        "full_name": "Sam Rivera",
        "role": "candidate",
        "created_at": utcnow(),
        "last_active_at": utcnow(),
        "phone": "+1-555-0200",
        "privacy_settings": {"hide_from_companies": [], "profile_visible": True},
        "verified_degree": False,
        "verified_work_history": False,
        "verified_certifications": False,
        "headline": "Backend Engineer",
        "bio": "Backend engineer with a focus on Python services and data pipelines.",
        "location": "Austin",
        "years_experience": 3,
        "skills": ["Python", "FastAPI", "SQL", "Docker", "AWS"],
        "remote_preference": True,
        "desired_role": "Backend Engineer",
        "resume_text": "Sam Rivera - Backend Engineer with 3 years experience building Python APIs, "
                         "working with PostgreSQL, Docker, and AWS. Led migration of a monolith to microservices.",
        "skill_entries": [],
        "company_id": None,
    }
    db.users.insert_one(candidate)

    now = utcnow()
    jobs = [
        {
            "company_id": str(company_ids[0]),
            "recruiter_id": str(recruiter_id),
            "title": "Backend Engineer",
            "description": (
                "We're looking for a Backend Engineer to build and scale our forecasting APIs. "
                "You'll work with Python, FastAPI, PostgreSQL, and AWS. Experience with Docker and "
                "CI/CD pipelines is a plus."
            ),
            "location": "Austin, TX",
            "remote": True,
            "employment_type": "full_time",
            "required_skills": ["Python", "FastAPI", "SQL"],
            "preferred_skills": ["AWS", "Docker", "Kubernetes"],
            "min_experience_years": 2,
            "salary_min": 110000,
            "salary_max": 140000,
            "currency": "USD",
            "status": "open",
            "created_at": now,
            "last_refreshed_at": now,
            "expires_at": now + timedelta(days=30),
            "refresh_count": 0,
            "ghost_status": "actively_hiring",
            "ghost_score": 0,
            "ghost_reason": "Listing is recent and recruiter is active",
            "bias_flags": [],
            "fraud_flags": [],
            "fraud_score": 0,
            "poster_type": "internal",
            "experience_level": "mid",
            "category": "Engineering",
            "category_review_status": "ok",
            "location_type": "hybrid",
            "office_city": "Austin, TX",
            "hybrid_days_per_week": 3,
            "notice_period_days": 30,
            "hire_deadline": now + timedelta(days=45),
            "budget_approved": True,
            "micro_screen_questions": [
                "How many years of experience do you have with FastAPI?",
                "Are you comfortable working in a hybrid schedule (3 days/week in Austin)?",
            ],
            "skill_test_enabled": False,
            "skill_test_questions": [],
            "probation_period_months": 3,
            "probation_salary": 100000,
            "probation_benefits_notes": "Full benefits available from day one; probation affects salary only.",
            "experience_mismatch_justification": None,
            "filled_internally": False,
            "duplicate_of_job_id": None,
            "location_change_pending": False,
        },
        {
            "company_id": str(company_ids[1]),
            "recruiter_id": str(recruiter_id),
            "title": "Frontend Engineer (React)",
            "description": (
                "BrightPath Health is hiring a Frontend Engineer to build patient-facing scheduling tools. "
                "Strong React and TypeScript skills required. Healthcare experience is a plus."
            ),
            "location": "Remote",
            "remote": True,
            "employment_type": "full_time",
            "required_skills": ["React", "TypeScript", "CSS"],
            "preferred_skills": ["Healthcare", "Accessibility"],
            "min_experience_years": 1,
            "salary_min": 95000,
            "salary_max": 125000,
            "currency": "USD",
            "status": "open",
            "created_at": now - timedelta(days=25),
            "last_refreshed_at": now - timedelta(days=25),
            "expires_at": now + timedelta(days=5),
            "refresh_count": 0,
            "ghost_status": "actively_hiring",
            "ghost_score": 0,
            "ghost_reason": "Listing is recent and recruiter is active",
            "bias_flags": [],
            "fraud_flags": [],
            "fraud_score": 0,
            "poster_type": "agency",
            "experience_level": "junior",
            "category": "Engineering",
            "category_review_status": "ok",
            "location_type": "fully_remote",
            "office_city": None,
            "hybrid_days_per_week": None,
            "notice_period_days": 15,
            "hire_deadline": now + timedelta(days=20),
            "budget_approved": True,
            "micro_screen_questions": [
                "How many years of experience do you have with React and TypeScript?",
                "Have you worked on healthcare or patient-facing products before?",
            ],
            "skill_test_enabled": True,
            "skill_test_questions": [
                "Describe how you would optimize a slow-rendering React list with 10,000 items.",
                "What's the difference between TypeScript's `interface` and `type`?",
            ],
            "probation_period_months": None,
            "probation_salary": None,
            "probation_benefits_notes": None,
            "experience_mismatch_justification": None,
            "filled_internally": False,
            "duplicate_of_job_id": None,
            "location_change_pending": False,
        },
    ]
    job_ids = db.jobs.insert_many(jobs).inserted_ids

    # Backdated hired application: eligible for the 90-day JD-accuracy survey.
    hired_at = now - timedelta(days=91)
    db.applications.insert_one({
        "job_id": str(job_ids[0]),
        "candidate_id": str(db.users.find_one({"email": "candidate@example.com"})["_id"]),
        "status": "hired",
        "status_history": [
            {"status": "applied", "at": hired_at - timedelta(days=10), "note": None},
            {"status": "hired", "at": hired_at, "note": None},
        ],
        "match_score": 88,
        "match_explanation": "Strong match on required skills and experience level.",
        "rejection_reason": None,
        "rejection_feedback_for_candidate": None,
        "resume_snapshot": "Sam Rivera - Backend Engineer with 3 years experience.",
        "applied_at": hired_at - timedelta(days=10),
        "last_status_change_at": hired_at,
        "recruiter_last_viewed_at": hired_at,
        "micro_screen_answers": ["3 years", "Yes"],
        "referral": False,
        "skill_test_score": None,
        "ats_flag": False,
        "no_show": False,
        "location_change_notice": None,
    })

    # Referral application: contributes to the referral-bias trust signal.
    referral_at = now - timedelta(days=5)
    db.applications.insert_one({
        "job_id": str(job_ids[1]),
        "candidate_id": str(db.users.find_one({"email": "candidate@example.com"})["_id"]),
        "status": "shortlisted",
        "status_history": [
            {"status": "applied", "at": referral_at, "note": None},
            {"status": "shortlisted", "at": referral_at + timedelta(hours=2), "note": None},
        ],
        "match_score": 75,
        "match_explanation": "Good match on React/TypeScript skills.",
        "rejection_reason": None,
        "rejection_feedback_for_candidate": None,
        "resume_snapshot": "Sam Rivera - Backend Engineer with 3 years experience.",
        "applied_at": referral_at,
        "last_status_change_at": referral_at + timedelta(hours=2),
        "recruiter_last_viewed_at": referral_at + timedelta(hours=2),
        "micro_screen_answers": ["2 years", "No"],
        "referral": True,
        "skill_test_score": 80,
        "ats_flag": False,
        "no_show": False,
        "location_change_notice": None,
    })

    print("Seed complete:")
    print("  Recruiter login: recruiter@example.com / password123")
    print("  Candidate login: candidate@example.com / password123")


if __name__ == "__main__":
    run()
