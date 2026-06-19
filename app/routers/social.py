import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user, get_current_user_optional
from app.core.mongo_utils import new_sub_id, serialize, serialize_many, to_object_id
from app.schemas.social import CommentCreate, PostCreate, PostUpdate, ReactRequest

router = APIRouter(prefix="/social", tags=["social"])

HASHTAG_RE = re.compile(r"#(\w+)")
MENTION_RE = re.compile(r"@(\w+)")

VALID_REACTIONS = {"like", "celebrate", "support", "love", "insightful", "funny"}


def utcnow():
    return datetime.now(timezone.utc)


def _push_notification(db, user_id, notif_type, actor_id, entity_id, entity_type, message):
    if user_id == actor_id:
        return
    try:
        db.notifications.insert_one({
            "user_id": user_id,
            "type": notif_type,
            "actor_id": actor_id,
            "entity_id": entity_id,
            "entity_type": entity_type,
            "message": message,
            "is_read": False,
            "created_at": utcnow(),
        })
    except Exception:
        pass


def _author_info(db, author_id):
    u = db.users.find_one({"_id": to_object_id(author_id)}, {"full_name": 1, "headline": 1, "profile_photo": 1})
    if not u:
        return None
    return {"id": str(u["_id"]), "full_name": u.get("full_name"), "headline": u.get("headline"), "profile_photo": u.get("profile_photo")}


def _enrich_post(db, doc, current_user_id=None):
    out = serialize(doc)
    out["author"] = _author_info(db, out["author_id"])

    reactions = list(db.reactions.find({"post_id": out["id"]}))
    counts = {}
    for r in reactions:
        counts[r["reaction_type"]] = counts.get(r["reaction_type"], 0) + 1
    out["reactions_count"] = counts
    out["comments_count"] = db.comments.count_documents({"post_id": out["id"], "parent_id": None})
    out["reposts_count"] = db.posts.count_documents({"repost_of": out["id"]})

    if current_user_id:
        ur = db.reactions.find_one({"post_id": out["id"], "user_id": current_user_id})
        out["user_reaction"] = ur["reaction_type"] if ur else None
    else:
        out["user_reaction"] = None

    if out.get("repost_of"):
        original = db.posts.find_one({"_id": to_object_id(out["repost_of"])})
        if original:
            out["original_post"] = _enrich_post(db, original, current_user_id)

    return out


def _enrich_comment(db, doc):
    out = serialize(doc)
    out["author"] = _author_info(db, out["user_id"])
    out["replies"] = [_enrich_comment(db, r) for r in db.comments.find({"parent_id": out["id"]})]
    return out


# --- POSTS ---

