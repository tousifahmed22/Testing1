"""
Shared fixtures for the Job Portak backend test suite.

Strategy:
  - Replace the real MongoDB with an in-memory mongomock database so tests
    never touch the production Atlas cluster.
  - Stub every ai_service function so tests don't require an OpenAI key and
    run instantly.
  - Provide ready-made candidate / recruiter tokens via helper fixtures.
"""

import uuid
from unittest.mock import patch

import mongomock
import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app

# ── MongoDB mock ──────────────────────────────────────────────────────────────

@pytest.fixture(scope="function")
def mock_db():
    """Fresh in-memory MongoDB for every test."""
    client = mongomock.MongoClient()
    db = client["test_job_portal"]
    # Replicate the index on email (unique) so duplicate-email tests work.
    db.users.create_index("email", unique=True)
    return db


@pytest.fixture(scope="function")
def client(mock_db):
    """FastAPI TestClient wired to the mock DB and AI stubs."""
    app.dependency_overrides[get_db] = lambda: mock_db

    ai_stubs = {
        "app.services.ai_service.match_score":
            lambda *a, **kw: {"score": 80, "explanation": "Good match"},
        "app.services.ai_service.fraud_scan":
            lambda *a, **kw: {"flags": [], "score": 0.0, "likely_scam": False},
        "app.services.ai_service.detect_bias":
            lambda *a, **kw: {"flags": []},
        "app.services.ai_service.check_experience_mismatch":
            lambda *a, **kw: {"mismatch": False, "reason": None},
        "app.services.ai_service.suggest_category":
            lambda *a, **kw: "Engineering",
        "app.services.ai_service.score_skill_test":
            lambda *a, **kw: {"score": 90},
        "app.services.ai_service.detect_ats_stuffing":
            lambda *a, **kw: {"flagged": False, "reason": None},
        "app.services.ai_service.soften_feedback":
            lambda *a, **kw: "We appreciate your interest.",
        "app.services.ai_service.optimize_resume":
            lambda *a, **kw: {"optimized_resume": "Improved resume text"},
        "app.services.ai_service.career_path":
            lambda *a, **kw: {"suggestions": ["Software Engineer II", "Tech Lead"]},
        "app.services.ai_service.generate_interview_questions":
            lambda *a, **kw: {"questions": [{"question": "Tell me about yourself.", "category": "behavioral"}]},
        "app.services.ai_service.salary_benchmark":
            lambda *a, **kw: {"p25": 80000, "p50": 100000, "p75": 120000, "currency": "USD"},
    }

    patches = [patch(target, side_effect=fn) for target, fn in ai_stubs.items()]
    # The FastAPI startup event calls init_indexes(), which uses the real
    # module-level Mongo client. Stub it so the test suite never needs a live
    # MongoDB (and so CI can run with no database).
    patches.append(patch("app.main.init_indexes", lambda: None))
    for p in patches:
        p.start()

    with TestClient(app) as c:
        yield c

    for p in patches:
        p.stop()

    app.dependency_overrides.clear()


# ── Auth helpers ──────────────────────────────────────────────────────────────

def _unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@test.com"


@pytest.fixture
def candidate_token(client):
    """Register a candidate and return (token, user_id, email)."""
    email = _unique_email("candidate")
    res = client.post("/auth/register/candidate", json={
        "email": email,
        "password": "password123",
        "full_name": "Test Candidate",
    })
    assert res.status_code == 200, res.text
    data = res.json()
    return data["access_token"], data["user_id"], email


@pytest.fixture
def recruiter_token(client):
    """Register a recruiter and return (token, user_id, company_id, email)."""
    email = _unique_email("recruiter")
    res = client.post("/auth/register/recruiter", json={
        "email": email,
        "password": "password123",
        "full_name": "Test Recruiter",
        "company_name": f"TestCo_{uuid.uuid4().hex[:6]}",
    })
    assert res.status_code == 200, res.text
    data = res.json()
    token = data["access_token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    company_id = me.json()["company_id"]
    return token, data["user_id"], company_id, email


@pytest.fixture
def auth_headers_candidate(candidate_token):
    token, _, _ = candidate_token
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_recruiter(recruiter_token):
    token, _, _, _ = recruiter_token
    return {"Authorization": f"Bearer {token}"}


# ── Job payload factory ───────────────────────────────────────────────────────

def make_job_payload(**overrides):
    """Return a valid JobCreate payload dict."""
    from datetime import datetime, timedelta, timezone
    payload = {
        "title": "Software Engineer",
        "description": (
            "We are looking for a skilled software engineer to join our team. "
            "You will work on backend services, APIs, and cloud infrastructure. "
            "Strong Python and SQL skills required."
        ),
        "location": "New York, NY",
        "remote": False,
        "employment_type": "full_time",
        "required_skills": ["Python", "SQL"],
        "preferred_skills": ["Docker"],
        "min_experience_years": 2,
        "salary_min": 80000,
        "salary_max": 120000,
        "currency": "USD",
        "poster_type": "internal",
        "experience_level": "mid",
        "category": "Engineering",
        "location_type": "onsite",
        "office_city": "New York",
        "notice_period_days": 14,
        "hire_deadline": (datetime.now(timezone.utc) + timedelta(days=60)).isoformat(),
        "budget_approved": True,
        "micro_screen_questions": [
            "Do you have experience with Python?",
            "Are you available to start within 30 days?",
        ],
        "skill_test_enabled": False,
    }
    payload.update(overrides)
    return payload
