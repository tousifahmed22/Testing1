from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.chat import ConversationCreate, MessageCreate

router = APIRouter(prefix="/chat", tags=["chat"])


def utcnow():
    return datetime.now(timezone.utc)


def _participant_info(db, user_id):
    u = db.users.find_one({"_id": to_object_id(user_id)}, {"full_name": 1, "profile_photo": 1})
    if not u:
        return None
    return {"id": str(u["_id"]), "full_name": u.get("full_name"), "profile_photo": u.get("profile_photo")}


def _enrich_conversation(db, doc, current_user_id):
    out = serialize(doc)
    out["participant_details"] = [_participant_info(db, pid) for pid in out.get("participants", []) if pid != current_user_id]
    out["unread_count"] = db.messages.count_documents({"conversation_id": out["id"], "read_by": {"$nin": [current_user_id]}})
    if out.get("type") == "direct" and not out.get("name"):
        other = next((p for p in out["participant_details"] if p), None)
        if other:
            out["display_name"] = other["full_name"]
            out["display_photo"] = other.get("profile_photo")
    else:
        out["display_name"] = out.get("name")
        out["display_photo"] = None
    return out


def _enrich_message(db, doc):
    out = serialize(doc)
    out["sender"] = _participant_info(db, out["sender_id"])
    return out


@router.post("/conversations")
def create_or_get_conversation(payload: ConversationCreate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    all_participants = list(set(payload.participant_ids + [current_user["id"]]))

    if len(all_participants) == 2 and not payload.name:
        existing = db.conversations.find_one({
            "type": "direct",
            "participants": {"$all": all_participants, "$size": 2},
        })
        if existing:
            return _enrich_conversation(db, existing, current_user["id"])

    conv_type = "direct" if len(all_participants) == 2 and not payload.name else "group"
    doc = {
        "type": conv_type,
        "name": payload.name,
        "participants": all_participants,
        "created_at": utcnow(),
        "last_message_at": None,
        "last_message": None,
    }
    result = db.conversations.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _enrich_conversation(db, doc, current_user["id"])


@router.get("/conversations")
def list_conversations(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    docs = list(db.conversations.find({"participants": current_user["id"]}).sort("last_message_at", -1))
    return [_enrich_conversation(db, d, current_user["id"]) for d in docs]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    doc = db.conversations.find_one({"_id": to_object_id(conversation_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if current_user["id"] not in doc.get("participants", []):
        raise HTTPException(status_code=403, detail="Not a participant")
    return _enrich_conversation(db, doc, current_user["id"])


@router.get("/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, le=100),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    conv = db.conversations.find_one({"_id": to_object_id(conversation_id)})
    if not conv or current_user["id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Access denied")

    docs = list(db.messages.find({"conversation_id": conversation_id}).sort("created_at", -1).skip(skip).limit(limit))
    docs.reverse()

    db.messages.update_many(
        {"conversation_id": conversation_id, "read_by": {"$nin": [current_user["id"]]}},
        {"$addToSet": {"read_by": current_user["id"]}},
    )

    return [_enrich_message(db, d) for d in docs]


@router.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str,
    payload: MessageCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    conv = db.conversations.find_one({"_id": to_object_id(conversation_id)})
    if not conv or current_user["id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Access denied")

    doc = {
        "conversation_id": conversation_id,
        "sender_id": current_user["id"],
        "content": payload.content,
        "media_url": payload.media_url,
        "created_at": utcnow(),
        "read_by": [current_user["id"]],
    }
    result = db.messages.insert_one(doc)
    doc["_id"] = result.inserted_id

    db.conversations.update_one(
        {"_id": conv["_id"]},
        {"$set": {"last_message": payload.content[:100], "last_message_at": utcnow()}},
    )

    for pid in conv.get("participants", []):
        if pid != current_user["id"]:
            try:
                db.notifications.insert_one({
                    "user_id": pid,
                    "type": "message",
                    "actor_id": current_user["id"],
                    "entity_id": conversation_id,
                    "entity_type": "conversation",
                    "message": f"{current_user['full_name']}: {payload.content[:60]}",
                    "is_read": False,
                    "created_at": utcnow(),
                })
            except Exception:
                pass

    return _enrich_message(db, doc)


@router.post("/conversations/{conversation_id}/read")
def mark_read(conversation_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.messages.update_many(
        {"conversation_id": conversation_id, "read_by": {"$nin": [current_user["id"]]}},
        {"$addToSet": {"read_by": current_user["id"]}},
    )
    return {"detail": "Marked as read"}


@router.delete("/conversations/{conversation_id}/leave")
def leave_conversation(conversation_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    conv = db.conversations.find_one({"_id": to_object_id(conversation_id)})
    if not conv or current_user["id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Access denied")
    db.conversations.update_one({"_id": conv["_id"]}, {"$pull": {"participants": current_user["id"]}})
    return {"detail": "Left conversation"}
