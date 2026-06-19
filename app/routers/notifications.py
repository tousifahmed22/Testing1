from fastapi import APIRouter, Depends, Query
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.mongo_utils import serialize, to_object_id

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _enrich(db, doc):
    out = serialize(doc)
    if out.get("actor_id"):
        u = db.users.find_one({"_id": to_object_id(out["actor_id"])}, {"full_name": 1, "profile_photo": 1})
        if u:
            out["actor_name"] = u.get("full_name")
            out["actor_photo"] = u.get("profile_photo")
    return out


@router.get("")
def list_notifications(
    skip: int = Query(0, ge=0),
    limit: int = Query(30, le=100),
    unread_only: bool = False,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    query = {"user_id": current_user["id"]}
    if unread_only:
        query["is_read"] = False
    docs = list(db.notifications.find(query).sort("created_at", -1).skip(skip).limit(limit))
    return [_enrich(db, d) for d in docs]


@router.get("/unread-count")
def unread_count(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    count = db.notifications.count_documents({"user_id": current_user["id"], "is_read": False})
    return {"count": count}


@router.post("/{notification_id}/read")
def mark_read(notification_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.notifications.update_one(
        {"_id": to_object_id(notification_id), "user_id": current_user["id"]},
        {"$set": {"is_read": True}},
    )
    return {"detail": "Marked as read"}


@router.post("/read-all")
def mark_all_read(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.notifications.update_many({"user_id": current_user["id"], "is_read": False}, {"$set": {"is_read": True}})
    return {"detail": "All notifications marked as read"}


@router.delete("/{notification_id}")
def delete_notification(notification_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.notifications.delete_one({"_id": to_object_id(notification_id), "user_id": current_user["id"]})
    return {"detail": "Deleted"}
