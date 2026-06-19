from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate
from app.core.mongo_utils import serialize, serialize_many, to_object_id
from app.schemas.review import JdAccuracySurveyCreate, JdAccuracySurveyOut, ReviewCreate, ReviewOut

router = APIRouter(prefix="/reviews", tags=["reviews"])


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@router.post("", response_model=ReviewOut)
def create_review(payload: ReviewCreate, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(payload.application_id)})
    if not application or application["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="You can only review companies you have applied to")

    if db.reviews.find_one({"application_id": payload.application_id}):
        raise HTTPException(status_code=400, detail="You already reviewed this application")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job:
        raise HTTPException(status_code=404, detail="Associated job not found")

    review = {
        "company_id": job["company_id"],
        "candidate_id": current_user["id"],
        "application_id": payload.application_id,
        "rating": payload.rating,
        "process_rating": payload.process_rating,
        "title": payload.title,
        "body": payload.body,
        "created_at": utcnow(),
    }
    result = db.reviews.insert_one(review)
    review["_id"] = result.inserted_id
    return serialize(review)


@router.get("/company/{company_id}", response_model=list[ReviewOut])
def list_company_reviews(company_id: str, db: Database = Depends(get_db)):
    reviews = list(db.reviews.find({"company_id": company_id}).sort("created_at", -1))
    return serialize_many(reviews)


@router.post("/jd-accuracy", response_model=JdAccuracySurveyOut)
def submit_jd_accuracy_survey(payload: JdAccuracySurveyCreate, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(payload.application_id)})
    if not application or application["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="You can only survey jobs you applied to")

    if application["status"] != "hired":
        raise HTTPException(status_code=400, detail="This survey is only available for hired candidates")

    if utcnow() - _aware(application["last_status_change_at"]) < timedelta(days=90):
        raise HTTPException(status_code=400, detail="This survey becomes available 90 days after you were hired")

    if db.jd_accuracy_surveys.find_one({"application_id": payload.application_id}):
        raise HTTPException(status_code=400, detail="You already submitted this survey")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job:
        raise HTTPException(status_code=404, detail="Associated job not found")

    survey = {
        "application_id": payload.application_id,
        "job_id": application["job_id"],
        "company_id": job["company_id"],
        "candidate_id": current_user["id"],
        "accuracy_rating": payload.accuracy_rating,
        "submitted_at": utcnow(),
    }
    result = db.jd_accuracy_surveys.insert_one(survey)
    survey["_id"] = result.inserted_id
    return serialize(survey)
