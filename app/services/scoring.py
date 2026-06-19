"""Heuristic scoring helpers: ghost-job detection and recruiter accountability.

Inputs are plain dicts (MongoDB documents).
"""

from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_ghost_score(job: dict, recruiter: dict | None) -> tuple[float, str, str]:
    """Returns (score 0-100 where higher = more likely ghost, status label, reason)."""

    score = 0.0
    reasons = []

    created_at = job.get("created_at")
    if created_at:
        age_days = (utcnow() - _aware(created_at)).days
        if age_days > 21:
            score += 35
            reasons.append(f"Listing is {age_days} days old without a refresh")
        elif age_days > 10:
            score += 15
            reasons.append(f"Listing is {age_days} days old")

    last_refreshed_at = job.get("last_refreshed_at")
    if last_refreshed_at:
        since_refresh = (utcnow() - _aware(last_refreshed_at)).days
        if since_refresh > 21:
            score += 20
            reasons.append(f"Not refreshed for {since_refresh} days")

    if recruiter is not None:
        last_active_at = recruiter.get("last_active_at")
        if last_active_at:
            inactive_days = (utcnow() - _aware(last_active_at)).days
            if inactive_days > 14:
                score += 25
                reasons.append(f"Recruiter inactive for {inactive_days} days")
            elif inactive_days > 7:
                score += 10
                reasons.append(f"Recruiter inactive for {inactive_days} days")

        total_received = recruiter.get("total_applications_received") or 0
        if total_received > 0:
            response_rate = (recruiter.get("responses_sent") or 0) / total_received
            if response_rate < 0.1:
                score += 20
                reasons.append("Recruiter responds to under 10% of applicants")
        elif (recruiter.get("jobs_posted_count") or 0) > 1:
            score += 5

    score = min(score, 100)

    if score >= 50:
        status = "possibly_ghost"
    elif score >= 20:
        status = "likely_stale"
    else:
        status = "actively_hiring"

    reason = "; ".join(reasons) if reasons else "Listing is recent and recruiter is active"
    return score, status, reason


def _time_to_first_response_hours(application: dict) -> float | None:
    history = application.get("status_history") or []
    if len(history) < 2:
        return None
    applied_at = _aware(application["applied_at"])
    first_change_at = _aware(history[1]["at"])
    return (first_change_at - applied_at).total_seconds() / 3600


def compute_company_trust(db, company: dict) -> dict:
    """Returns a dict of trust/accountability signals for a company, computed from
    related collections (jd_accuracy_surveys, applications, offer_records)."""

    company_id = str(company["_id"])

    surveys = list(db.jd_accuracy_surveys.find({"company_id": company_id}))
    jd_accuracy_avg = round(sum(s["accuracy_rating"] for s in surveys) / len(surveys), 2) if surveys else None

    job_ids = [str(j["_id"]) for j in db.jobs.find({"company_id": company_id}, {"_id": 1})]

    referral_bias_flag = False
    if job_ids:
        referred_times = [
            t for a in db.applications.find({"job_id": {"$in": job_ids}, "referral": True})
            if (t := _time_to_first_response_hours(a)) is not None
        ]
        non_referred_times = [
            t for a in db.applications.find({"job_id": {"$in": job_ids}, "referral": False})
            if (t := _time_to_first_response_hours(a)) is not None
        ]
        if len(referred_times) >= 3 and len(non_referred_times) >= 3:
            avg_referred = sum(referred_times) / len(referred_times)
            avg_non_referred = sum(non_referred_times) / len(non_referred_times)
            if avg_non_referred > 0 and avg_referred <= avg_non_referred / 3:
                referral_bias_flag = True

    salary_lowballing_flag = False
    offer_records = list(db.offer_records.find({"company_id": company_id}))
    ratios = []
    for o in offer_records:
        salary_range = o["posted_salary_max"] - o["posted_salary_min"]
        if salary_range > 0:
            ratios.append((o["offered_salary"] - o["posted_salary_min"]) / salary_range)
    if len(ratios) >= 3 and (sum(ratios) / len(ratios)) < 0.25:
        salary_lowballing_flag = True

    internal = company.get("internal_hire_count") or 0
    external = company.get("external_hire_count") or 0
    frequently_internal_flag = (internal + external) >= 3 and internal / (internal + external) > 0.5

    return {
        "jd_accuracy_avg": jd_accuracy_avg,
        "referral_bias_flag": referral_bias_flag,
        "salary_lowballing_flag": salary_lowballing_flag,
        "frequently_internal_flag": frequently_internal_flag,
        "ghosting_strikes": company.get("ghosting_strikes") or 0,
        "evergreen_flag_count": company.get("evergreen_flag_count") or 0,
    }


def compute_accountability_score(recruiter: dict) -> tuple[float, str]:
    """Returns (score 0-100, label)."""

    response_rate = 0.0
    total_received = recruiter.get("total_applications_received") or 0
    if total_received > 0:
        response_rate = min((recruiter.get("responses_sent") or 0) / total_received, 1.0)

    score = response_rate * 50

    avg_response_hours = recruiter.get("avg_response_hours")
    if avg_response_hours is not None:
        if avg_response_hours <= 24:
            score += 25
        elif avg_response_hours <= 72:
            score += 15
        elif avg_response_hours <= 168:
            score += 5
    else:
        score += 10  # neutral default when no data yet

    offer_accuracy_score = recruiter.get("offer_accuracy_score")
    if offer_accuracy_score is not None:
        score += offer_accuracy_score * 0.15
    else:
        score += 7.5

    candidate_feedback_score = recruiter.get("candidate_feedback_score")
    if candidate_feedback_score is not None:
        score += candidate_feedback_score * 0.1
    else:
        score += 5

    score = round(min(score, 100), 1)

    if score >= 80:
        label = "Excellent"
    elif score >= 60:
        label = "Good"
    elif score >= 40:
        label = "Fair"
    else:
        label = "Needs Improvement"

    return score, label
