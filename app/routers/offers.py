from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.constants import EXPERIENCE_LEVELS
from app.core.database import get_db
from app.core.deps import get_current_user, require_candidate, require_recruiter
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.offer import OfferOut, VerbalOfferCreate, WrittenOfferCreate

router = APIRouter(prefix="/offers", tags=["offers"])


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _level_rank(level: str) -> int:
    return EXPERIENCE_LEVELS.index(level) if level in EXPERIENCE_LEVELS else 0


def _with_computed(offer: dict) -> dict:
    out = serialize(offer)
    ghosting_deadline = None
    is_ghosted = False
    ref_started = offer.get("reference_check_started_at")
    if ref_started:
        ghosting_deadline = _aware(ref_started) + timedelta(days=7)
        if not offer.get("written_offer_at") and utcnow() > ghosting_deadline:
            is_ghosted = True
    out["ghosting_deadline"] = ghosting_deadline
    out["is_ghosted"] = is_ghosted
    return out


@router.post("/{application_id}/verbal", response_model=OfferOut)
def make_verbal_offer(application_id: str, payload: VerbalOfferCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    if application["status"] != "shortlisted":
        raise HTTPException(status_code=400, detail="A verbal offer can only be extended to a shortlisted candidate")

    below_range = payload.offered_salary < job["salary_min"] or _level_rank(payload.offered_level) < _level_rank(job["experience_level"])
    if below_range and not payload.candidate_consent_below_range:
        raise HTTPException(
            status_code=400,
            detail="Offer is below the posted salary range or job level. The candidate's recorded consent "
                   "(candidate_consent_below_range=true) is required to proceed.",
        )

    now = utcnow()
    offer = {
        "application_id": application_id,
        "job_id": application["job_id"],
        "company_id": job["company_id"],
        "posted_salary_min": job["salary_min"],
        "posted_salary_max": job["salary_max"],
        "posted_level": job["experience_level"],
        "offered_salary": payload.offered_salary,
        "offered_level": payload.offered_level,
        "candidate_consent_below_range": payload.candidate_consent_below_range,
        "verbal_offer_at": now,
        "written_offer_at": None,
        "reference_check_started_at": None,
    }
    db.offer_records.update_one({"application_id": application_id}, {"$set": offer}, upsert=True)
    offer = db.offer_records.find_one({"application_id": application_id})

    db.applications.update_one(
        {"_id": application["_id"]},
        {
            "$set": {"status": "offer_extended", "last_status_change_at": now, "recruiter_last_viewed_at": now},
            "$push": {"status_history": {"status": "offer_extended", "at": now, "note": None}},
        },
    )
    # Other finalists for the same role must be updated within 5 days, or the platform flags it.
    db.applications.update_many(
        {
            "job_id": application["job_id"],
            "status": {"$in": ["under_review", "shortlisted"]},
            "_id": {"$ne": application["_id"]},
        },
        {"$set": {"peer_offer_update_due_by": now + timedelta(days=5)}},
    )

    return _with_computed(offer)


@router.post("/{application_id}/written", response_model=OfferOut)
def make_written_offer(application_id: str, payload: WrittenOfferCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    offer = db.offer_records.find_one({"application_id": application_id})
    if not offer:
        raise HTTPException(status_code=400, detail="No verbal offer was recorded for this application")

    updates = {"written_offer_at": utcnow()}
    if payload.offered_salary is not None:
        updates["offered_salary"] = payload.offered_salary
    if payload.offered_level is not None:
        updates["offered_level"] = payload.offered_level

    db.offer_records.update_one({"_id": offer["_id"]}, {"$set": updates})
    offer = db.offer_records.find_one({"_id": offer["_id"]})
    return _with_computed(offer)


@router.post("/{application_id}/flag-silence", response_model=OfferOut)
def flag_silence(application_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application or application["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your application")

    offer = db.offer_records.find_one({"application_id": application_id})
    if not offer or not offer.get("verbal_offer_at"):
        raise HTTPException(status_code=400, detail="No verbal offer was recorded for this application")
    if offer.get("written_offer_at"):
        raise HTTPException(status_code=400, detail="A written offer has already been sent")
    if utcnow() - _aware(offer["verbal_offer_at"]) <= timedelta(hours=48):
        raise HTTPException(status_code=400, detail="Recruiters have 48 hours from a verbal offer to send a written offer")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if job:
        db.users.update_one({"_id": to_object_id(job["recruiter_id"])}, {"$inc": {"accountability_strikes": 1}})

    return _with_computed(offer)


@router.post("/{application_id}/start-reference-check", response_model=OfferOut)
def start_reference_check(application_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    if application["status"] != "offer_extended":
        raise HTTPException(status_code=400, detail="Reference checks can only start after an offer has been extended")

    offer = db.offer_records.find_one({"application_id": application_id})
    if not offer:
        raise HTTPException(status_code=400, detail="No offer was recorded for this application")

    db.offer_records.update_one({"_id": offer["_id"]}, {"$set": {"reference_check_started_at": utcnow()}})
    offer = db.offer_records.find_one({"_id": offer["_id"]})
    return _with_computed(offer)


@router.get("/{application_id}", response_model=OfferOut)
def get_offer(application_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if current_user["role"] == "candidate":
        if application["candidate_id"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Not your application")
    else:
        job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
        if not job or job["recruiter_id"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Not your job listing")

    offer = db.offer_records.find_one({"application_id": application_id})
    if not offer:
        raise HTTPException(status_code=404, detail="No offer record for this application")
    return _with_computed(offer)
