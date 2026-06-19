from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate, require_recruiter
from app.core.mongo_utils import serialize_many, to_object_id
from app.schemas.messaging import TalentPoolCreate, TalentPoolOut, TalentPoolRespond
from app.schemas.recruiter import AccountabilityScore, RankedApplicant, RecruiterAnalytics
from app.services.scoring import compute_accountability_score

router = APIRouter(prefix="/recruiters", tags=["recruiters"])


def utcnow():
    return datetime.now(timezone.utc)


def _ranked_applicants(db: Database, job_id: str, current_user: dict, limit: int | None) -> list[RankedApplicant]:
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    applications = list(db.applications.find({"job_id": job_id}))
    applications.sort(key=lambda a: a.get("match_score") or 0, reverse=True)
    if limit:
        applications = applications[:limit]

    candidate_ids = [to_object_id(a["candidate_id"]) for a in applications]
    candidates = {str(c["_id"]): c for c in db.users.find({"_id": {"$in": candidate_ids}})} if candidate_ids else {}

    results = []
    for a in applications:
        candidate = candidates.get(a["candidate_id"])
        if not candidate:
            continue
        results.append(RankedApplicant(
            application_id=str(a["_id"]),
            candidate_id=a["candidate_id"],
            candidate_name=candidate["full_name"],
            headline=candidate.get("headline"),
            score=a.get("match_score") or 0,
            explanation=a.get("match_explanation") or "No match data available",
            status=a["status"],
            candidate_no_show_count=candidate.get("no_show_count") or 0,
        ))

    # Mark applications as viewed by the recruiter
    if applications:
        db.applications.update_many(
            {"_id": {"$in": [a["_id"] for a in applications]}},
            {"$set": {"recruiter_last_viewed_at": utcnow()}},
        )

    return results


@router.get("/jobs/{job_id}/applicants", response_model=list[RankedApplicant])
def screen_applicants(job_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    """AI candidate screening: top 10 applicants ranked by match score with explanations."""
    return _ranked_applicants(db, job_id, current_user, limit=10)


@router.post("/jobs/{job_id}/bulk-screen", response_model=list[RankedApplicant])
def bulk_screen_applicants(job_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    """Bulk hiring tool: ranks every applicant for a job (no limit)."""
    return _ranked_applicants(db, job_id, current_user, limit=None)


@router.get("/accountability", response_model=AccountabilityScore)
def accountability_score(current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    recruiter = db.users.find_one({"_id": to_object_id(current_user["id"])})
    score, label = compute_accountability_score(recruiter)
    total_received = recruiter.get("total_applications_received") or 0
    response_rate = round((recruiter.get("responses_sent") or 0) / total_received, 2) if total_received else 0.0
    return AccountabilityScore(
        score=score,
        response_rate=response_rate,
        avg_response_hours=recruiter.get("avg_response_hours"),
        offer_accuracy_score=recruiter.get("offer_accuracy_score"),
        candidate_feedback_score=recruiter.get("candidate_feedback_score"),
        label=label,
    )


@router.get("/analytics", response_model=RecruiterAnalytics)
def recruiter_analytics(current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    recruiter = db.users.find_one({"_id": to_object_id(current_user["id"])})
    jobs = list(db.jobs.find({"recruiter_id": current_user["id"]}))
    job_ids = [str(j["_id"]) for j in jobs]

    open_jobs = sum(1 for j in jobs if j["status"] == "open")

    applications = list(db.applications.find({"job_id": {"$in": job_ids}})) if job_ids else []
    drop_off: dict[str, int] = {}
    for a in applications:
        drop_off[a["status"]] = drop_off.get(a["status"], 0) + 1

    decided = drop_off.get("hired", 0) + drop_off.get("rejected", 0)
    offer_acceptance_rate = round(drop_off.get("hired", 0) / decided, 2) if decided else None

    score, label = compute_accountability_score(recruiter)
    total_received = recruiter.get("total_applications_received") or 0
    response_rate = round((recruiter.get("responses_sent") or 0) / total_received, 2) if total_received else 0.0

    return RecruiterAnalytics(
        total_jobs_posted=len(jobs),
        open_jobs=open_jobs,
        total_applicants=len(applications),
        avg_time_to_first_response_hours=recruiter.get("avg_response_hours"),
        offer_acceptance_rate=offer_acceptance_rate,
        drop_off_by_stage=drop_off,
        accountability=AccountabilityScore(
            score=score,
            response_rate=response_rate,
            avg_response_hours=recruiter.get("avg_response_hours"),
            offer_accuracy_score=recruiter.get("offer_accuracy_score"),
            candidate_feedback_score=recruiter.get("candidate_feedback_score"),
            label=label,
        ),
    )


# ---------------------------------------------------------------------------
# Talent pool / pipeline builder (opt-in)
# ---------------------------------------------------------------------------

@router.post("/talent-pool", response_model=TalentPoolOut)
def add_to_talent_pool(payload: TalentPoolCreate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    candidate = db.users.find_one({"_id": to_object_id(payload.candidate_id), "role": "candidate"})
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    existing = db.talent_pool_entries.find_one({"recruiter_id": current_user["id"], "candidate_id": payload.candidate_id})
    if existing:
        raise HTTPException(status_code=400, detail="Candidate already in your talent pool")

    entry = {
        "recruiter_id": current_user["id"],
        "candidate_id": payload.candidate_id,
        "note": payload.note,
        "candidate_opt_in": "pending",
        "created_at": utcnow(),
    }
    result = db.talent_pool_entries.insert_one(entry)
    entry["id"] = str(result.inserted_id)
    return entry


@router.get("/talent-pool", response_model=list[TalentPoolOut])
def list_talent_pool(current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    entries = list(db.talent_pool_entries.find({"recruiter_id": current_user["id"]}))
    return serialize_many(entries)


@router.get("/talent-pool/invitations", response_model=list[TalentPoolOut])
def talent_pool_invitations(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    entries = list(db.talent_pool_entries.find({"candidate_id": current_user["id"]}))
    return serialize_many(entries)


@router.put("/talent-pool/{entry_id}/respond", response_model=TalentPoolOut)
def respond_to_talent_pool(entry_id: str, payload: TalentPoolRespond, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    entry = db.talent_pool_entries.find_one({"_id": to_object_id(entry_id)})
    if not entry or entry["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=404, detail="Invitation not found")

    new_status = "accepted" if payload.accept else "declined"
    db.talent_pool_entries.update_one({"_id": entry["_id"]}, {"$set": {"candidate_opt_in": new_status}})
    entry = db.talent_pool_entries.find_one({"_id": entry["_id"]})
    entry["id"] = str(entry.pop("_id"))
    return entry
