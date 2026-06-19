from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user, get_current_user_optional
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.groups import GroupCreate, GroupUpdate

router = APIRouter(prefix="/groups", tags=["groups"])


def utcnow():
    return datetime.now(timezone.utc)


def _enrich_group(db, doc, current_user_id=None):
    out = serialize(doc)
    out["members_count"] = db.group_members.count_documents({"group_id": out["id"], "status": "active"})
    out["posts_count"] = db.posts.count_documents({"group_id": out["id"]})
    out["member_status"] = None
    if current_user_id:
        m = db.group_members.find_one({"group_id": out["id"], "user_id": current_user_id})
        if m:
            out["member_status"] = m["role"] if m["status"] == "active" else m["status"]
    return out


@router.post("")
def create_group(payload: GroupCreate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = {
        "name": payload.name,
        "description": payload.description,
        "logo": None,
        "privacy": payload.privacy,
        "created_by": current_user["id"],
        "created_at": utcnow(),
    }
    result = db.groups.insert_one(doc)
    doc["_id"] = result.inserted_id

    db.group_members.insert_one({
        "group_id": str(result.inserted_id),
        "user_id": current_user["id"],
        "role": "admin",
        "status": "active",
        "joined_at": utcnow(),
    })

    return _enrich_group(db, doc, current_user["id"])


@router.get("")
def list_groups(
    q: str = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    current_user: dict | None = Depends(get_current_user_optional),
    db: Database = Depends(get_db),
):
    query = {"privacy": "public"}
    if q:
        query["name"] = {"$regex": q, "$options": "i"}
    docs = list(db.groups.find(query).skip(skip).limit(limit))
    uid = current_user["id"] if current_user else None
    return [_enrich_group(db, d, uid) for d in docs]


@router.get("/{group_id}")
def get_group(group_id: str, current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    doc = db.groups.find_one({"_id": to_object_id(group_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Group not found")
    uid = current_user["id"] if current_user else None
    return _enrich_group(db, doc, uid)


@router.put("/{group_id}")
def update_group(group_id: str, payload: GroupUpdate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.groups.find_one({"_id": to_object_id(group_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Group not found")
    m = db.group_members.find_one({"group_id": group_id, "user_id": current_user["id"], "role": "admin"})
    if not m:
        raise HTTPException(status_code=403, detail="Admin access required")
    updates = payload.model_dump(exclude_unset=True)
    db.groups.update_one({"_id": doc["_id"]}, {"$set": updates})
    doc = db.groups.find_one({"_id": doc["_id"]})
    return _enrich_group(db, doc, current_user["id"])


@router.post("/{group_id}/join")
def join_group(group_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.groups.find_one({"_id": to_object_id(group_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Group not found")
    existing = db.group_members.find_one({"group_id": group_id, "user_id": current_user["id"]})
    if existing:
        raise HTTPException(status_code=400, detail="Already a member or request pending")

    status = "active" if doc["privacy"] == "public" else "pending"
    db.group_members.insert_one({
        "group_id": group_id,
        "user_id": current_user["id"],
        "role": "member",
        "status": status,
        "joined_at": utcnow(),
    })
    return {"detail": "Joined" if status == "active" else "Request sent"}


@router.delete("/{group_id}/leave")
def leave_group(group_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    result = db.group_members.delete_one({"group_id": group_id, "user_id": current_user["id"]})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Not a member")
    return {"detail": "Left group"}


@router.get("/{group_id}/members")
def list_members(group_id: str, db: Database = Depends(get_db)):
    members = list(db.group_members.find({"group_id": group_id, "status": "active"}))
    result = []
    for m in members:
        u = db.users.find_one({"_id": to_object_id(m["user_id"])}, {"full_name": 1, "profile_photo": 1, "headline": 1})
        if u:
            result.append({
                "user_id": m["user_id"],
                "role": m["role"],
                "joined_at": m["joined_at"],
                "full_name": u.get("full_name"),
                "profile_photo": u.get("profile_photo"),
                "headline": u.get("headline"),
            })
    return result


@router.get("/{group_id}/posts")
def group_posts(
    group_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    current_user: dict | None = Depends(get_current_user_optional),
    db: Database = Depends(get_db),
):
    from app.routers.social import _enrich_post
    docs = list(db.posts.find({"group_id": group_id}).sort("created_at", -1).skip(skip).limit(limit))
    uid = current_user["id"] if current_user else None
    return [_enrich_post(db, d, uid) for d in docs]


@router.get("/my/memberships")
def my_groups(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    memberships = list(db.group_members.find({"user_id": current_user["id"], "status": "active"}))
    result = []
    for m in memberships:
        g = db.groups.find_one({"_id": to_object_id(m["group_id"])})
        if g:
            out = _enrich_group(db, g, current_user["id"])
            result.append(out)
    return result
