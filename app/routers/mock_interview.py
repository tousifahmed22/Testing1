import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate
from app.core.mongo_utils import new_sub_id, serialize, to_object_id
from app.schemas.mock_interview import (
    AnswerResponse,
    MockInterviewReport,
    MockInterviewSessionOut,
    MockInterviewSummary,
    StartRequest,
    StartResponse,
)
from app.services import ai_service

router = APIRouter(prefix="/mock-interviews", tags=["mock-interviews"])

CATEGORY_KEYS = ["technical", "communication", "behavioral", "confidence", "eye_contact", "body_language", "professional_presence"]


def utcnow():
    return datetime.now(timezone.utc)


def _load_owned_session(db: Database, session_id: str, current_user: dict) -> dict:
    session = db.mock_interview_sessions.find_one({"_id": to_object_id(session_id)})
    if not session:
        raise HTTPException(status_code=404, detail="Mock interview not found")
    if session["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your mock interview")
    return session


def _normalize_report(report: dict) -> dict:
    scores = report.get("category_scores") or {}
    report["category_scores"] = {k: float(scores.get(k) or 0) for k in CATEGORY_KEYS}
    report["overall_score"] = float(report.get("overall_score") or 0)
    for key in ("strengths", "improvements", "coaching"):
        report[key] = list(report.get(key) or [])
    report["readiness"] = report.get("readiness") or "Needs More Practice"
    return report


