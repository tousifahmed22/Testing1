from fastapi import APIRouter, Depends, Query
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user_optional
from app.core.mongo_utils import serialize

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def unified_search(
    q: str = Query(..., min_length=1),
    type: str = Query("all"),  # all | people | companies | jobs | posts | groups
    location: str = Query(None),
    industry: str = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    current_user: dict | None = Depends(get_current_user_optional),
    db: Database = Depends(get_db),
):
    results = {"people": [], "companies": [], "jobs": [], "posts": [], "groups": []}

    text_filter = {"$regex": q, "$options": "i"}

    if type in ("all", "people"):
        query = {"$or": [{"full_name": text_filter}, {"headline": text_filter}, {"skills": text_filter}]}
        if location:
            query["location"] = {"$regex": location, "$options": "i"}
        people = list(db.users.find(query, {"full_name": 1, "headline": 1, "profile_photo": 1, "location": 1}).skip(skip).limit(limit))
        results["people"] = [{"id": str(p["_id"]), "full_name": p.get("full_name"), "headline": p.get("headline"), "profile_photo": p.get("profile_photo"), "location": p.get("location")} for p in people]

    if type in ("all", "companies"):
        query = {"$or": [{"name": text_filter}, {"description": text_filter}, {"industry": text_filter}]}
        if industry:
            query["industry"] = {"$regex": industry, "$options": "i"}
        companies = list(db.companies.find(query, {"name": 1, "industry": 1, "logo": 1, "description": 1}).skip(skip).limit(limit))
        results["companies"] = [{"id": str(c["_id"]), "name": c.get("name"), "industry": c.get("industry"), "logo": c.get("logo"), "description": c.get("description")} for c in companies]

    if type in ("all", "jobs"):
        query = {"$or": [{"title": text_filter}, {"description": text_filter}], "status": "open"}
        if location:
            query["location"] = {"$regex": location, "$options": "i"}
        jobs = list(db.jobs.find(query, {"title": 1, "company_id": 1, "location": 1, "salary_min": 1, "salary_max": 1, "created_at": 1}).skip(skip).limit(limit))
        enriched_jobs = []
        for j in jobs:
            entry = {"id": str(j["_id"]), "title": j.get("title"), "location": j.get("location"), "salary_min": j.get("salary_min"), "salary_max": j.get("salary_max"), "created_at": j.get("created_at")}
            if j.get("company_id"):
                try:
                    from app.core.mongo_utils import to_object_id
                    c = db.companies.find_one({"_id": to_object_id(j["company_id"])}, {"name": 1, "logo": 1})
                    if c:
                        entry["company_name"] = c.get("name")
                        entry["company_logo"] = c.get("logo")
                except Exception:
                    pass
            enriched_jobs.append(entry)
        results["jobs"] = enriched_jobs

    if type in ("all", "posts"):
        query = {"content": text_filter, "visibility": "public"}
        posts = list(db.posts.find(query).sort("created_at", -1).skip(skip).limit(limit))
        results["posts"] = []
        for p in posts:
            entry = {"id": str(p["_id"]), "content": p.get("content", "")[:200], "created_at": p.get("created_at")}
            u = db.users.find_one({"_id": p.get("author_id") and __import__("bson").ObjectId(p["author_id"]) if len(p.get("author_id", "")) == 24 else None}, {"full_name": 1}) if p.get("author_id") else None
            results["posts"].append(entry)

    if type in ("all", "groups"):
        query = {"$or": [{"name": text_filter}, {"description": text_filter}], "privacy": "public"}
        groups = list(db.groups.find(query, {"name": 1, "description": 1, "logo": 1, "privacy": 1}).skip(skip).limit(limit))
        results["groups"] = [{"id": str(g["_id"]), "name": g.get("name"), "description": g.get("description"), "logo": g.get("logo")} for g in groups]

    if type != "all":
        return results[type]
    return results
