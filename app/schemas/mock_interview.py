from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class StartRequest(BaseModel):
    application_id: str


class CvMetrics(BaseModel):
    """Per-answer computer-vision coaching signals (all 0-100), sent by the client."""
    eye_contact_pct: Optional[float] = None
    gaze_stability: Optional[float] = None
    presence_pct: Optional[float] = None
    posture_stability: Optional[float] = None
    fidget_score: Optional[float] = None
    expression_engagement: Optional[float] = None


class SpeechMetrics(BaseModel):
    wpm: float = 0
    filler_count: int = 0
    pace_label: Optional[str] = None
    clarity: float = 0
    grammar_score: float = 0
    structure_score: float = 0
    relevance_score: float = 0
    confidence_score: float = 0
    note: Optional[str] = None


class StartResponse(BaseModel):
    session_id: str
    job_title: str
    question_id: str
    question: str
    category: str
    index: int
    target_count: int


class AnswerResponse(BaseModel):
    done: bool
    is_follow_up: bool = False
    question_id: Optional[str] = None
    question: Optional[str] = None
    category: Optional[str] = None
    index: int
    target_count: int


class CategoryScores(BaseModel):
    technical: float
    communication: float
    behavioral: float
    confidence: float
    eye_contact: float
    body_language: float
    professional_presence: float


class MockInterviewReport(BaseModel):
    overall_score: float
    category_scores: CategoryScores
    strengths: list[str]
    improvements: list[str]
    coaching: list[str]
    readiness: str


class TurnOut(BaseModel):
    question: str
    category: str
    is_follow_up: bool = False
    transcript: Optional[str] = None
    answer_seconds: Optional[float] = None
    speech_metrics: Optional[dict] = None
    cv_metrics: Optional[dict] = None


class MockInterviewSessionOut(BaseModel):
    id: str
    application_id: str
    job_id: str
    candidate_id: str
    job_title: str
    status: str
    experience_level: Optional[str] = None
    target_count: int
    current_index: int
    turns: list[TurnOut] = []
    report: Optional[MockInterviewReport] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class MockInterviewSummary(BaseModel):
    id: str
    application_id: str
    status: str
    target_count: int
    answered: int
    overall_score: Optional[float] = None
    readiness: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
