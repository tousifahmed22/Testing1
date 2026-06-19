from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class ConnectionRequest(BaseModel):
    addressee_id: str


class ConnectionRespond(BaseModel):
    action: str  # "accept" | "reject"


class ConnectionOut(BaseModel):
    id: str
    requester_id: str
    addressee_id: str
    status: str  # pending | accepted | rejected | blocked
    created_at: datetime
    requester_name: Optional[str] = None
    requester_headline: Optional[str] = None
    requester_photo: Optional[str] = None
    addressee_name: Optional[str] = None
    addressee_headline: Optional[str] = None
    addressee_photo: Optional[str] = None


class PersonOut(BaseModel):
    id: str
    full_name: str
    headline: Optional[str] = None
    profile_photo: Optional[str] = None
    location: Optional[str] = None
    connection_status: Optional[str] = None  # none|pending_sent|pending_received|connected
    mutual_connections: int = 0
