from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.mongo_utils import serialize, serialize_many, to_object_id
from app.schemas.connections import ConnectionRequest, ConnectionRespond, ConnectionOut, PersonOut

router = APIRouter(prefix="/connections", tags=["connections"])


def utcnow():
    return datetime.now(timezone.utc)


def _enrich_connection(db: Database, conn: dict, current_user_id: str) -> dict:
    out = serialize(conn)
    req = db.users.find_one({"_id": to_object_id(out["requester_id"])}, {"full_name": 1, "headline": 1, "profile_photo": 1})
    adr = db.users.find_one({"_id": to_object_id(out["addressee_id"])}, {"full_name": 1, "headline": 1, "profile_photo": 1})
    if req:
        out["requester_name"] = req.get("full_name")
        out["requester_headline"] = req.get("headline")
        out["requester_photo"] = req.get("profile_photo")
    if adr:
        out["addressee_name"] = adr.get("full_name")
        out["addressee_headline"] = adr.get("headline")
        out["addressee_photo"] = adr.get("profile_photo")
    return out


def _get_connection_status(db: Database, user_a: str, user_b: str) -> str:
    conn = db.connections.find_one({
        "$or": [
            {"requester_id": user_a, "addressee_id": user_b},
            {"requester_id": user_b, "addressee_id": user_a},
        ]
    })
    if not conn:
        return "none"
    if conn["status"] == "accepted":
        return "connected"
    if conn["status"] == "pending":
        if conn["requester_id"] == user_a:
            return "pending_sent"
        return "pending_received"
    return conn["status"]


@router.post("/request", response_model=ConnectionOut)
def send_connection_request(payload: ConnectionRequest, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if payload.addressee_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Cannot connect with yourself")

    existing = db.connections.find_one({
        "$or": [
            {"requester_id": current_user["id"], "addressee_id": payload.addressee_id},
            {"requester_id": payload.addressee_id, "addressee_id": current_user["id"]},
        ]
    })
    if existing:
        if existing["status"] == "accepted":
            raise HTTPException(status_code=400, detail="Already connected")
        if existing["status"] == "pending":
            raise HTTPException(status_code=400, detail="Connection request already pending")

    doc = {
        "requester_id": current_user["id"],
        "addressee_id": payload.addressee_id,
        "status": "pending",
        "created_at": utcnow(),
    }
    result = db.connections.insert_one(doc)
    doc["_id"] = result.inserted_id

    _push_notification(db, payload.addressee_id, "connection_request", current_user["id"], str(result.inserted_id), "connection", f"{current_user['full_name']} sent you a connection request")

    return _enrich_connection(db, doc, current_user["id"])


@router.put("/{connection_id}/respond", response_model=ConnectionOut)
def respond_to_request(connection_id: str, payload: ConnectionRespond, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    conn = db.connections.find_one({"_id": to_object_id(connection_id)})
    if not conn:
        raise HTTPException(status_code=404, detail="Connection request not found")
    if conn["addressee_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your connection request")
    if conn["status"] != "pending":
        raise HTTPException(status_code=400, detail="Request already handled")

    new_status = "accepted" if payload.action == "accept" else "rejected"
    db.connections.update_one({"_id": conn["_id"]}, {"$set": {"status": new_status, "responded_at": utcnow()}})

    if new_status == "accepted":
        _push_notification(db, conn["requester_id"], "connection_accepted", current_user["id"], connection_id, "connection", f"{current_user['full_name']} accepted your connection request")

    conn = db.connections.find_one({"_id": conn["_id"]})
    return _enrich_connection(db, conn, current_user["id"])


@router.delete("/{connection_id}")
def remove_connection(connection_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    conn = db.connections.find_one({"_id": to_object_id(connection_id)})
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    if conn["requester_id"] != current_user["id"] and conn["addressee_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your connection")
    db.connections.delete_one({"_id": conn["_id"]})
    return {"detail": "Connection removed"}


@router.post("/{user_id}/block")
def block_user(user_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    db.connections.delete_many({
        "$or": [
            {"requester_id": current_user["id"], "addressee_id": user_id},
            {"requester_id": user_id, "addressee_id": current_user["id"]},
        ]
    })
    doc = {"requester_id": current_user["id"], "addressee_id": user_id, "status": "blocked", "created_at": utcnow()}
    db.connections.insert_one(doc)
    return {"detail": "User blocked"}


@router.get("/pending", response_model=list[ConnectionOut])
def get_pending_requests(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    docs = list(db.connections.find({"addressee_id": current_user["id"], "status": "pending"}))
    return [_enrich_connection(db, d, current_user["id"]) for d in docs]


@router.get("/my", response_model=list[ConnectionOut])
def get_my_connections(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    docs = list(db.connections.find({
        "$or": [{"requester_id": current_user["id"]}, {"addressee_id": current_user["id"]}],
        "status": "accepted",
    }))
    return [_enrich_connection(db, d, current_user["id"]) for d in docs]


@router.get("/suggestions", response_model=list[PersonOut])
def get_connection_suggestions(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    connected_ids = set()
    for conn in db.connections.find({
        "$or": [{"requester_id": current_user["id"]}, {"addressee_id": current_user["id"]}]
    }):
        connected_ids.add(conn["requester_id"])
        connected_ids.add(conn["addressee_id"])
    connected_ids.add(current_user["id"])

    users = list(db.users.find({"_id": {"$nin": [to_object_id(i) for i in connected_ids if ObjectId.is_valid(i)]}, "role": "candidate"}).limit(10))
    result = []
    for u in users:
        s = serialize(u)
        result.append(PersonOut(
            id=s["id"],
            full_name=s["full_name"],
            headline=s.get("headline"),
            profile_photo=s.get("profile_photo"),
            location=s.get("location"),
            connection_status="none",
            mutual_connections=0,
        ))
    return result


@router.get("/status/{user_id}")
def get_connection_status(user_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    status = _get_connection_status(db, current_user["id"], user_id)
    return {"status": status}


def _push_notification(db, user_id, notif_type, actor_id, entity_id, entity_type, message):
    try:
        db.notifications.insert_one({
            "user_id": user_id,
            "type": notif_type,
            "actor_id": actor_id,
            "entity_id": entity_id,
            "entity_type": entity_type,
            "message": message,
            "is_read": False,
            "created_at": datetime.now(timezone.utc),
        })
    except Exception:
        pass
