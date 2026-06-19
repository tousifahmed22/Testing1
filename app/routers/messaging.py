import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.messaging import ContactRequestCreate, ContactRequestOut, ContactRequestRespond
from app.services import ai_service

router = APIRouter(prefix="/messaging", tags=["messaging"])

CURRENT_SALARY_RE = re.compile(r"current\s+(salary|ctc)", re.IGNORECASE)


def utcnow():
    return datetime.now(timezone.utc)


def _build_out(db: Database, doc: dict) -> dict:
    out = serialize(doc)
    if out["candidate_accepted"] == "accepted" and out["recruiter_accepted"] == "accepted":
        application = db.applications.find_one({"_id": to_object_id(out["application_id"])})
        candidate = db.users.find_one({"_id": to_object_id(application["candidate_id"])})
        out["candidate_contact"] = {"email": candidate["email"], "phone": candidate.get("phone")}
    else:
        out["candidate_contact"] = None
    return out


@router.post("/contact-requests", response_model=ContactRequestOut)
def create_contact_request(payload: ContactRequestCreate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(payload.application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})

    if current_user["role"] == "candidate":
        if application["candidate_id"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Not your application")
    elif current_user["role"] == "recruiter":
        if job["recruiter_id"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Not your job listing")
    else:
        raise HTTPException(status_code=403, detail="Not authorized")

    if db.contact_requests.find_one({"application_id": payload.application_id}):
        raise HTTPException(status_code=400, detail="A contact request already exists for this application")

    spam_flag, spam_reason = None, None
    if current_user["role"] == "recruiter" and payload.message:
        if CURRENT_SALARY_RE.search(payload.message):
            spam_flag = "flagged"
            spam_reason = "Asking for a candidate's current salary/CTC is not allowed. Ask about expected salary instead."
        else:
            classification = ai_service.classify_outreach(payload.message)
            if classification.get("is_spam"):
                spam_flag = "flagged"
                spam_reason = classification.get("reason")

    request_doc = {
        "application_id": payload.application_id,
        "requested_by_id": current_user["id"],
        "candidate_accepted": "accepted" if current_user["role"] == "candidate" else "pending",
        "recruiter_accepted": "accepted" if current_user["role"] == "recruiter" else "pending",
        "message": payload.message if not spam_flag else None,
        "spam_flag": spam_flag,
        "spam_reason": spam_reason,
        "created_at": utcnow(),
    }
    if spam_flag:
        # Spam-flagged outreach never reaches the candidate's inbox.
        raise HTTPException(status_code=400, detail=f"Message blocked by spam shield: {spam_reason}")

    result = db.contact_requests.insert_one(request_doc)
    request_doc["_id"] = result.inserted_id
    return _build_out(db, request_doc)


@router.put("/contact-requests/{request_id}/respond", response_model=ContactRequestOut)
def respond_contact_request(request_id: str, payload: ContactRequestRespond, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    request_doc = db.contact_requests.find_one({"_id": to_object_id(request_id)})
    if not request_doc:
        raise HTTPException(status_code=404, detail="Contact request not found")

    field = "candidate_accepted" if current_user["role"] == "candidate" else "recruiter_accepted"
    new_status = "accepted" if payload.accept else "declined"
    db.contact_requests.update_one({"_id": request_doc["_id"]}, {"$set": {field: new_status}})
    request_doc = db.contact_requests.find_one({"_id": request_doc["_id"]})
    return _build_out(db, request_doc)


@router.get("/contact-requests/{application_id}", response_model=ContactRequestOut)
def get_contact_request(application_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    request_doc = db.contact_requests.find_one({"application_id": application_id})
    if not request_doc:
        raise HTTPException(status_code=404, detail="No contact request for this application")
    return _build_out(db, request_doc)
