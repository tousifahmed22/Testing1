from typing import Optional

from pydantic import BaseModel


class RankedApplicant(BaseModel):
    application_id: str
    candidate_id: str
    candidate_name: str
    headline: Optional[str] = None
    score: float
    explanation: str
    status: str
    candidate_no_show_count: int = 0


class AccountabilityScore(BaseModel):
    score: float
    response_rate: float
    avg_response_hours: Optional[float] = None
    offer_accuracy_score: Optional[float] = None
    candidate_feedback_score: Optional[float] = None
    label: str


class RecruiterAnalytics(BaseModel):
    total_jobs_posted: int
    open_jobs: int
    total_applicants: int
    avg_time_to_first_response_hours: Optional[float] = None
    offer_acceptance_rate: Optional[float] = None
    drop_off_by_stage: dict[str, int]
    accountability: AccountabilityScore
