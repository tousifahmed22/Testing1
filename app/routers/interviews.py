from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user, require_candidate, require_recruiter
from app.core.mongo_utils import serialize, serialize_many, to_object_id
from app.schemas.messaging import InterviewSlotBook, InterviewSlotCreate, InterviewSlotOut

router = APIRouter(prefix="/interviews", tags=["interviews"])


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _refresh_slot(db: Database, slot: dict) -> dict:
    """Marks a booked slot as a no-show if the candidate never confirmed attendance and the time has passed."""

    if slot.get("status") == "booked" and not slot.get("attendance_confirmed") and utcnow() > _aware(slot["start_time"]):
        db.interview_slots.update_one({"_id": slot["_id"]}, {"$set": {"status": "no_show", "no_show": True}})
        slot["status"] = "no_show"
        slot["no_show"] = True
        if slot.get("candidate_id"):
            db.users.update_one({"_id": to_object_id(slot["candidate_id"])}, {"$inc": {"no_show_count": 1}})

    slot["ready_for_interview"] = bool(slot.get("interviewer_reviewed"))
    return slot


@router.post("/slots", response_model=InterviewSlotOut)
def create_slot(payload: InterviewSlotCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(payload.job_id)})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    if payload.end_time <= payload.start_time:
        raise HTTPException(status_code=400, detail="end_time must be after start_time")

    slot = {
        "job_id": payload.job_id,
        "recruiter_id": current_user["id"],
        "application_id": None,
        "candidate_id": None,
        "start_time": payload.start_time,
        "end_time": payload.end_time,
        "status": "available",
        "created_at": utcnow(),
        "attendance_confirmed": False,
        "confirmation_deadline": None,
        "interviewer_reviewed": False,
        "no_show": False,
    }
    result = db.interview_slots.insert_one(slot)
    slot["_id"] = result.inserted_id
    return serialize(_refresh_slot(db, slot))


@router.get("/slots/job/{job_id}", response_model=list[InterviewSlotOut])
def list_job_slots(job_id: str, db: Database = Depends(get_db)):
    slots = list(db.interview_slots.find({"job_id": job_id, "status": "available"}).sort("start_time", 1))
    return serialize_many([_refresh_slot(db, s) for s in slots])


@router.get("/slots/me", response_model=list[InterviewSlotOut])
def my_slots(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if current_user["role"] == "recruiter":
        slots = list(db.interview_slots.find({"recruiter_id": current_user["id"], "status": {"$ne": "cancelled"}}).sort("start_time", 1))
    else:
        slots = list(db.interview_slots.find({"candidate_id": current_user["id"]}).sort("start_time", 1))
    return serialize_many([_refresh_slot(db, s) for s in slots])


@router.post("/slots/{slot_id}/book", response_model=InterviewSlotOut)
def book_slot(slot_id: str, payload: InterviewSlotBook, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    slot = db.interview_slots.find_one({"_id": to_object_id(slot_id)})
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    if slot["status"] != "available":
        raise HTTPException(status_code=400, detail="Slot is no longer available")

    application = db.applications.find_one({"_id": to_object_id(payload.application_id)})
    if not application or application["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your application")
    if application["job_id"] != slot["job_id"]:
        raise HTTPException(status_code=400, detail="Application does not match this job's interview slot")

    confirmation_deadline = _aware(slot["start_time"]) - timedelta(hours=24)
    db.interview_slots.update_one(
        {"_id": slot["_id"]},
        {"$set": {
            "status": "booked",
            "application_id": payload.application_id,
            "candidate_id": current_user["id"],
            "confirmation_deadline": confirmation_deadline,
        }},
    )
    slot = db.interview_slots.find_one({"_id": slot["_id"]})
    return serialize(_refresh_slot(db, slot))


@router.post("/slots/{slot_id}/confirm-attendance", response_model=InterviewSlotOut)
def confirm_attendance(slot_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    slot = db.interview_slots.find_one({"_id": to_object_id(slot_id)})
    if not slot or slot.get("candidate_id") != current_user["id"]:
        raise HTTPException(status_code=404, detail="Slot not found")
    if slot["status"] != "booked":
        raise HTTPException(status_code=400, detail="Only booked slots can be confirmed")

    db.interview_slots.update_one({"_id": slot["_id"]}, {"$set": {"attendance_confirmed": True}})
    slot = db.interview_slots.find_one({"_id": slot["_id"]})
    return serialize(_refresh_slot(db, slot))


@router.post("/slots/{slot_id}/confirm-review", response_model=InterviewSlotOut)
def confirm_review(slot_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    slot = db.interview_slots.find_one({"_id": to_object_id(slot_id)})
    if not slot or slot["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=404, detail="Slot not found")

    db.interview_slots.update_one({"_id": slot["_id"]}, {"$set": {"interviewer_reviewed": True}})
    slot = db.interview_slots.find_one({"_id": slot["_id"]})
    return serialize(_refresh_slot(db, slot))


@router.delete("/slots/{slot_id}")
def cancel_slot(slot_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    slot = db.interview_slots.find_one({"_id": to_object_id(slot_id)})
    if not slot or slot["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=404, detail="Slot not found")
    db.interview_slots.update_one({"_id": slot["_id"]}, {"$set": {"status": "cancelled"}})
    return {"detail": "Slot cancelled"}