@router.post("/start", response_model=StartResponse)
def start_interview(payload: StartRequest, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    application = db.applications.find_one({"_id": to_object_id(payload.application_id)})
    if not application or application["candidate_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Not your application")
    if application["status"] in ("rejected", "closed_ghosted"):
        raise HTTPException(status_code=400, detail="This application is closed — mock interviews are for active applications")

    job = db.jobs.find_one({"_id": to_object_id(application["job_id"])})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    candidate_profile = {
        "headline": current_user.get("headline"),
        "years_experience": current_user.get("years_experience"),
        "skills": current_user.get("skills") or [],
        "desired_role": current_user.get("desired_role"),
        "bio": current_user.get("bio"),
    }
    resume_text = application.get("resume_snapshot") or current_user.get("resume_text") or ""

    plan_result = ai_service.generate_mock_interview_plan(job, candidate_profile, resume_text)
    plan = plan_result["plan"]
    if not plan:
        raise HTTPException(status_code=500, detail="Could not generate interview questions")

    first = plan[0]
    now = utcnow()
    session = {
        "application_id": payload.application_id,
        "job_id": application["job_id"],
        "candidate_id": current_user["id"],
        "job_title": job.get("title") or "this role",
        "status": "in_progress",
        "experience_level": job.get("experience_level"),
        "target_count": plan_result["target_count"],
        "plan": plan,
        "current_index": 0,
        "pending_question": {**first, "is_follow_up": False},
        "follow_ups_asked": 0,
        "turns": [],
        "report": None,
        "created_at": now,
        "completed_at": None,
    }
    result = db.mock_interview_sessions.insert_one(session)

    return StartResponse(
        session_id=str(result.inserted_id),
        job_title=session["job_title"],
        question_id=first["id"],
        question=first["question"],
        category=first["category"],
        index=1,
        target_count=session["target_count"],
    )


@router.post("/{session_id}/answer", response_model=AnswerResponse)
async def submit_answer(
    session_id: str,
    question_id: str = Form(...),
    answer_seconds: float = Form(0),
    typed_answer: str = Form(""),
    cv_metrics: str = Form(""),
    audio: UploadFile | None = File(None),
    current_user: dict = Depends(require_candidate),
    db: Database = Depends(get_db),
):
    session = _load_owned_session(db, session_id, current_user)
    if session["status"] != "in_progress":
        raise HTTPException(status_code=400, detail="This mock interview is already complete")

    pending = session.get("pending_question")
    if not pending:
        raise HTTPException(status_code=400, detail="No active question — complete the interview")

    # Resolve the transcript: Whisper first, then the typed fallback.
    transcript = ""
    if audio is not None:
        audio_bytes = await audio.read()
        transcribed = ai_service.transcribe_audio(audio_bytes, audio.filename or "answer.webm")
        if transcribed:
            transcript = transcribed
    if not transcript:
        transcript = (typed_answer or "").strip()

    try:
        parsed_cv = json.loads(cv_metrics) if cv_metrics else {}
    except (ValueError, TypeError):
        parsed_cv = {}

    job = db.jobs.find_one({"_id": to_object_id(session["job_id"])}) or {}
    speech = ai_service.analyze_interview_answer(
        pending["question"], pending["category"], transcript, job, answer_seconds
    )

    turn = {
        "question_id": pending["id"],
        "question": pending["question"],
        "category": pending["category"],
        "is_follow_up": pending.get("is_follow_up", False),
        "transcript": transcript,
        "answer_seconds": answer_seconds,
        "speech_metrics": speech,
        "cv_metrics": parsed_cv,
        "at": utcnow(),
    }

    target_count = session["target_count"]
    current_index = session["current_index"]
    follow_ups_asked = session.get("follow_ups_asked", 0)

    # Dynamic follow-up (only off a base question, capped inside decide_follow_up).
    if not pending.get("is_follow_up"):
        fu = ai_service.decide_follow_up(pending["question"], transcript, follow_ups_asked)
        if fu.get("follow_up"):
            new_pending = {
                "id": new_sub_id(),
                "question": fu["follow_up"],
                "category": pending["category"],
                "is_follow_up": True,
            }
            db.mock_interview_sessions.update_one(
                {"_id": session["_id"]},
                {"$push": {"turns": turn}, "$set": {"pending_question": new_pending, "follow_ups_asked": follow_ups_asked + 1}},
            )
            return AnswerResponse(
                done=False, is_follow_up=True,
                question_id=new_pending["id"], question=new_pending["question"], category=new_pending["category"],
                index=current_index + 1, target_count=target_count,
            )

    # Advance to the next base question (or finish).
    next_index = current_index + 1
    plan = session["plan"]
    if next_index < len(plan):
        next_q = plan[next_index]
        new_pending = {**next_q, "is_follow_up": False}
        db.mock_interview_sessions.update_one(
            {"_id": session["_id"]},
            {"$push": {"turns": turn}, "$set": {"current_index": next_index, "pending_question": new_pending, "follow_ups_asked": 0}},
        )
        return AnswerResponse(
            done=False, is_follow_up=False,
            question_id=next_q["id"], question=next_q["question"], category=next_q["category"],
            index=next_index + 1, target_count=target_count,
        )

    db.mock_interview_sessions.update_one(
        {"_id": session["_id"]},
        {"$push": {"turns": turn}, "$set": {"current_index": next_index, "pending_question": None}},
    )
    return AnswerResponse(done=True, is_follow_up=False, index=target_count, target_count=target_count)


@router.post("/{session_id}/complete", response_model=MockInterviewReport)
def complete_interview(session_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    session = _load_owned_session(db, session_id, current_user)
    if session.get("report"):
        return MockInterviewReport(**_normalize_report(session["report"]))

    report = _normalize_report(ai_service.generate_interview_report(session))
    db.mock_interview_sessions.update_one(
        {"_id": session["_id"]},
        {"$set": {"report": report, "status": "completed", "completed_at": utcnow()}},
    )
    return MockInterviewReport(**report)


@router.get("/by-application/{application_id}", response_model=list[MockInterviewSummary])
def list_for_application(application_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    sessions = db.mock_interview_sessions.find(
        {"application_id": application_id, "candidate_id": current_user["id"]}
    ).sort("created_at", -1)
    out = []
    for s in sessions:
        report = s.get("report") or {}
        out.append(MockInterviewSummary(
            id=str(s["_id"]),
            application_id=s["application_id"],
            status=s["status"],
            target_count=s["target_count"],
            answered=len(s.get("turns") or []),
            overall_score=report.get("overall_score"),
            readiness=report.get("readiness"),
            created_at=s["created_at"],
            completed_at=s.get("completed_at"),
        ))
    return out


@router.get("/{session_id}", response_model=MockInterviewSessionOut)
def get_session(session_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    session = _load_owned_session(db, session_id, current_user)
    if session.get("report"):
        session["report"] = _normalize_report(session["report"])
    return MockInterviewSessionOut(**serialize(session))
