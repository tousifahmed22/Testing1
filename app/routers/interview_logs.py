from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_recruiter
from app.core.mongo_utils import to_object_id
from app.schemas.messaging import InterviewLogEntryCreate, InterviewLogOut

router = APIRouter(prefix="/interview-logs", tags=["interview_logs"])


def utcnow():
    return datetime.now(timezone.utc)


def _load_application_and_job(db: Database, application_id: str, current_user: dict) -> tuple[dict, dict]:
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    recruiter = db.users.find_one({"_id": to_object_id(current_user["id"])})
    is_job_owner = job["recruiter_id"] == current_user["id"]
    is_same_company = bool(recruiter) and recruiter.get("company_id") == job.get("company_id")
    if not (is_job_owner or is_same_company):
        raise HTTPException(status_code=403, detail="Only recruiters at this job's company can access this interview log")

    return application, job


@router.get("/{application_id}", response_model=InterviewLogOut)
def get_interview_log(application_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    application, job = _load_application_and_job(db, application_id, current_user)

    log = db.interview_logs.find_one({"application_id": application_id})
    if not log:
        return InterviewLogOut(application_id=application_id, job_id=str(job["_id"]), entries=[])

    return InterviewLogOut(application_id=application_id, job_id=log["job_id"], entries=log.get("entries", []))


@router.post("/{application_id}", response_model=InterviewLogOut)
def add_interview_log_entry(application_id: str, payload: InterviewLogEntryCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    application, job = _load_application_and_job(db, application_id, current_user)

    entry = {
        "interviewer_id": current_user["id"],
        "interviewer_name": current_user["full_name"],
        "at": utcnow(),
        "questions_asked": payload.questions_asked,
        "topics_covered": payload.topics_covered,
        "notes": payload.notes,
    }

    db.interview_logs.update_one(
        {"application_id": application_id},
        {
            "$setOnInsert": {"application_id": application_id, "job_id": str(job["_id"])},
            "$push": {"entries": entry},
        },
        upsert=True,
    )

    log = db.interview_logs.find_one({"application_id": application_id})
    return InterviewLogOut(application_id=application_id, job_id=log["job_id"], entries=log.get("entries", []))
