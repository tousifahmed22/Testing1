from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: str
    user_id: str
    type: str  # connection_request|connection_accepted|post_reaction|post_comment|comment_reply|mention|job_match|message|group_invite|follow|birthday|work_anniversary
    actor_id: Optional[str] = None
    entity_id: Optional[str] = None
    entity_type: Optional[str] = None  # post|comment|job|group|conversation
    message: str
    is_read: bool = False
    created_at: datetime
    actor_name: Optional[str] = None
    actor_photo: Optional[str] = None
