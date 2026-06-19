from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.schemas.user import LoginRequest, RegisterCandidate, RegisterRecruiter, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def utcnow():
    return datetime.now(timezone.utc)


@router.post("/register/candidate", response_model=TokenResponse)
def register_candidate(payload: RegisterCandidate, db: Database = Depends(get_db)):
    if db.users.find_one({"email": payload.email}):
        raise HTTPException(status_code=400, detail="Email already registered")

    user = {
        "email": payload.email,
        "hashed_password": hash_password(payload.password),
        "full_name": payload.full_name,
        "role": "candidate",
        "created_at": utcnow(),
        "last_active_at": utcnow(),
        "phone": None,
        "privacy_settings": {"hide_from_companies": [], "profile_visible": True},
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
        "company_id": None,
        "expected_salary_min": None,
        "expected_salary_max": None,
        "expected_salary_currency": None,
        "no_show_count": 0,
        "ats_flag_count": 0,
        "suspended": False,
    }
    result = db.users.insert_one(user)
    token = create_access_token(str(result.inserted_id), "candidate")
    return TokenResponse(access_token=token, role="candidate", user_id=str(result.inserted_id))


@router.post("/register/recruiter", response_model=TokenResponse)
def register_recruiter(payload: RegisterRecruiter, db: Database = Depends(get_db)):
    if db.users.find_one({"email": payload.email}):
        raise HTTPException(status_code=400, detail="Email already registered")

    company = db.companies.find_one({"name": payload.company_name})
    if not company:
        company_doc = {
            "name": payload.company_name,
            "description": None,
            "website": None,
            "industry": None,
            "photos": [],
            "benefits": [],
            "culture_notes": None,
            "registration_document_ref": None,
            "verification_status": "unverified",
            "headcount_growth_pct": None,
            "recent_funding": None,
            "expansion_notes": None,
            "created_at": utcnow(),
        }
        company_result = db.companies.insert_one(company_doc)
        company_id = company_result.inserted_id
    else:
        company_id = company["_id"]

    user = {
        "email": payload.email,
        "hashed_password": hash_password(payload.password),
        "full_name": payload.full_name,
        "role": "recruiter",
        "created_at": utcnow(),
        "last_active_at": utcnow(),
        "phone": None,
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
        "company_id": str(company_id),
        "jobs_posted_count": 0,
        "responses_sent": 0,
        "total_applications_received": 0,
        "avg_response_hours": None,
        "offer_accuracy_score": None,
        "candidate_feedback_score": None,
    }
    result = db.users.insert_one(user)
    token = create_access_token(str(result.inserted_id), "recruiter")
    return TokenResponse(access_token=token, role="recruiter", user_id=str(result.inserted_id))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Database = Depends(get_db)):
    user = db.users.find_one({"email": payload.email})
    if not user or not verify_password(payload.password, user["hashed_password"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_active_at": utcnow()}})

    token = create_access_token(str(user["_id"]), user["role"])
    return TokenResponse(access_token=token, role=user["role"], user_id=str(user["_id"]))


@router.get("/me", response_model=UserOut)
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user
