"""Single shared wrapper around the OpenAI API for every AI-powered feature.

Every function degrades gracefully to a deterministic heuristic result when
OPENAI_API_KEY is not configured (or the call fails), so the rest of the app
remains fully usable without billing an API key.
"""

import json
import re

from openai import OpenAI

from app.core.config import settings
from app.core.constants import JOB_CATEGORIES
from app.core.mongo_utils import new_sub_id
from app.services import interview_metrics, market_data
from app.services.matching import heuristic_match

_client: OpenAI | None = None


def _get_client() -> OpenAI | None:
    global _client
    if not settings.OPENAI_API_KEY:
        return None
    if _client is None:
        _client = OpenAI(api_key=settings.OPENAI_API_KEY)
    return _client


def _chat_json(system_prompt: str, user_prompt: str) -> dict | None:
    client = _get_client()
    if client is None:
        return None
    try:
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )
        content = response.choices[0].message.content
        return json.loads(content)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Resume optimization
# ---------------------------------------------------------------------------

def optimize_resume(resume_text: str, job_description: str) -> dict:
    result = _chat_json(
        "You are an expert resume coach. Compare the resume to the job description. "
        "Respond with JSON: {\"missing_keywords\": [...], \"suggestions\": [...], \"optimized_resume\": \"...\"}. "
        "optimized_resume should be a rewritten version of the resume tailored to the job, keeping it truthful "
        "and based only on information present in the original resume.",
        f"RESUME:\n{resume_text}\n\nJOB DESCRIPTION:\n{job_description}",
    )
    if result and all(k in result for k in ("missing_keywords", "suggestions", "optimized_resume")):
        return result

    # Heuristic fallback: find job-description keywords missing from the resume.
    jd_words = set(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{2,}", job_description.lower()))
    resume_words = set(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{2,}", resume_text.lower()))
    stopwords = {"the", "and", "for", "with", "you", "are", "our", "will", "this", "that", "from", "have", "your"}
    missing = sorted((jd_words - resume_words) - stopwords)[:10]
    return {
        "missing_keywords": missing,
        "suggestions": [
            "Mirror the exact terminology used in the job description where truthful.",
            f"Consider adding context around: {', '.join(missing[:5])}." if missing else "Resume already covers most key terms.",
        ],
        "optimized_resume": resume_text,
    }


# ---------------------------------------------------------------------------
# Match score with explanation
# ---------------------------------------------------------------------------

def match_score(user: dict, job: dict, company_name: str | None = None) -> dict:
    h_score, h_matched, h_missing, h_explanation = heuristic_match(user, job)

    result = _chat_json(
        "You are a hiring-match assistant. Given a candidate profile and a job, return JSON: "
        "{\"score\": number 0-100, \"matched_skills\": [...], \"missing_skills\": [...], \"explanation\": \"plain-English, 2-3 sentences, "
        "speaking directly to the candidate, e.g. 'You match on X, Y. You're missing Z which is preferred.'\"}",
        json.dumps({
            "candidate": {
                "skills": user.get("skills") or [],
                "years_experience": user.get("years_experience") or 0,
                "remote_preference": user.get("remote_preference"),
                "desired_role": user.get("desired_role"),
                "bio": user.get("bio"),
            },
            "job": {
                "title": job.get("title"),
                "company": company_name,
                "required_skills": job.get("required_skills") or [],
                "preferred_skills": job.get("preferred_skills") or [],
                "min_experience_years": job.get("min_experience_years"),
                "remote": job.get("remote"),
                "description": (job.get("description") or "")[:1500],
            },
            "heuristic_score": h_score,
        }),
    )
    if result and all(k in result for k in ("score", "matched_skills", "missing_skills", "explanation")):
        return result

    return {
        "score": h_score,
        "matched_skills": h_matched,
        "missing_skills": h_missing,
        "explanation": h_explanation,
    }


# ---------------------------------------------------------------------------
# Bias detection (job descriptions)
# ---------------------------------------------------------------------------

BIASED_TERMS = {
    "rockstar": "skilled professional",
    "ninja": "experienced specialist",
    "guru": "expert",
    "young": "motivated",
    "energetic": "motivated",
    "he": "they",
    "his": "their",
    "manpower": "workforce",
    "chairman": "chair",
    "salesman": "salesperson",
}


def detect_bias(description: str) -> dict:
    result = _chat_json(
        "You review job descriptions for unconsciously exclusionary language (gendered terms, "
        "ageist language, unnecessarily high credential requirements, etc). Respond with JSON: "
        "{\"flags\": [{\"term\": \"...\", \"reason\": \"...\", \"suggestion\": \"...\"}], \"neutral_rewrite\": \"...\"}. "
        "If nothing is found, flags should be an empty list and neutral_rewrite can equal the original text.",
        description,
    )
    if result and "flags" in result:
        return result

    flags = []
    lowered = description.lower()
    for term, suggestion in BIASED_TERMS.items():
        if re.search(rf"\b{re.escape(term)}\b", lowered):
            flags.append({"term": term, "reason": "May read as gendered or exclusionary language", "suggestion": suggestion})

    rewrite = description
    for term, suggestion in BIASED_TERMS.items():
        rewrite = re.sub(rf"\b{re.escape(term)}\b", suggestion, rewrite, flags=re.IGNORECASE)

    return {"flags": flags, "neutral_rewrite": rewrite}


# ---------------------------------------------------------------------------
# Fraud detection (scam job postings)
# ---------------------------------------------------------------------------

FRAUD_PATTERNS = [
    (r"\bwire transfer\b", "Requests wire transfer"),
    (r"\bbank (account|details)\b", "Requests bank account details"),
    (r"\bregistration fee\b", "Requests an upfront registration fee"),
    (r"\bpay (a )?fee\b", "Requests payment from the candidate"),
    (r"\bsocial security number\b|\bssn\b", "Requests SSN early in the process"),
    (r"\bwork from home.*\$\d{4,}/week\b", "Unrealistic pay-for-minimal-work claim"),
    (r"\bno experience.*\$\d{3,}/(day|hour)\b", "Unrealistic pay for no experience"),
    (r"\btelegram\b|\bwhatsapp only\b", "Pushes communication off-platform to messaging apps"),
]


def fraud_scan(description: str, salary_min: int, salary_max: int) -> dict:
    result = _chat_json(
        "You are a fraud-detection assistant for job listings. Look for scam indicators: requests for money, "
        "bank details, unrealistic salaries, off-platform communication pressure, etc. Respond with JSON: "
        "{\"flags\": [\"...\"], \"score\": number 0-100, \"likely_scam\": boolean}.",
        json.dumps({"description": description, "salary_min": salary_min, "salary_max": salary_max}),
    )
    if result and all(k in result for k in ("flags", "score", "likely_scam")):
        return result

    flags = []
    lowered = description.lower()
    for pattern, label in FRAUD_PATTERNS:
        if re.search(pattern, lowered):
            flags.append(label)

    if salary_max > 0 and salary_min > 0 and salary_max > salary_min * 5:
        flags.append("Unusually wide salary range")

    score = min(len(flags) * 30, 100)
    return {"flags": flags, "score": score, "likely_scam": score >= 60}


# ---------------------------------------------------------------------------
# Interview prep
# ---------------------------------------------------------------------------

def generate_interview_questions(company_name: str, role: str, description: str) -> dict:
    result = _chat_json(
        "Generate likely interview questions for the given company and role, based on the job description. "
        "Respond with JSON: {\"questions\": [{\"question\": \"...\", \"category\": \"technical|behavioral|company-specific\"}]}. "
        "Return 6 questions, mixing categories.",
        json.dumps({"company": company_name, "role": role, "description": description[:1500]}),
    )
    if result and "questions" in result:
        return result

    return {
        "questions": [
            {"question": f"Walk me through your experience relevant to {role}.", "category": "behavioral"},
            {"question": "Describe a challenging project and how you solved it.", "category": "behavioral"},
            {"question": f"How would you approach the core responsibilities of a {role}?", "category": "technical"},
            {"question": f"Why do you want to work at {company_name}?", "category": "company-specific"},
            {"question": "Tell me about a time you disagreed with a teammate and how you resolved it.", "category": "behavioral"},
            {"question": "What are your salary expectations and availability?", "category": "company-specific"},
        ]
    }


def mock_interview_feedback(question: str, answer: str) -> dict:
    result = _chat_json(
        "You are an interview coach. Score the candidate's answer to the interview question from 0-100 and give "
        "constructive feedback plus an improved version of the answer. Respond with JSON: "
        "{\"score\": number, \"feedback\": \"...\", \"improved_answer\": \"...\"}.",
        json.dumps({"question": question, "answer": answer}),
    )
    if result and all(k in result for k in ("score", "feedback", "improved_answer")):
        return result

    length_score = min(len(answer.split()) / 80 * 100, 100)
    return {
        "score": round(length_score, 1),
        "feedback": "Add specific examples (situation, action, result) and quantify your impact where possible.",
        "improved_answer": answer,
    }


# ---------------------------------------------------------------------------
# Career path
# ---------------------------------------------------------------------------

def career_path(profile: dict) -> dict:
    result = _chat_json(
        "Given a candidate's profile, suggest a realistic career path. Respond with JSON: "
        "{\"current_level\": \"...\", \"next_roles\": [...], \"skills_to_develop\": [...], \"narrative\": \"2-3 sentence summary\"}.",
        json.dumps(profile),
    )
    if result and all(k in result for k in ("current_level", "next_roles", "skills_to_develop", "narrative")):
        return result

    years = profile.get("years_experience", 0) or 0
    level = "Entry-level" if years < 2 else "Mid-level" if years < 5 else "Senior"
    return {
        "current_level": level,
        "next_roles": ["Senior " + (profile.get("desired_role") or "Specialist"), "Team Lead"],
        "skills_to_develop": ["Leadership", "System design", "Stakeholder communication"],
        "narrative": f"Based on {years} years of experience, focus on deepening core skills and taking ownership of larger projects to progress toward senior and lead roles.",
    }


# ---------------------------------------------------------------------------
# Explainable rejections
# ---------------------------------------------------------------------------

def soften_feedback(rejection_reason: str) -> str:
    result = _chat_json(
        "Rewrite this internal recruiter rejection note into a brief, respectful, anonymized message a candidate "
        "can receive. Do not reveal other candidates or internal-only details. Respond with JSON: {\"message\": \"...\"}.",
        rejection_reason,
    )
    if result and "message" in result:
        return result["message"]

    return f"Thanks for applying. Feedback from the hiring team: {rejection_reason}"


# ---------------------------------------------------------------------------
# Spam shield: outreach classification
# ---------------------------------------------------------------------------

SPAM_KEYWORDS = ["mlm", "pyramid", "investment opportunity", "insurance agent", "crypto", "work from home kit", "earn $$$"]


def classify_outreach(message: str) -> dict:
    result = _chat_json(
        "Classify whether this recruiter-to-candidate message is spam (MLM, insurance pitches, irrelevant outreach, "
        "scams). Respond with JSON: {\"is_spam\": boolean, \"reason\": \"...\"}.",
        message,
    )
    if result and "is_spam" in result:
        return result

    lowered = message.lower()
    hits = [kw for kw in SPAM_KEYWORDS if kw in lowered]
    return {"is_spam": bool(hits), "reason": f"Matched spam indicators: {', '.join(hits)}" if hits else "No spam indicators found"}


# ---------------------------------------------------------------------------
# Ghost job plain-English tag (refines the heuristic reason)
# ---------------------------------------------------------------------------

def explain_ghost_status(status: str, heuristic_reason: str) -> str:
    result = _chat_json(
        "Rewrite this internal heuristic reasoning about a job listing's hiring activity into one short, "
        "candidate-friendly sentence. Respond with JSON: {\"reason\": \"...\"}.",
        json.dumps({"status": status, "heuristic_reason": heuristic_reason}),
    )
    if result and "reason" in result:
        return result["reason"]
    return heuristic_reason


# ---------------------------------------------------------------------------
# Salary benchmark + market report (delegated to seeded data)
# ---------------------------------------------------------------------------

def salary_benchmark(role: str, location: str, years_experience: float) -> dict:
    return market_data.salary_benchmark(role, location, years_experience)


def market_report(role_focus: str | None = None) -> dict:
    return {
        "trending_skills": market_data.TRENDING_SKILLS,
        "most_competitive_roles": market_data.MOST_COMPETITIVE_ROLES,
        "salary_trends": [
            {"role": role, "median_salary": market_data.find_base_salary(role)}
            for role in list(market_data.BASE_SALARIES.keys())[:8]
        ],
        "generated_for": role_focus or "general market",
    }


# ---------------------------------------------------------------------------
# Posting honesty: experience-level mismatch, category suggestion
# ---------------------------------------------------------------------------

ENTRY_LANGUAGE = re.compile(r"\b(entry[ -]level|no experience required|junior|fresh graduate|graduate role)\b", re.IGNORECASE)
SENIOR_LANGUAGE = re.compile(r"\b(senior|lead|principal|staff|expert|veteran)\b", re.IGNORECASE)


def check_experience_mismatch(description: str, experience_level: str, min_experience_years: float) -> dict:
    result = _chat_json(
        "You check job postings for inconsistencies between the stated experience level/years required and "
        "the language used in the description (e.g. description says 'entry level' but requires 5+ years, "
        "or says 'senior' role with 0-1 years required). Respond with JSON: "
        "{\"mismatch\": boolean, \"reason\": \"...\"}. If consistent, mismatch is false.",
        json.dumps({
            "description": description[:2000],
            "experience_level": experience_level,
            "min_experience_years": min_experience_years,
        }),
    )
    if result and "mismatch" in result:
        return result

    has_entry_language = bool(ENTRY_LANGUAGE.search(description))
    has_senior_language = bool(SENIOR_LANGUAGE.search(description))

    if has_entry_language and (min_experience_years >= 3 or experience_level in ("senior", "lead", "executive")):
        return {
            "mismatch": True,
            "reason": f"Description uses entry-level/junior language but requires {min_experience_years}+ years "
                      f"and is tagged '{experience_level}'.",
        }
    if has_senior_language and (min_experience_years <= 1 or experience_level in ("entry", "junior")):
        return {
            "mismatch": True,
            "reason": f"Description uses senior/lead language but only requires {min_experience_years} years "
                      f"and is tagged '{experience_level}'.",
        }
    return {"mismatch": False, "reason": None}


CATEGORY_KEYWORDS = {
    "Engineering": ["engineer", "developer", "software", "backend", "frontend", "devops", "qa", "data engineer"],
    "Product": ["product manager", "product owner", "roadmap"],
    "Design": ["designer", "ux", "ui", "figma", "graphic"],
    "Sales": ["sales", "account executive", "business development"],
    "Marketing": ["marketing", "seo", "content", "growth", "brand"],
    "Operations": ["operations", "logistics", "supply chain", "project manager"],
    "Customer Support": ["support", "customer success", "helpdesk"],
    "Finance": ["finance", "accountant", "accounting", "controller", "analyst"],
    "HR": ["human resources", "hr ", "recruiter", "talent acquisition"],
    "Healthcare": ["nurse", "clinical", "patient", "healthcare", "medical"],
}


def suggest_category(description: str) -> str:
    result = _chat_json(
        f"Classify this job description into exactly one of these categories: {', '.join(JOB_CATEGORIES)}. "
        "Respond with JSON: {\"category\": \"...\"}.",
        description[:1500],
    )
    if result and result.get("category") in JOB_CATEGORIES:
        return result["category"]

    lowered = description.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return category
    return "Other"


# ---------------------------------------------------------------------------
# ATS keyword-stuffing detection
# ---------------------------------------------------------------------------

INVISIBLE_CHARS = re.compile("[​‌‍⁠﻿]")


def detect_ats_stuffing(resume_text: str) -> dict:
    if not resume_text:
        return {"flagged": False, "reason": None}

    if INVISIBLE_CHARS.search(resume_text):
        return {"flagged": True, "reason": "Resume contains hidden/invisible unicode characters, often used to hide keyword stuffing from human reviewers."}

    # Heuristic: a trailing block of comma-separated single/short words, disproportionately
    # large relative to the rest of the resume, suggests a hidden keyword dump.
    lines = [l.strip() for l in resume_text.splitlines() if l.strip()]
    if lines:
        last_line = lines[-1]
        tokens = [t.strip() for t in last_line.split(",")]
        if len(tokens) >= 15 and all(len(t.split()) <= 3 for t in tokens):
            if len(last_line) > 0.4 * len(resume_text):
                return {"flagged": True, "reason": "Resume ends with an unusually large block of comma-separated keywords, consistent with ATS keyword stuffing."}

    return {"flagged": False, "reason": None}


# ---------------------------------------------------------------------------
# Skill verification test scoring
# ---------------------------------------------------------------------------

def score_skill_test(questions: list[str], answers: list[str]) -> dict:
    result = _chat_json(
        "Score these skill-test answers from 0-100 based on technical accuracy and depth. "
        "Respond with JSON: {\"score\": number}.",
        json.dumps({"questions": questions, "answers": answers}),
    )
    if result and "score" in result:
        return result

    if not answers:
        return {"score": 0.0}
    lengths = [min(len(a.split()) / 30 * 100, 100) for a in answers]
    return {"score": round(sum(lengths) / len(lengths), 1)}


# ---------------------------------------------------------------------------
# AI Mock Interview (per job application)
# ---------------------------------------------------------------------------

INTERVIEW_CATEGORIES = ["technical", "behavioral", "situational", "resume"]


def _target_question_count(experience_level: str) -> int:
    return {
        "entry": 8, "junior": 8, "mid": 10,
        "senior": 12, "lead": 12, "executive": 12,
    }.get((experience_level or "mid").lower(), 10)


def transcribe_audio(audio_bytes: bytes, filename: str = "answer.webm") -> str | None:
    """Transcribe a recorded answer with OpenAI Whisper. Returns None if unavailable."""
    client = _get_client()
    if client is None or not audio_bytes:
        return None
    try:
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=(filename, audio_bytes),
        )
        return (getattr(result, "text", None) or "").strip()
    except Exception:
        return None


def generate_mock_interview_plan(job: dict, candidate_profile: dict, resume_text: str | None) -> dict:
    """Build a personalized, resume- and JD-aware interview plan.

    Returns {"plan": [{"id", "question", "category"}], "target_count": int}.
    """
    experience_level = job.get("experience_level") or "mid"
    target = _target_question_count(experience_level)

    result = _chat_json(
        "You are an experienced technical recruiter designing a realistic interview for ONE specific candidate "
        "applying to ONE specific job. Using the job and the candidate's resume/profile, produce a tailored "
        f"interview of exactly {target} questions. Mix these categories: technical (from the job's required skills "
        "and description), behavioral (STAR-style), situational (role-specific scenarios), and resume (probe real "
        "projects, achievements, and experience from the candidate's resume). Calibrate difficulty and leadership "
        f"focus to the role's experience level ('{experience_level}'). Ask one clear question at a time. "
        "Respond with JSON: {\"questions\": [{\"question\": \"...\", \"category\": \"technical|behavioral|situational|resume\"}]}.",
        json.dumps({
            "job": {
                "title": job.get("title"),
                "experience_level": experience_level,
                "category": job.get("category"),
                "required_skills": job.get("required_skills") or [],
                "preferred_skills": job.get("preferred_skills") or [],
                "min_experience_years": job.get("min_experience_years"),
                "description": (job.get("description") or "")[:1800],
            },
            "candidate": {
                "headline": candidate_profile.get("headline"),
                "years_experience": candidate_profile.get("years_experience"),
                "skills": candidate_profile.get("skills") or [],
                "desired_role": candidate_profile.get("desired_role"),
            },
            "resume": (resume_text or "")[:2500],
        }),
    )

    questions = None
    if result and isinstance(result.get("questions"), list) and result["questions"]:
        questions = [
            {"question": q.get("question"), "category": q.get("category") if q.get("category") in INTERVIEW_CATEGORIES else "behavioral"}
            for q in result["questions"]
            if q.get("question")
        ]

    if not questions:
        questions = _fallback_interview_plan(job, candidate_profile, target)

    plan = [{"id": new_sub_id(), "question": q["question"], "category": q["category"]} for q in questions[:target]]
    return {"plan": plan, "target_count": len(plan)}


def _fallback_interview_plan(job: dict, candidate_profile: dict, target: int) -> list[dict]:
    role = job.get("title") or "this role"
    skills = (job.get("required_skills") or [])[:4]
    cand_skills = (candidate_profile.get("skills") or [])[:3]

    pool: list[dict] = [
        {"question": f"Walk me through your experience that's most relevant to the {role} position.", "category": "resume"},
        {"question": "Tell me about a challenging project you owned — what was the situation, your actions, and the result?", "category": "behavioral"},
        {"question": "Describe a time you disagreed with a teammate. How did you handle it?", "category": "behavioral"},
        {"question": f"Imagine a production issue on your first week as a {role}. How would you triage it?", "category": "situational"},
        {"question": "Tell me about a time you had to learn a new technology quickly to deliver.", "category": "behavioral"},
        {"question": f"How would you prioritize competing deadlines in a {role} role?", "category": "situational"},
        {"question": "What's an achievement on your resume you're most proud of, and why?", "category": "resume"},
        {"question": "Describe a time you received difficult feedback and what you did with it.", "category": "behavioral"},
    ]
    for skill in skills:
        pool.append({"question": f"Can you go deep on {skill}? Describe how you've used it and a tricky problem you solved with it.", "category": "technical"})
    for skill in cand_skills:
        pool.append({"question": f"Your profile lists {skill}. What's the most advanced thing you've built with it?", "category": "resume"})

    return pool[:target] if len(pool) >= target else (pool * 2)[:target]


def analyze_interview_answer(question: str, category: str, transcript: str, job: dict, answer_seconds: float) -> dict:
    """Score one answer. Combines deterministic speech metrics with LLM judgment.

    Returns the speech_metrics bundle: wpm, filler_count, clarity, grammar_score,
    structure_score, relevance_score, confidence_score.
    """
    deterministic = interview_metrics.compute(transcript, answer_seconds)

    result = _chat_json(
        "You are an interview coach scoring ONE answer. Use the provided deterministic speech metrics as ground "
        "truth for pace and filler words; judge content yourself. For behavioral/situational answers, reward clear "
        "STAR structure (situation, task, action, result). Score each dimension 0-100. Respond with JSON: "
        "{\"clarity\": n, \"grammar_score\": n, \"structure_score\": n, \"relevance_score\": n, \"confidence_score\": n, "
        "\"note\": \"one short coaching sentence\"}.",
        json.dumps({
            "question": question,
            "category": category,
            "transcript": transcript[:2000],
            "deterministic_metrics": deterministic,
            "job_title": job.get("title"),
            "required_skills": (job.get("required_skills") or [])[:8],
        }),
    )

    keys = ("clarity", "grammar_score", "structure_score", "relevance_score", "confidence_score")
    if result and all(k in result for k in keys):
        scores = {k: float(result[k]) for k in keys}
        note = result.get("note")
    else:
        scores = interview_metrics.heuristic_answer_scores(transcript, deterministic)
        note = None

    return {
        "wpm": deterministic["wpm"],
        "filler_count": deterministic["filler_count"],
        "pace_label": deterministic["pace_label"],
        "note": note,
        **scores,
    }


def decide_follow_up(question: str, transcript: str, asked_follow_ups: int) -> dict:
    """Decide whether to ask a probing follow-up. Capped at 1 per base question.

    Returns {"follow_up": str | None}.
    """
    if asked_follow_ups >= 1 or interview_metrics._word_count(transcript) < 8:
        return {"follow_up": None}

    result = _chat_json(
        "You are an interviewer. Given the question and the candidate's answer, decide if a single probing "
        "follow-up would naturally dig deeper (e.g. ask for specifics, metrics, or their exact role). If the answer "
        "is already thorough, return null. Respond with JSON: {\"follow_up\": \"...\" or null}.",
        json.dumps({"question": question, "answer": transcript[:1500]}),
    )
    if result and "follow_up" in result:
        fu = result["follow_up"]
        return {"follow_up": fu if fu else None}

    # Heuristic: probe short-but-present answers for specifics.
    if interview_metrics._word_count(transcript) < 40:
        return {"follow_up": "Can you give a specific example with concrete details or numbers?"}
    return {"follow_up": None}


def generate_interview_report(session: dict) -> dict:
    """Aggregate all turns into the final readiness report."""
    turns = session.get("turns") or []
    agg = _aggregate_interview_metrics(turns)

    result = _chat_json(
        "You are an interview coach writing a final mock-interview report. Use the per-answer speech metrics and "
        "the aggregated on-camera coaching signals (eye contact, posture, expression engagement — these are "
        "approximate coaching signals, never definitive judgments). Produce JSON: "
        "{\"overall_score\": 0-100, \"category_scores\": {\"technical\": n, \"communication\": n, \"behavioral\": n, "
        "\"confidence\": n, \"eye_contact\": n, \"body_language\": n, \"professional_presence\": n}, "
        "\"strengths\": [\"...\"], \"improvements\": [\"... cite specific answers ...\"], \"coaching\": [\"actionable tip\"], "
        "\"readiness\": \"Interview Ready|Almost Ready|Needs More Practice\"}.",
        json.dumps({
            "job_title": session.get("job_title"),
            "experience_level": session.get("experience_level"),
            "turns": [
                {
                    "question": t.get("question"),
                    "category": t.get("category"),
                    "transcript": (t.get("transcript") or "")[:600],
                    "speech_metrics": t.get("speech_metrics"),
                    "cv_metrics": t.get("cv_metrics"),
                }
                for t in turns
            ],
            "aggregate": agg,
        }),
    )

    if result and "category_scores" in result and "overall_score" in result:
        return result

    return _fallback_interview_report(agg)


def _aggregate_interview_metrics(turns: list[dict]) -> dict:
    def avg(values):
        vals = [v for v in values if v is not None]
        return round(sum(vals) / len(vals), 1) if vals else 0.0

    speech = [t.get("speech_metrics") or {} for t in turns]
    cv = [t.get("cv_metrics") or {} for t in turns]
    return {
        "clarity": avg([s.get("clarity") for s in speech]),
        "grammar": avg([s.get("grammar_score") for s in speech]),
        "structure": avg([s.get("structure_score") for s in speech]),
        "relevance": avg([s.get("relevance_score") for s in speech]),
        "confidence": avg([s.get("confidence_score") for s in speech]),
        "avg_wpm": avg([s.get("wpm") for s in speech]),
        "total_fillers": sum(int(s.get("filler_count") or 0) for s in speech),
        "eye_contact": avg([c.get("eye_contact_pct") for c in cv]),
        "gaze_stability": avg([c.get("gaze_stability") for c in cv]),
        "presence": avg([c.get("presence_pct") for c in cv]),
        "posture": avg([c.get("posture_stability") for c in cv]),
        "fidget": avg([c.get("fidget_score") for c in cv]),
        "expression_engagement": avg([c.get("expression_engagement") for c in cv]),
        "answered": len(turns),
    }


def _fallback_interview_report(agg: dict) -> dict:
    technical = agg["relevance"]
    communication = round((agg["clarity"] * 0.5 + agg["grammar"] * 0.3 + agg["structure"] * 0.2), 1)
    behavioral = agg["structure"]
    confidence = agg["confidence"]
    eye_contact = agg["eye_contact"] or 0.0
    body_language = round(((agg["posture"] or 0) * 0.6 + (100 - (agg["fidget"] or 0)) * 0.4), 1)
    professional_presence = round(((agg["presence"] or 0) * 0.4 + (agg["expression_engagement"] or 0) * 0.3 + confidence * 0.3), 1)

    has_cv = bool(eye_contact or agg["presence"] or agg["posture"])
    if has_cv:
        overall = round((technical * 0.25 + communication * 0.2 + behavioral * 0.15 + confidence * 0.15
                         + eye_contact * 0.1 + body_language * 0.075 + professional_presence * 0.075), 1)
    else:
        overall = round((technical * 0.35 + communication * 0.3 + behavioral * 0.2 + confidence * 0.15), 1)

    readiness = "Interview Ready" if overall >= 75 else "Almost Ready" if overall >= 55 else "Needs More Practice"

    strengths, improvements, coaching = [], [], []
    if agg["relevance"] >= 70:
        strengths.append("Answers were relevant and on-topic.")
    if agg["confidence"] >= 70:
        strengths.append("You came across as confident and composed.")
    if eye_contact >= 65:
        strengths.append("Good eye contact with the camera.")
    if not strengths:
        strengths.append("You completed the full interview — a solid baseline to build on.")

    if agg["total_fillers"] >= 8:
        improvements.append(f"Reduce filler words — you used about {agg['total_fillers']} across the interview.")
    if agg["structure"] < 60:
        improvements.append("Structure behavioral answers with STAR (Situation, Task, Action, Result).")
    if agg["avg_wpm"] and (agg["avg_wpm"] < 100 or agg["avg_wpm"] > 180):
        improvements.append(f"Adjust your speaking pace (avg ~{agg['avg_wpm']} wpm); aim for ~120-150.")
    if has_cv and eye_contact < 55:
        improvements.append("Look toward the camera more often instead of at the screen.")
    if not improvements:
        improvements.append("Keep practicing to sharpen specifics and quantify your impact.")

    coaching.append("Prepare 3-4 STAR stories you can adapt to most behavioral questions.")
    coaching.append("Quantify outcomes wherever possible (%, time saved, revenue, scale).")
    if has_cv:
        coaching.append("Place your notes near the webcam so your gaze stays close to the camera.")

    return {
        "overall_score": overall,
        "category_scores": {
            "technical": technical,
            "communication": communication,
            "behavioral": behavioral,
            "confidence": confidence,
            "eye_contact": eye_contact,
            "body_language": body_language,
            "professional_presence": professional_presence,
        },
        "strengths": strengths,
        "improvements": improvements,
        "coaching": coaching,
        "readiness": readiness,
    }
