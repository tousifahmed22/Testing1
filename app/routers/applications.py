from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.constants import REJECTION_REASON_LABELS, REJECTION_REASONS, VALID_STATUSES
from app.core.database import get_db
from app.core.deps import require_candidate, require_recruiter
from app.core.mongo_utils import serialize, serialize_many, to_object_id
from app.schemas.application import ApplicationAnalytics, ApplicationCreate, ApplicationOut, StatusUpdate
from app.services import ai_service

router = APIRouter(prefix="/applications", tags=["applications"])


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _refresh_application(db: Database, app: dict) -> dict:
    """Recomputes overdue-update and offer-ghosting flags for an application and persists changes."""

    now = utcnow()
    updates = {}

    due_by = app.get("peer_offer_update_due_by")
    app["overdue_update"] = bool(
        due_by and app["status"] in ("under_review", "shortlisted") and now > _aware(due_by)
    )

    if app["status"] == "offer_extended":
        offer = db.offer_records.find_one({"application_id": str(app["_id"])})
        if offer and offer.get("reference_check_started_at") and not offer.get("written_offer_at"):
            if now - _aware(offer["reference_check_started_at"]) > timedelta(days=7):
                feedback = (
                    "The company did not send a written offer or formally close this process within 7 days "
                    "of starting reference checks."
                )
                app["status"] = "closed_ghosted"
                app["rejection_feedback_for_candidate"] = feedback
                updates["status"] = "closed_ghosted"
                updates["rejection_feedback_for_candidate"] = feedback
                updates["last_status_change_at"] = now

                job = db.jobs.find_one({"_id": to_object_id(app["job_id"])})
                if job:
                    db.companies.update_one({"_id": to_object_id(job["company_id"])}, {"$inc": {"ghosting_strikes": 1}})

    if updates:
        db.applications.update_one({"_id": app["_id"]}, {"$set": updates})

    return app


