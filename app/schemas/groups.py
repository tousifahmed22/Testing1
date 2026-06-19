from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class GroupCreate(BaseModel):
    name: str
    description: Optional[str] = None
    privacy: str = "public"  # public | private


class GroupUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    privacy: Optional[str] = None
    logo: Optional[str] = None


class GroupOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    logo: Optional[str] = None
    privacy: str
    created_by: str
    created_at: datetime
    members_count: int = 0
    posts_count: int = 0
    member_status: Optional[str] = None  # none|pending|active|admin


class GroupMemberOut(BaseModel):
    id: str
    group_id: str
    user_id: str
    role: str  # admin | member
    status: str  # pending | active
    joined_at: datetime
    user_name: Optional[str] = None
    user_photo: Optional[str] = None
