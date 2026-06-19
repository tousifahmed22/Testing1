from pymongo import MongoClient
from pymongo.database import Database

from app.core.config import settings

client = MongoClient(settings.MONGO_URI)
db: Database = client[settings.MONGO_DB_NAME]


def get_db() -> Database:
    return db


def init_indexes():
    db.users.create_index("email", unique=True)
    db.users.create_index("profile_url", sparse=True)
    db.jobs.create_index("company_id")
    db.jobs.create_index("status")
    db.applications.create_index([("job_id", 1), ("candidate_id", 1)])
    db.applications.create_index("candidate_id")
    db.job_events.create_index([("candidate_id", 1), ("job_id", 1)])
    db.reviews.create_index("company_id")
    db.mock_interview_sessions.create_index("candidate_id")
    db.mock_interview_sessions.create_index("application_id")
    # Social / LinkedIn features
    db.connections.create_index([("requester_id", 1), ("addressee_id", 1)])
    db.connections.create_index("addressee_id")
    db.follows.create_index([("follower_id", 1), ("following_id", 1), ("following_type", 1)], unique=True)
    db.posts.create_index("author_id")
    db.posts.create_index("created_at")
    db.posts.create_index("hashtags")
    db.posts.create_index("group_id", sparse=True)
    db.reactions.create_index([("post_id", 1), ("user_id", 1)], unique=True)
    db.comments.create_index("post_id")
    db.comments.create_index("parent_id", sparse=True)
    db.conversations.create_index("participants")
    db.messages.create_index("conversation_id")
    db.messages.create_index("created_at")
    db.groups.create_index("name")
    db.group_members.create_index([("group_id", 1), ("user_id", 1)], unique=True)
    db.notifications.create_index("user_id")
    db.notifications.create_index("created_at")
    db.hashtags.create_index("name", unique=True)
    db.profile_views.create_index([("profile_id", 1), ("viewer_id", 1)], unique=True)