@router.post("/posts")
def create_post(payload: PostCreate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    hashtags = HASHTAG_RE.findall(payload.content)
    mentions = MENTION_RE.findall(payload.content)

    doc = {
        "author_id": current_user["id"],
        "author_type": "user",
        "content": payload.content,
        "media_urls": payload.media_urls,
        "visibility": payload.visibility,
        "repost_of": payload.repost_of,
        "group_id": payload.group_id,
        "hashtags": hashtags,
        "mentions": mentions,
        "created_at": utcnow(),
        "updated_at": None,
        "edit_count": 0,
    }
    result = db.posts.insert_one(doc)
    doc["_id"] = result.inserted_id

    for tag in hashtags:
        db.hashtags.update_one({"name": tag.lower()}, {"$inc": {"posts_count": 1}}, upsert=True)

    for mention in mentions:
        mentioned_user = db.users.find_one({"$or": [{"username": mention}, {"full_name": mention}]})
        if mentioned_user:
            uid = str(mentioned_user["_id"])
            _push_notification(db, uid, "mention", current_user["id"], str(result.inserted_id), "post", f"{current_user['full_name']} mentioned you in a post")

    if payload.repost_of:
        original = db.posts.find_one({"_id": to_object_id(payload.repost_of)})
        if original:
            _push_notification(db, original["author_id"], "post_repost", current_user["id"], str(result.inserted_id), "post", f"{current_user['full_name']} reposted your post")

    return _enrich_post(db, doc, current_user["id"])


@router.get("/posts/{post_id}")
def get_post(post_id: str, current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    doc = db.posts.find_one({"_id": to_object_id(post_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Post not found")
    uid = current_user["id"] if current_user else None
    return _enrich_post(db, doc, uid)


@router.put("/posts/{post_id}")
def update_post(post_id: str, payload: PostUpdate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.posts.find_one({"_id": to_object_id(post_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Post not found")
    if doc["author_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your post")

    updates = payload.model_dump(exclude_unset=True)
    updates["updated_at"] = utcnow()
    db.posts.update_one({"_id": doc["_id"]}, {"$set": updates, "$inc": {"edit_count": 1}})
    doc = db.posts.find_one({"_id": doc["_id"]})
    return _enrich_post(db, doc, current_user["id"])


@router.delete("/posts/{post_id}")
def delete_post(post_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.posts.find_one({"_id": to_object_id(post_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Post not found")
    if doc["author_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your post")
    db.posts.delete_one({"_id": doc["_id"]})
    db.reactions.delete_many({"post_id": post_id})
    db.comments.delete_many({"post_id": post_id})
    return {"detail": "Post deleted"}


# --- FEED ---

@router.get("/feed")
def get_feed(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    connected_ids = set()
    for conn in db.connections.find({
        "$or": [{"requester_id": current_user["id"]}, {"addressee_id": current_user["id"]}],
        "status": "accepted",
    }):
        connected_ids.add(conn["requester_id"])
        connected_ids.add(conn["addressee_id"])

    followed_ids = set()
    for f in db.follows.find({"follower_id": current_user["id"], "following_type": "user"}):
        followed_ids.add(f["following_id"])

    author_ids = connected_ids | followed_ids | {current_user["id"]}

    query = {
        "$or": [
            {"author_id": {"$in": list(author_ids)}, "visibility": {"$in": ["public", "connections"]}},
            {"author_id": current_user["id"]},
            {"visibility": "public"},
        ]
    }

    docs = list(db.posts.find(query, {"group_id": 0}).sort("created_at", -1).skip(skip).limit(limit))
    return [_enrich_post(db, d, current_user["id"]) for d in docs]


@router.get("/posts/user/{user_id}")
def get_user_posts(
    user_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    current_user: dict | None = Depends(get_current_user_optional),
    db: Database = Depends(get_db),
):
    uid = current_user["id"] if current_user else None
    docs = list(db.posts.find({"author_id": user_id, "visibility": "public"}).sort("created_at", -1).skip(skip).limit(limit))
    return [_enrich_post(db, d, uid) for d in docs]


# --- REACTIONS ---

@router.post("/posts/{post_id}/react")
def react_to_post(post_id: str, payload: ReactRequest, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if payload.reaction_type not in VALID_REACTIONS:
        raise HTTPException(status_code=400, detail=f"Invalid reaction. Must be one of: {', '.join(VALID_REACTIONS)}")

    post = db.posts.find_one({"_id": to_object_id(post_id)})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    existing = db.reactions.find_one({"post_id": post_id, "user_id": current_user["id"]})
    if existing:
        if existing["reaction_type"] == payload.reaction_type:
            db.reactions.delete_one({"_id": existing["_id"]})
            return {"action": "removed", "reaction_type": payload.reaction_type}
        db.reactions.update_one({"_id": existing["_id"]}, {"$set": {"reaction_type": payload.reaction_type}})
    else:
        db.reactions.insert_one({
            "post_id": post_id,
            "user_id": current_user["id"],
            "reaction_type": payload.reaction_type,
            "created_at": utcnow(),
        })
        _push_notification(db, post["author_id"], "post_reaction", current_user["id"], post_id, "post", f"{current_user['full_name']} reacted to your post")

    return {"action": "reacted", "reaction_type": payload.reaction_type}


# --- COMMENTS ---

@router.post("/posts/{post_id}/comments")
def add_comment(post_id: str, payload: CommentCreate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    post = db.posts.find_one({"_id": to_object_id(post_id)})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    doc = {
        "post_id": post_id,
        "user_id": current_user["id"],
        "content": payload.content,
        "parent_id": payload.parent_id,
        "created_at": utcnow(),
        "updated_at": None,
    }
    result = db.comments.insert_one(doc)
    doc["_id"] = result.inserted_id

    if payload.parent_id:
        parent = db.comments.find_one({"_id": to_object_id(payload.parent_id)})
        if parent and parent["user_id"] != current_user["id"]:
            _push_notification(db, parent["user_id"], "comment_reply", current_user["id"], str(result.inserted_id), "comment", f"{current_user['full_name']} replied to your comment")
    else:
        if post["author_id"] != current_user["id"]:
            _push_notification(db, post["author_id"], "post_comment", current_user["id"], str(result.inserted_id), "comment", f"{current_user['full_name']} commented on your post")

    return _enrich_comment(db, doc)


@router.get("/posts/{post_id}/comments")
def get_comments(post_id: str, db: Database = Depends(get_db)):
    top_level = list(db.comments.find({"post_id": post_id, "parent_id": None}).sort("created_at", 1))
    return [_enrich_comment(db, c) for c in top_level]


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.comments.find_one({"_id": to_object_id(comment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Comment not found")
    if doc["user_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your comment")
    db.comments.delete_one({"_id": doc["_id"]})
    db.comments.delete_many({"parent_id": comment_id})
    return {"detail": "Comment deleted"}


# --- TRENDING HASHTAGS ---

@router.get("/hashtags/trending")
def trending_hashtags(limit: int = Query(10, le=30), db: Database = Depends(get_db)):
    tags = list(db.hashtags.find().sort("posts_count", -1).limit(limit))
    return [{"name": t["name"], "posts_count": t["posts_count"]} for t in tags]


@router.get("/hashtags/{tag}/posts")
def posts_by_hashtag(tag: str, skip: int = Query(0, ge=0), limit: int = Query(20, le=50), current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    uid = current_user["id"] if current_user else None
    docs = list(db.posts.find({"hashtags": tag.lower(), "visibility": "public"}).sort("created_at", -1).skip(skip).limit(limit))
    return [_enrich_post(db, d, uid) for d in docs]
