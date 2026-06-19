from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class ConversationCreate(BaseModel):
    participant_ids: list[str]
    name: Optional[str] = None  # for group conversations


class MessageCreate(BaseModel):
    content: str
    media_url: Optional[str] = None


class ParticipantInfo(BaseModel):
    id: str
    full_name: str
    profile_photo: Optional[str] = None


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    sender_id: str
    content: str
    media_url: Optional[str] = None
    created_at: datetime
    read_by: list[str] = []
    sender: Optional[ParticipantInfo] = None


class ConversationOut(BaseModel):
    id: str
    type: str  # direct | group
    name: Optional[str] = None
    participants: list[str] = []
    participant_details: list[ParticipantInfo] = []
    created_at: datetime
    last_message_at: Optional[datetime] = None
    last_message: Optional[str] = None
    unread_count: int = 0
