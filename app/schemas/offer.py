from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class VerbalOfferCreate(BaseModel):
    offered_salary: int
    offered_level: str
    candidate_consent_below_range: bool = False


class WrittenOfferCreate(BaseModel):
    offered_salary: Optional[int] = None
    offered_level: Optional[str] = None


class OfferOut(BaseModel):
    id: str
    application_id: str
    job_id: str
    company_id: str
    posted_salary_min: int
    posted_salary_max: int
    posted_level: str
    offered_salary: int
    offered_level: str
    candidate_consent_below_range: bool = False
    verbal_offer_at: Optional[datetime] = None
    written_offer_at: Optional[datetime] = None
    reference_check_started_at: Optional[datetime] = None
    ghosting_deadline: Optional[datetime] = None
    is_ghosted: bool = False
