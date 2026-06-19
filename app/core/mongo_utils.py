"""Helpers for converting between MongoDB documents and API-facing dicts."""

import uuid

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException


def to_object_id(id_str: str) -> ObjectId:
    try:
        return ObjectId(id_str)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid id format")


def serialize(doc: dict | None) -> dict | None:
    """Converts a Mongo document's _id to a string 'id' field (shallow copy)."""

    if doc is None:
        return None
    out = dict(doc)
    if "_id" in out:
        out["id"] = str(out.pop("_id"))
    return out


def serialize_many(docs) -> list[dict]:
    return [serialize(d) for d in docs]


def new_sub_id() -> str:
    return uuid.uuid4().hex
