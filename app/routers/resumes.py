from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate
from app.core.mongo_utils import serialize, serialize_many, to_object_id
from app.schemas.resume import ResumeOptimizeRequest, ResumeOptimizeResult, ResumeVersionOut
from app.services import ai_service

router = APIRouter(prefix="/resumes", tags=["resumes"])


def utcnow():
    return datetime.now(timezone.utc)


@router.post("/optimize", response_model=ResumeOptimizeResult)
def optimize_resume(payload: ResumeOptimizeRequest, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    job_description = payload.job_description
    job_id = payload.job_id

    if job_id:
        job = db.jobs.find_one({"_id": to_object_id(job_id)})
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        job_description = job["description"]

    if not job_description:
        raise HTTPException(status_code=400, detail="Provide either job_id or job_description")

    result = ai_service.optimize_resume(payload.resume_text, job_description)

    version = {
        "candidate_id": current_user["id"],
        "job_id": job_id,
        "base_resume_text": payload.resume_text,
        "optimized_text": result.get("optimized_resume"),
        "missing_keywords": ", ".join(result.get("missing_keywords", [])),
        "suggestions": "\n".join(result.get("suggestions", [])),
        "created_at": utcnow(),
    }
    db.resume_versions.insert_one(version)

    # Keep the candidate's base resume text up to date for future AI features.
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"resume_text": payload.resume_text}})

    return ResumeOptimizeResult(
        missing_keywords=result.get("missing_keywords", []),
        suggestions=result.get("suggestions", []),
        optimized_resume=result.get("optimized_resume", payload.resume_text),
    )


@router.get("/versions", response_model=list[ResumeVersionOut])
def list_resume_versions(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    versions = list(db.resume_versions.find({"candidate_id": current_user["id"]}).sort("created_at", -1))
    return serialize_many(versions)
