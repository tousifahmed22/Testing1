from typing import Optional

from pydantic import BaseModel


class MatchScoreResult(BaseModel):
    score: float
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str


class InterviewQuestion(BaseModel):
    question: str
    category: str


class InterviewPrepResult(BaseModel):
    questions: list[InterviewQuestion]


class MockAnswerRequest(BaseModel):
    question: str
    answer: str


class MockAnswerFeedback(BaseModel):
    score: float
    feedback: str
    improved_answer: str


class CareerPathResult(BaseModel):
    current_level: str
    next_roles: list[str]
    skills_to_develop: list[str]
    narrative: str


class SalaryBenchmarkRequest(BaseModel):
    role: str
    location: str
    years_experience: float


class SalaryBenchmarkResult(BaseModel):
    role: str
    location: str
    p25: int
    median: int
    p75: int
    currency: str
    sample_size: int
    note: str


class MarketReportResult(BaseModel):
    trending_skills: list[str]
    most_competitive_roles: list[str]
    salary_trends: list[dict]
    generated_for: str


class RecommendedJob(BaseModel):
    job_id: int
    title: str
    company_name: Optional[str] = None
    reason: str
    score: float
