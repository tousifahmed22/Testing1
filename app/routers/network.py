from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.mongo_utils import serialize, to_object_id

router = APIRouter(prefix="/network", tags=["network"])


def utcnow():
    return datetime.now(timezone.utc)


@router.post("/follow")
def follow(following_id: str, following_type: str = "user", current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if following_type == "user" and following_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Cannot follow yourself")
    if following_type not in ("user", "company", "hashtag"):
        raise HTTPException(status_code=400, detail="Invalid following_type")

    existing = db.follows.find_one({"follower_id": current_user["id"], "following_id": following_id, "following_type": following_type})
    if existing:
        raise HTTPException(status_code=400, detail="Already following")

    db.follows.insert_one({
        "follower_id": current_user["id"],
        "following_id": following_id,
        "following_type": following_type,
        "created_at": utcnow(),
    })

    if following_type == "user":
        try:
            db.notifications.insert_one({
                "user_id": following_id,
                "type": "follow",
                "actor_id": current_user["id"],
                "entity_id": current_user["id"],
                "entity_type": "user",
                "message": f"{current_user['full_name']} started following you",
                "is_read": False,
                "created_at": utcnow(),
            })
        except Exception:
            pass

    return {"detail": "Followed"}


@router.delete("/unfollow")
def unfollow(following_id: str, following_type: str = "user", current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    result = db.follows.delete_one({"follower_id": current_user["id"], "following_id": following_id, "following_type": following_type})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Not following")
    return {"detail": "Unfollowed"}


@router.get("/followers")
def get_followers(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    follows = list(db.follows.find({"following_id": current_user["id"], "following_type": "user"}))
    result = []
    for f in follows:
        u = db.users.find_one({"_id": to_object_id(f["follower_id"])}, {"full_name": 1, "headline": 1, "profile_photo": 1})
        if u:
            result.append({"id": str(u["_id"]), "full_name": u.get("full_name"), "headline": u.get("headline"), "profile_photo": u.get("profile_photo")})
    return result


@router.get("/following")
def get_following(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    follows = list(db.follows.find({"follower_id": current_user["id"]}))
    result = []
    for f in follows:
        entry = {"following_id": f["following_id"], "following_type": f["following_type"], "created_at": f["created_at"]}
        if f["following_type"] == "user":
            u = db.users.find_one({"_id": to_object_id(f["following_id"])}, {"full_name": 1, "headline": 1, "profile_photo": 1})
            if u:
                entry["name"] = u.get("full_name")
                entry["profile_photo"] = u.get("profile_photo")
        elif f["following_type"] == "company":
            c = db.companies.find_one({"_id": to_object_id(f["following_id"])}, {"name": 1, "logo": 1})
            if c:
                entry["name"] = c.get("name")
                entry["profile_photo"] = c.get("logo")
        elif f["following_type"] == "hashtag":
            entry["name"] = f"#{f['following_id']}"
        result.append(entry)
    return result


@router.get("/is-following/{following_id}")
def is_following(following_id: str, following_type: str = "user", current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    exists = db.follows.find_one({"follower_id": current_user["id"], "following_id": following_id, "following_type": following_type})
    return {"is_following": bool(exists)}


@router.get("/followers-count/{user_id}")
def followers_count(user_id: str, db: Database = Depends(get_db)):
    count = db.follows.count_documents({"following_id": user_id, "following_type": "user"})
    return {"count": count}
