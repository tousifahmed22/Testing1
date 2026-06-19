from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import get_current_user, get_current_user_optional, require_recruiter
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.company import CompanyOut, CompanyUpdate
from app.services.scoring import compute_company_trust

router = APIRouter(prefix="/companies", tags=["companies"])


def utcnow():
    return datetime.now(timezone.utc)


class VerificationSubmit(BaseModel):
    registration_document_ref: str


def _with_trust(db: Database, company: dict, current_user_id: str | None = None) -> dict:
    out = serialize(company)
    out.update(compute_company_trust(db, company))
    out["followers_count"] = db.follows.count_documents({"following_id": out["id"], "following_type": "company"})
    if current_user_id:
        out["is_following"] = bool(db.follows.find_one({"follower_id": current_user_id, "following_id": out["id"], "following_type": "company"}))
    else:
        out["is_following"] = False
    return out


@router.get("")
def list_companies(
    q: str = Query(None),
    industry: str = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    db: Database = Depends(get_db),
):
    query = {}
    if q:
        query["name"] = {"$regex": q, "$options": "i"}
    if industry:
        query["industry"] = {"$regex": industry, "$options": "i"}
    companies = list(db.companies.find(query).skip(skip).limit(limit))
    return [serialize(c) for c in companies]


@router.get("/{company_id}", response_model=CompanyOut)
def get_company(company_id: str, current_user: dict | None = Depends(get_current_user_optional), db: Database = Depends(get_db)):
    company = db.companies.find_one({"_id": to_object_id(company_id)})
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    uid = current_user["id"] if current_user else None
    return _with_trust(db, company, uid)


@router.put("/me", response_model=CompanyOut)
def update_my_company(payload: CompanyUpdate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    if not current_user.get("company_id"):
        raise HTTPException(status_code=400, detail="No company associated with this account")

    updates = payload.model_dump(exclude_unset=True)
    if updates:
        db.companies.update_one({"_id": to_object_id(current_user["company_id"])}, {"$set": updates})
    company = db.companies.find_one({"_id": to_object_id(current_user["company_id"])})
    return _with_trust(db, company, current_user["id"])


@router.post("/me/verify", response_model=CompanyOut)
def submit_verification(payload: VerificationSubmit, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    if not current_user.get("company_id"):
        raise HTTPException(status_code=400, detail="No company associated with this account")

    db.companies.update_one(
        {"_id": to_object_id(current_user["company_id"])},
        {"$set": {"registration_document_ref": payload.registration_document_ref, "verification_status": "pending"}},
    )
    company = db.companies.find_one({"_id": to_object_id(current_user["company_id"])})
    return _with_trust(db, company, current_user["id"])


@router.post("/{company_id}/follow")
def follow_company(company_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    company = db.companies.find_one({"_id": to_object_id(company_id)})
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    existing = db.follows.find_one({"follower_id": current_user["id"], "following_id": company_id, "following_type": "company"})
    if existing:
        raise HTTPException(status_code=400, detail="Already following")
    db.follows.insert_one({"follower_id": current_user["id"], "following_id": company_id, "following_type": "company", "created_at": utcnow()})
    return {"detail": "Following company"}


@router.delete("/{company_id}/follow")
def unfollow_company(company_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    result = db.follows.delete_one({"follower_id": current_user["id"], "following_id": company_id, "following_type": "company"})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Not following")
    return {"detail": "Unfollowed company"}


@router.get("/{company_id}/posts")
def company_posts(
    company_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, le=50),
    db: Database = Depends(get_db),
):
    from app.routers.social import _enrich_post
    docs = list(db.posts.find({"author_id": company_id, "author_type": "company"}).sort("created_at", -1).skip(skip).limit(limit))
    return [_enrich_post(db, d) for d in docs]
