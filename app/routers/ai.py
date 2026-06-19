from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import require_candidate
from app.core.mongo_utils import serialize, to_object_id
from app.schemas.ai import (
    CareerPathResult,
    InterviewPrepResult,
    MarketReportResult,
    MatchScoreResult,
    MockAnswerFeedback,
    MockAnswerRequest,
    RecommendedJob,
    SalaryBenchmarkRequest,
    SalaryBenchmarkResult,
)
from app.services import ai_service

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/match-score/{job_id}", response_model=MatchScoreResult)
def get_match_score(job_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    company = db.companies.find_one({"_id": to_object_id(job["company_id"])})
    company_name = company["name"] if company else None

    result = ai_service.match_score(current_user, serialize(job), company_name)
    return MatchScoreResult(**result)


@router.get("/career-path", response_model=CareerPathResult)
def get_career_path(current_user: dict = Depends(require_candidate)):
    profile = {
        "headline": current_user.get("headline"),
        "skills": current_user.get("skills") or [],
        "years_experience": current_user.get("years_experience") or 0,
        "desired_role": current_user.get("desired_role"),
        "bio": current_user.get("bio"),
    }
    result = ai_service.career_path(profile)
    return CareerPathResult(**result)


@router.get("/interview-prep/{job_id}", response_model=InterviewPrepResult)
def get_interview_prep(job_id: str, current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    job = db.jobs.find_one({"_id": to_object_id(job_id)})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    application = db.applications.find_one({"job_id": job_id, "candidate_id": current_user["id"]})
    if not application:
        raise HTTPException(status_code=403, detail="Apply to this job to unlock interview prep")
    if application["status"] not in ("shortlisted", "hired"):
        raise HTTPException(status_code=403, detail="Interview prep unlocks once you are shortlisted")

    company = db.companies.find_one({"_id": to_object_id(job["company_id"])})
    company_name = company["name"] if company else "the company"

    result = ai_service.generate_interview_questions(company_name, job["title"], job["description"])
    return InterviewPrepResult(**result)


@router.post("/mock-interview-feedback", response_model=MockAnswerFeedback)
def mock_interview_feedback(payload: MockAnswerRequest, current_user: dict = Depends(require_candidate)):
    result = ai_service.mock_interview_feedback(payload.question, payload.answer)
    return MockAnswerFeedback(**result)


@router.post("/salary-benchmark", response_model=SalaryBenchmarkResult)
def get_salary_benchmark(payload: SalaryBenchmarkRequest):
    result = ai_service.salary_benchmark(payload.role, payload.location, payload.years_experience)
    return SalaryBenchmarkResult(**result)


@router.get("/market-report", response_model=MarketReportResult)
def get_market_report(role: str | None = None):
    result = ai_service.market_report(role)
    return MarketReportResult(**result)


@router.get("/recommended-jobs", response_model=list[RecommendedJob])
def recommended_jobs(current_user: dict = Depends(require_candidate), db: Database = Depends(get_db)):
    """Job alert intelligence: ranks open jobs using the candidate's click/apply/ignore history."""

    events = list(db.job_events.find({"candidate_id": current_user["id"]}))
    weight = {"apply": 3, "click": 2, "view": 1, "ignore": -2}

    job_weights: Counter = Counter()
    for e in events:
        job_weights[e["job_id"]] += weight.get(e["event_type"], 0)

    # Build a profile of skills the candidate engages with positively.
    engaged_job_ids = [jid for jid, w in job_weights.items() if w > 0]
    liked_skills: Counter = Counter()
    if engaged_job_ids:
        for j in db.jobs.find({"_id": {"$in": [to_object_id(jid) for jid in engaged_job_ids]}}):
            for s in (j.get("required_skills") or []) + (j.get("preferred_skills") or []):
                liked_skills[s.lower()] += job_weights[str(j["_id"])]

    candidate_skills = {s.lower() for s in (current_user.get("skills") or [])}
    seen_job_ids = {e["job_id"] for e in events}

    open_jobs = list(db.jobs.find({"status": "open"}))
    company_ids = {j["company_id"] for j in open_jobs}
    companies = {
        str(c["_id"]): c["name"]
        for c in db.companies.find({"_id": {"$in": [to_object_id(cid) for cid in company_ids]}})
    } if company_ids else {}

    scored = []
    for j in open_jobs:
        jid = str(j["_id"])
        if jid in seen_job_ids:
            continue

        skills = [s.lower() for s in (j.get("required_skills") or []) + (j.get("preferred_skills") or [])]
        skill_overlap = len(candidate_skills & set(skills))
        behavior_score = sum(liked_skills.get(s, 0) for s in skills)

        score = skill_overlap * 10 + behavior_score
        if score <= 0:
            continue

        reasons = []
        if skill_overlap:
            reasons.append(f"matches {skill_overlap} of your skills")
        if behavior_score > 0:
            reasons.append("similar to jobs you've engaged with")

        scored.append(RecommendedJob(
            job_id=jid,
            title=j["title"],
            company_name=companies.get(j["company_id"]),
            reason="This job " + " and ".join(reasons) + ".",
            score=round(score, 1),
        ))

    scored.sort(key=lambda r: r.score, reverse=True)
    return scored[:10]
