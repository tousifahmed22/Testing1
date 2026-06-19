import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user_optional, require_recruiter
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.job import BiasCheckRequest, JobCreate, JobListOut, JobOut, JobUpdate
from app.services import ai_service
from app.services.scoring import compute_ghost_score

router = APIRouter(prefix="/jobs", tags=["jobs"])


class RefreshRequest(BaseModel):
    repost_justification: Optional[str] = None


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _token_overlap(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]{3,}", a.lower()))
    tb = set(re.findall(r"[a-z0-9]{3,}", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _refresh_job_status(db: Database, job: dict) -> dict:
    """Recomputes expiry, evergreen status, and ghost status for a job document and persists changes."""

    updates = {}

    expires_at = job.get("expires_at")
    if expires_at:
        expires_at = _aware(expires_at)
    if expires_at and utcnow() > expires_at and job.get("status") == "open":
        job["status"] = "expired"
        updates["status"] = "expired"

    hire_deadline = job.get("hire_deadline")
    if hire_deadline:
        hire_deadline = _aware(hire_deadline)
    if hire_deadline and utcnow() > hire_deadline and job.get("status") == "open":
        hired_exists = db.applications.find_one({"job_id": str(job["_id"]), "status": "hired"})
        if not hired_exists:
            job["status"] = "evergreen_expired"
            updates["status"] = "evergreen_expired"
            db.companies.update_one({"_id": to_object_id(job["company_id"])}, {"$inc": {"evergreen_flag_count": 1}})

    if job.get("status") == "open":
        recruiter = db.users.find_one({"_id": to_object_id(job["recruiter_id"])})
        score, status_label, reason = compute_ghost_score(job, recruiter)
        if status_label != job.get("ghost_status") or abs(score - (job.get("ghost_score") or 0)) > 0.5:
            job["ghost_score"] = score
            job["ghost_status"] = status_label
            job["ghost_reason"] = reason
            updates.update({"ghost_score": score, "ghost_status": status_label, "ghost_reason": reason})

    if updates:
        db.jobs.update_one({"_id": job["_id"]}, {"$set": updates})

    return job


@router.post("/check-bias")
def check_bias(payload: BiasCheckRequest, current_user: dict = Depends(require_recruiter)):
    return ai_service.detect_bias(payload.description)


@router.post("", response_model=JobOut)
def create_job(payload: JobCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    # Duplicate-listing check: same company, near-identical open listing.
    for existing in db.jobs.find({"company_id": current_user["company_id"], "status": "open"}):
        if _normalize_title(existing["title"]) == _normalize_title(payload.title) and \
                _token_overlap(existing["description"], payload.description) > 0.6:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "A near-duplicate open listing already exists for this role. "
                                "Use the existing listing instead of creating another one.",
                    "existing_job_id": str(existing["_id"]),
                    "existing_job_title": existing["title"],
                },
            )

    # Fake-experience-requirement check.
    mismatch_result = ai_service.check_experience_mismatch(
        payload.description, payload.experience_level, payload.min_experience_years
    )
    if mismatch_result.get("mismatch") and not payload.experience_mismatch_justification:
        raise HTTPException(
            status_code=400,
            detail=f"Experience mismatch detected: {mismatch_result.get('reason')} "
                   f"Please adjust the description/experience level, or provide experience_mismatch_justification.",
        )

    # AI category suggestion - non-blocking, flags for review if recruiter's choice diverges.
    suggested_category = ai_service.suggest_category(payload.description)
    category_review_status = "ok" if suggested_category == payload.category else "pending_review"

    fraud_result = ai_service.fraud_scan(payload.description, payload.salary_min, payload.salary_max)
    bias_result = ai_service.detect_bias(payload.description)

    now = utcnow()
    job = {
        "company_id": current_user["company_id"],
        "recruiter_id": current_user["id"],
        "title": payload.title,
        "description": payload.description,
        "location": payload.location,
        "remote": payload.remote,
        "employment_type": payload.employment_type,
        "required_skills": payload.required_skills,
        "preferred_skills": payload.preferred_skills,
        "min_experience_years": payload.min_experience_years,
        "salary_min": payload.salary_min,
        "salary_max": payload.salary_max,
        "currency": payload.currency,
        "status": "removed" if fraud_result.get("likely_scam") else "open",
        "created_at": now,
        "last_refreshed_at": now,
        "expires_at": now + timedelta(days=30),
        "refresh_count": 0,
        "ghost_status": "actively_hiring",
        "ghost_score": 0,
        "ghost_reason": None,
        "bias_flags": bias_result.get("flags", []),
        "fraud_flags": fraud_result.get("flags", []),
        "fraud_score": fraud_result.get("score", 0),

        "poster_type": payload.poster_type,
        "experience_level": payload.experience_level,
        "category": payload.category,
        "category_review_status": category_review_status,
        "location_type": payload.location_type,
        "office_city": payload.office_city,
        "hybrid_days_per_week": payload.hybrid_days_per_week,
        "notice_period_days": payload.notice_period_days,
        "hire_deadline": payload.hire_deadline,
        "budget_approved": payload.budget_approved,
        "micro_screen_questions": payload.micro_screen_questions,
        "skill_test_enabled": payload.skill_test_enabled,
        "skill_test_questions": payload.skill_test_questions,
        "probation_period_months": payload.probation_period_months,
        "probation_salary": payload.probation_salary,
        "probation_benefits_notes": payload.probation_benefits_notes,
        "filled_internally": False,
        "duplicate_of_job_id": None,
        "location_change_pending": False,
    }
    result = db.jobs.insert_one(job)
    job["_id"] = result.inserted_id

    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$inc": {"jobs_posted_count": 1}})

    return serialize(job)


@router.get("", response_model=list[JobListOut])
def list_jobs(
    search: str | None = None,
    location: str | None = None,
    remote: bool | None = None,
    employment_type: str | None = None,
    company_id: str | None = None,
    location_type: str | None = None,
    experience_level: str | None = None,
    db: Database = Depends(get_db),
):
    query: dict = {"status": {"$ne": "removed"}}
    if search:
        query["$or"] = [
            {"title": {"$regex": search, "$options": "i"}},
            {"description": {"$regex": search, "$options": "i"}},
        ]
    if location:
        query["location"] = {"$regex": location, "$options": "i"}
    if remote is not None:
        query["remote"] = remote
    if employment_type:
        query["employment_type"] = employment_type
    if company_id:
        query["company_id"] = company_id
    if location_type:
        query["location_type"] = location_type
    if experience_level:
        query["experience_level"] = experience_level

    jobs = list(db.jobs.find(query).sort("created_at", -1))
    jobs = [_refresh_job_status(db, j) for j in jobs]

    company_ids = {j["company_id"] for j in jobs}
    companies = {
        str(c["_id"]): c["name"]
        for c in db.companies.find({"_id": {"$in": [to_object_id(cid) for cid in company_ids]}})
    } if company_ids else {}

    out = []
    for j in jobs:
        sj = serialize(j)
        sj["company_name"] = companies.get(j["company_id"])
        out.append(sj)
    return out


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Database = Depends(get_db), current_user: dict | None = Depends(get_current_user_optional)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job = _refresh_job_status(db, job)

    if current_user and current_user["role"] == "candidate":
        db.job_events.insert_one({
            "candidate_id": current_user["id"],
            "job_id": job_id,
            "event_type": "view",
            "created_at": utcnow(),
        })

    return serialize(job)


@router.put("/{job_id}", response_model=JobOut)
def update_job(job_id: str, payload: JobUpdate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    updates = payload.model_dump(exclude_unset=True)

    location_fields_changed = any(
        f in updates and updates[f] != job.get(f) for f in ("location_type", "office_city", "hybrid_days_per_week")
    )

    if "description" in updates:
        fraud_result = ai_service.fraud_scan(updates["description"], job["salary_min"], job["salary_max"])
        bias_result = ai_service.detect_bias(updates["description"])
        updates["fraud_flags"] = fraud_result.get("flags", [])
        updates["fraud_score"] = fraud_result.get("score", 0)
        updates["bias_flags"] = bias_result.get("flags", [])
        if fraud_result.get("likely_scam"):
            updates["status"] = "removed"

    if location_fields_changed and db.applications.count_documents({"job_id": job_id}) > 0:
        updates["location_change_pending"] = True
        new_location_type = updates.get("location_type", job.get("location_type"))
        notice = (
            f"This job's location details were updated after you applied "
            f"(now: {new_location_type}"
            + (f", {updates.get('office_city', job.get('office_city'))}" if new_location_type in ("hybrid", "onsite") else "")
            + ")."
        )
        db.applications.update_many({"job_id": job_id}, {"$set": {"location_change_notice": notice}})

    if updates:
        db.jobs.update_one({"_id": job["_id"]}, {"$set": updates})
    job = db.jobs.find_one({"_id": job["_id"]})
    return serialize(job)


@router.post("/{job_id}/refresh", response_model=JobOut)
def refresh_job(job_id: str, payload: RefreshRequest = RefreshRequest(), current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    job = _refresh_job_status(db, job)
    if job.get("status") == "evergreen_expired" and not payload.repost_justification:
        raise HTTPException(
            status_code=400,
            detail="This listing passed its hire deadline with no hire. Provide repost_justification to repost it.",
        )

    now = utcnow()
    updates = {
        "last_refreshed_at": now,
        "expires_at": now + timedelta(days=30),
        "status": "open",
        "refresh_count": (job.get("refresh_count") or 0) + 1,
        "ghost_status": "actively_hiring",
        "ghost_score": 0,
        "ghost_reason": "Listing was just refreshed by the recruiter",
    }
    db.jobs.update_one({"_id": job["_id"]}, {"$set": updates})
    job = db.jobs.find_one({"_id": job["_id"]})
    return serialize(job)


@router.post("/{job_id}/mark-filled-internally", response_model=JobOut)
def mark_filled_internally(job_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    db.jobs.update_one({"_id": job["_id"]}, {"$set": {"filled_internally": True}})
    db.companies.update_one({"_id": to_object_id(job["company_id"])}, {"$inc": {"internal_hire_count": 1}})
    job = db.jobs.find_one({"_id": job["_id"]})
    return serialize(job)


@router.delete("/{job_id}")
def delete_job(job_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")
    db.jobs.update_one({"_id": job["_id"]}, {"$set": {"status": "removed"}})
    return {"detail": "Job removed"}