@router.post("", response_model=ApplicationOut)
def apply_to_job(payload: ApplicationCreate, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(payload.job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.get("status") != "open":
        raise HTTPException(status_code=400, detail="This job is no longer accepting applications")

    existing = db.applications.find_one({"job_id": payload.job_id, "candidate_id": current_user["id"]})
    if existing:
        raise HTTPException(status_code=400, detail="You already applied to this job")

    micro_screen_questions = job.get("micro_screen_questions") or []
    if len(payload.micro_screen_answers) != len(micro_screen_questions):
        raise HTTPException(status_code=400, detail="You must answer all of this job's micro-screen questions")

    if job.get("skill_test_enabled") and not payload.skill_test_answers:
        raise HTTPException(status_code=400, detail="This job requires answering the skill verification test")

    company = db.companies.find_one({"_id": to_object_id(job["company_id"])})
    company_name = company["name"] if company else None

    match = ai_service.match_score(current_user, serialize(job), company_name)

    skill_test_score = None
    if payload.skill_test_answers:
        score_result = ai_service.score_skill_test(job.get("skill_test_questions") or [], payload.skill_test_answers)
        skill_test_score = score_result.get("score")

    ats_result = ai_service.detect_ats_stuffing(current_user.get("resume_text") or "")
    ats_flag = bool(ats_result.get("flagged"))

    now = utcnow()
    status_history = [{"status": "applied", "at": now, "note": None}]
    status = "applied"
    rejection_reason = None
    rejection_feedback_for_candidate = None

    if ats_flag:
        status = "rejected"
        rejection_reason = "ats_filtered"
        rejection_feedback_for_candidate = REJECTION_REASON_LABELS["ats_filtered"]
        status_history.append({"status": "rejected", "at": now, "note": ats_result.get("reason")})

    application = {
        "job_id": payload.job_id,
        "candidate_id": current_user["id"],
        "status": status,
        "status_history": status_history,
        "match_score": match.get("score"),
        "match_explanation": match.get("explanation"),
        "rejection_reason": rejection_reason,
        "rejection_feedback_for_candidate": rejection_feedback_for_candidate,
        "resume_snapshot": current_user.get("resume_text"),
        "applied_at": now,
        "last_status_change_at": now,
        "recruiter_last_viewed_at": None,
        "micro_screen_answers": payload.micro_screen_answers,
        "referral": payload.referral,
        "skill_test_score": skill_test_score,
        "ats_flag": ats_flag,
        "no_show": False,
        "location_change_notice": None,
    }
    result = db.applications.insert_one(application)
    application["_id"] = result.inserted_id

    db.job_events.insert_one({
        "candidate_id": current_user["id"],
        "job_id": payload.job_id,
        "event_type": "apply",
        "created_at": now,
    })
    db.users.update_one({"_id": to_object_id(job["recruiter_id"])}, {"$inc": {"total_applications_received": 1}})

    if ats_flag:
        new_count = (current_user.get("ats_flag_count") or 0) + 1
        user_updates = {"ats_flag_count": new_count}
        if new_count >= 3:
            user_updates["suspended"] = True
        db.users.update_one({"_id": to_object_id(current_user["id"])}, {"$set": user_updates})

    return serialize(application)


@router.get("/me", response_model=list[ApplicationOut])
def my_applications(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    apps = list(db.applications.find({"candidate_id": current_user["id"]}).sort("applied_at", -1))
    apps = [_refresh_application(db, a) for a in apps]
    return serialize_many(apps)


@router.get("/me/analytics", response_model=ApplicationAnalytics)
def my_application_analytics(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    apps = list(db.applications.find({"candidate_id": current_user["id"]}))
    total = len(apps)
    by_status: dict[str, int] = {}
    response_times = []
    for a in apps:
        by_status[a["status"]] = by_status.get(a["status"], 0) + 1
        if a["status"] != "applied":
            applied_at = _aware(a["applied_at"])
            changed_at = _aware(a["last_status_change_at"])
            response_times.append((changed_at - applied_at).total_seconds() / 3600)

    responded = total - by_status.get("applied", 0)
    response_rate = round(responded / total, 2) if total else 0.0
    avg_response = round(sum(response_times) / len(response_times), 1) if response_times else None

    drop_off_stage = None
    if by_status:
        non_terminal = {k: v for k, v in by_status.items() if k not in ("hired", "rejected", "closed_ghosted")}
        if non_terminal:
            drop_off_stage = max(non_terminal, key=non_terminal.get)

    suggestions = []
    if total == 0:
        suggestions.append("Start applying to jobs that match your skills to build your application history.")
    else:
        if by_status.get("applied", 0) / total > 0.5:
            suggestions.append("Many applications are stuck at 'applied' - try the AI resume optimizer to improve your match score.")
        if by_status.get("rejected", 0) / total > 0.5:
            suggestions.append("A high rejection rate may mean targeting roles slightly above your current experience level - consider roles with lower minimum experience.")
        if not suggestions:
            suggestions.append("Your application pipeline looks healthy - keep applying consistently.")

    return ApplicationAnalytics(
        total_applications=total,
        by_status=by_status,
        response_rate=response_rate,
        avg_response_time_hours=avg_response,
        drop_off_stage=drop_off_stage,
        suggestions=suggestions,
    )


@router.put("/{application_id}/status", response_model=ApplicationOut)
def update_status(application_id: str, payload: StatusUpdate, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    if payload.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {VALID_STATUSES}")

    application = db.applications.find_one({"_id": to_object_id(application_id)})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")

    if payload.status == "rejected":
        if not payload.rejection_reason or payload.rejection_reason not in REJECTION_REASONS:
            raise HTTPException(status_code=400, detail=f"rejection_reason is required and must be one of {REJECTION_REASONS}")

    now = utcnow()
    history_entry = {"status": payload.status, "at": now, "note": payload.note}

    updates = {
        "status": payload.status,
        "last_status_change_at": now,
        "recruiter_last_viewed_at": now,
    }

    if payload.status == "rejected":
        updates["rejection_reason"] = payload.rejection_reason
        label = REJECTION_REASON_LABELS.get(payload.rejection_reason)
        updates["rejection_feedback_for_candidate"] = label if label else ai_service.soften_feedback(payload.note or payload.rejection_reason)

    db.applications.update_one(
        {"_id": application["_id"]},
        {"$set": updates, "$push": {"status_history": history_entry}},
    )

    if payload.status == "offer_extended":
        # Other finalists for the same role must be updated within 5 days, or the platform flags it.
        db.applications.update_many(
            {
                "job_id": application["job_id"],
                "status": {"$in": ["under_review", "shortlisted"]},
                "_id": {"$ne": application["_id"]},
            },
            {"$set": {"peer_offer_update_due_by": now + timedelta(days=5)}},
        )

    if payload.status == "hired" and not job.get("filled_internally"):
        db.companies.update_one({"_id": to_object_id(job["company_id"])}, {"$inc": {"external_hire_count": 1}})

    # Recruiter accountability: track first response time + response count
    first_response = application["status"] == "applied" and payload.status != "applied"
    if first_response:
        applied_at = _aware(application["applied_at"])
        response_hours = (now - applied_at).total_seconds() / 3600
        recruiter = db.users.find_one({"_id": to_object_id(current_user["id"])})
        prev_responses = recruiter.get("responses_sent") or 0
        prev_avg = recruiter.get("avg_response_hours")
        new_avg = response_hours if prev_avg is None else (prev_avg * prev_responses + response_hours) / (prev_responses + 1)
        db.users.update_one(
            {"_id": to_object_id(current_user["id"])},
            {"$inc": {"responses_sent": 1}, "$set": {"avg_response_hours": round(new_avg, 1)}},
        )

    application = db.applications.find_one({"_id": application["_id"]})
    return serialize(application)


@router.get("/job/{job_id}", response_model=list[ApplicationOut])
def applications_for_job(job_id: str, current_user: dict = Depends(require_recruiter), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job or job["recruiter_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your job listing")
    apps = list(db.applications.find({"job_id": job_id}).sort("applied_at", -1))
    apps = [_refresh_application(db, a) for a in apps]
    return serialize_many(apps)
