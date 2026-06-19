from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ApplicationCreate(BaseModel):
    job_id: str
    micro_screen_answers: list[str] = []
    referral: bool = False
    skill_test_answers: Optional[list[str]] = None


class StatusUpdate(BaseModel):
    status: str  # applied | under_review | shortlisted | offer_extended | hired | rejected | closed_ghosted
    rejection_reason: Optional[str] = None  # must be one of REJECTION_REASONS when status == "rejected"
    note: Optional[str] = None


class ApplicationOut(BaseModel):
    id: str
    job_id: str
    candidate_id: str
    status: str
    status_history: list = []
    match_score: Optional[float] = None
    match_explanation: Optional[str] = None
    rejection_reason: Optional[str] = None
    rejection_feedback_for_candidate: Optional[str] = None
    applied_at: datetime
    last_status_change_at: datetime
    recruiter_last_viewed_at: Optional[datetime] = None

    micro_screen_answers: list[str] = []
    referral: bool = False
    skill_test_score: Optional[float] = None
    ats_flag: bool = False
    no_show: bool = False
    overdue_update: bool = False
    location_change_notice: Optional[str] = None


class ApplicationAnalytics(BaseModel):
    total_applications: int
    by_status: dict[str, int]
    response_rate: float
    avg_response_time_hours: Optional[float] = None
    drop_off_stage: Optional[str] = None
    suggestions: list[str] = []
