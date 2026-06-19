from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user, get_current_user_optional
from app.core.mongo_utils import new_sub_id, serialize, to_object_id
from app.core.s3 import upload_file_to_s3

router = APIRouter(prefix="/profiles", tags=["profiles"])


def utcnow():
    return datetime.now(timezone.utc)


def _public_profile(db, user_doc, current_user_id=None):
    u = serialize(user_doc)
    u.pop("hashed_password", None)
    u.pop("privacy_settings", None)

    conn_count = db.connections.count_documents({
        "$or": [{"requester_id": u["id"]}, {"addressee_id": u["id"]}],
        "status": "accepted",
    })
    u["connections_count"] = conn_count
    u["followers_count"] = db.follows.count_documents({"following_id": u["id"], "following_type": "user"})

    connection_status = "none"
    if current_user_id and current_user_id != u["id"]:
        conn = db.connections.find_one({
            "$or": [
                {"requester_id": current_user_id, "addressee_id": u["id"]},
                {"requester_id": u["id"], "addressee_id": current_user_id},
            ]
        })
        if conn:
            if conn["status"] == "accepted":
                connection_status = "connected"
            elif conn["status"] == "pending":
                connection_status = "pending_sent" if conn["requester_id"] == current_user_id else "pending_received"
            else:
                connection_status = conn["status"]
        is_following = bool(db.follows.find_one({"follower_id": current_user_id, "following_id": u["id"], "following_type": "user"}))
        u["is_following"] = is_following

    u["connection_status"] = connection_status
    return u


@router.get("/public/{user_id}")
def get_public_profile(user_id: str, current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    user = db.users.find_one({"_id": to_object_id(user_id)})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    uid = current_user["id"] if current_user else None

    if uid and uid != user_id:
        db.profile_views.update_one(
            {"profile_id": user_id, "viewer_id": uid},
            {"$set": {"viewed_at": utcnow()}},
            upsert=True,
        )

    return _public_profile(db, user, uid)


@router.get("/public/url/{profile_url}")
def get_profile_by_url(profile_url: str, current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    user = db.users.find_one({"profile_url": profile_url})
    if not user:
        raise HTTPException(status_code=404, detail="Profile not found")
    uid = current_user["id"] if current_user else None
    return _public_profile(db, user, uid)


@router.get("/me/viewers")
def who_viewed_my_profile(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    views = list(db.profile_views.find({"profile_id": current_user["id"]}).sort("viewed_at", -1).limit(20))
    result = []
    for v in views:
        u = db.users.find_one({"_id": to_object_id(v["viewer_id"])}, {"full_name": 1, "profile_photo": 1, "headline": 1})
        if u:
            result.append({
                "viewer_id": v["viewer_id"],
                "full_name": u.get("full_name"),
                "profile_photo": u.get("profile_photo"),
                "headline": u.get("headline"),
                "viewed_at": v["viewed_at"],
            })
    return result


# --- Experience ---

@router.post("/me/experience")
def add_experience(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id(), "created_at": utcnow()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"experience": entry}})
    return entry


@router.put("/me/experience/{entry_id}")
def update_experience(entry_id: str, payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one(
        {"_id": to_object_id(current_user["id"]), "experience.id": entry_id},
        {"$set": {f"experience.$.{k}": v for k, v in payload.items()}},
    )
    return {"detail": "Updated"}


@router.delete("/me/experience/{entry_id}")
def delete_experience(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"experience": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Education ---

@router.post("/me/education")
def add_education(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id(), "created_at": utcnow()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"education": entry}})
    return entry


@router.put("/me/education/{entry_id}")
def update_education(entry_id: str, payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one(
        {"_id": to_object_id(current_user["id"]), "education.id": entry_id},
        {"$set": {f"education.$.{k}": v for k, v in payload.items()}},
    )
    return {"detail": "Updated"}


@router.delete("/me/education/{entry_id}")
def delete_education(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"education": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Certifications ---

@router.post("/me/certifications")
def add_certification(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id(), "created_at": utcnow()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"certifications": entry}})
    return entry


@router.delete("/me/certifications/{entry_id}")
def delete_certification(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"certifications": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Projects ---

@router.post("/me/projects")
def add_project(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id(), "created_at": utcnow()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"projects": entry}})
    return entry


@router.delete("/me/projects/{entry_id}")
def delete_project(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"projects": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Volunteer Experience ---

@router.post("/me/volunteer")
def add_volunteer(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id(), "created_at": utcnow()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"volunteer_experience": entry}})
    return entry


@router.delete("/me/volunteer/{entry_id}")
def delete_volunteer(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"volunteer_experience": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Languages ---

@router.post("/me/languages")
def add_language(payload: dict, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    entry = {**payload, "id": new_sub_id()}
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$push": {"languages": entry}})
    return entry


@router.delete("/me/languages/{entry_id}")
def delete_language(entry_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$pull": {"languages": {"id": entry_id}}})
    return {"detail": "Deleted"}


# --- Profile media & URL ---

@router.put("/me/avatar")
def update_avatar(url: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"profile_photo": url}})
    return {"detail": "Avatar updated"}


@router.put("/me/banner")
def update_banner(url: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"banner_image": url}})
    return {"detail": "Banner updated"}


@router.post("/me/avatar/upload")
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    data = await file.read()
    url = upload_file_to_s3(data, file.filename or "avatar", "avatars")
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"profile_photo": url}})
    updated = serialize(db.users.find_one({"_id": to_object_id(current_user["id"])}))
    return updated


@router.post("/me/banner/upload")
async def upload_banner(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    data = await file.read()
    url = upload_file_to_s3(data, file.filename or "banner", "banners")
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"banner_image": url}})
    updated = serialize(db.users.find_one({"_id": to_object_id(current_user["id"])}))
    return updated


@router.put("/me/profile-url")
def set_profile_url(profile_url: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    existing = db.users.find_one({"profile_url": profile_url})
    if existing and str(existing["_id"]) != current_user["id"]:
        raise HTTPException(status_code=400, detail="Profile URL already taken")
    db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": {"profile_url": profile_url}})
    return {"detail": "Profile URL updated", "profile_url": profile_url}
