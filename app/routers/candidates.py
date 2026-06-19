from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate
from app.core.mongo_utils import new_sub_id, to_object_id
from app.schemas.user import (
    CandidateProfileUpdate,
    PrivacySettingsUpdate,
    SkillEntryIn,
    SkillEntryOut,
    UserOut,
)

router = APIRouter(prefix="/candidates", tags=["candidates"])


def utcnow():
    return datetime.now(timezone.utc)


@router.put("/me/profile", response_model=UserOut)
def update_profile(
    payload: CandidateProfileUpdate,
    current_user: dict = Depends(require_candidate),
    db: Database = Depends(get_db),
):
    updates = payload.model_dump(exclude_unset=True)
    if updates:
        db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": updates})
    user = db.users.find_one({"_id": to_object_id(current_user["id"])})
    user["id"] = str(user.pop("_id"))
    return user


@router.put("/me/privacy", response_model=UserOut)
def update_privacy(
    payload: PrivacySettingsUpdate,
    current_user: dict = Depends(require_candidate),
    db: Database = Depends(get_db),
):
    settings_dict = dict(current_user.get("privacy_settings") or {})
    for field, value in payload.model_dump(exclude_unset=True).items():
        settings_dict[field] = value
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"privacy_settings": settings_dict}})
    user = db.users.find_one({"_id": to_object_id(current_user["id"])})
    user["id"] = str(user.pop("_id"))
    return user


@router.delete("/me")
def delete_account(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    db.users.delete_one({"_id": to_object_id(current_user["id"])})
    db.applications.delete_many({"candidate_id": current_user["id"]})
    db.resume_versions.delete_many({"candidate_id": current_user["id"]})
    db.job_events.delete_many({"candidate_id": current_user["id"]})
    return {"detail": "Account and associated data deleted"}


@router.post("/me/skills", response_model=SkillEntryOut)
def add_skill_entry(
    payload: SkillEntryIn,
    current_user: dict = Depends(require_candidate),
    db: Database = Depends(get_db),
):
    entry = payload.model_dump()
    entry["id"] = new_sub_id()
    entry["created_at"] = utcnow()
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"skill_entries": entry}})
    return entry


@router.get("/me/skills", response_model=list[SkillEntryOut])
def list_skill_entries(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    user = db.users.find_one({"_id": to_object_id(current_user["id"])}, {"skill_entries": 1})
    return user.get("skill_entries") or []


@router.delete("/me/skills/{entry_id}")
def delete_skill_entry(entry_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    result = db.users.update_one(
        {"_id": to_object_id(current_user["id"])},
        {"$pull": {"skill_entries": {"id": entry_id}}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Skill entry not found")
    return {"detail": "Deleted"}
