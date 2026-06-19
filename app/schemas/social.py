from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class PostCreate(BaseModel):
    content: str
    media_urls: list[str] = []
    visibility: str = "public"  # public | connections | private
    repost_of: Optional[str] = None
    group_id: Optional[str] = None


class PostUpdate(BaseModel):
    content: Optional[str] = None
    visibility: Optional[str] = None


class AuthorInfo(BaseModel):
    id: str
    full_name: str
    headline: Optional[str] = None
    profile_photo: Optional[str] = None


class CommentOut(BaseModel):
    id: str
    post_id: str
    user_id: str
    content: str
    parent_id: Optional[str] = None
    created_at: datetime
    author: Optional[AuthorInfo] = None
    replies: list["CommentOut"] = []

    class Config:
        from_attributes = True


CommentOut.model_rebuild()


class PostOut(BaseModel):
    id: str
    author_id: str
    author_type: str
    content: str
    media_urls: list[str] = []
    visibility: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    repost_of: Optional[str] = None
    group_id: Optional[str] = None
    hashtags: list[str] = []
    mentions: list[str] = []
    reactions_count: dict = {}
    comments_count: int = 0
    reposts_count: int = 0
    user_reaction: Optional[str] = None
    author: Optional[AuthorInfo] = None
    original_post: Optional["PostOut"] = None


PostOut.model_rebuild()


class CommentCreate(BaseModel):
    content: str
    parent_id: Optional[str] = None


class ReactRequest(BaseModel):
    reaction_type: str  # like|celebrate|support|love|insightful|funny


class ReactionOut(BaseModel):
    post_id: str
    user_id: str
    reaction_type: str
    created_at: datetime
