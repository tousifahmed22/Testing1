from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ContactRequestCreate(BaseModel):
    application_id: str
    message: Optional[str] = None


class ContactRequestRespond(BaseModel):
    accept: bool


class ContactRequestOut(BaseModel):
    id: str
    application_id: str
    requested_by_id: str
    candidate_accepted: str
    recruiter_accepted: str
    message: Optional[str] = None
    spam_flag: Optional[str] = None
    spam_reason: Optional[str] = None
    created_at: datetime
    candidate_contact: Optional[dict] = None  # revealed only when both accepted


class InterviewSlotCreate(BaseModel):
    job_id: str
    start_time: datetime
    end_time: datetime


class InterviewSlotOut(BaseModel):
    id: str
    job_id: str
    recruiter_id: str
    application_id: Optional[str] = None
    candidate_id: Optional[str] = None
    start_time: datetime
    end_time: datetime
    status: str
    attendance_confirmed: bool = False
    confirmation_deadline: Optional[datetime] = None
    interviewer_reviewed: bool = False
    ready_for_interview: bool = False
    no_show: bool = False


class InterviewSlotBook(BaseModel):
    application_id: str


class InterviewLogEntryCreate(BaseModel):
    questions_asked: list[str] = []
    topics_covered: list[str] = []
    notes: Optional[str] = None


class InterviewLogEntryOut(BaseModel):
    interviewer_id: str
    interviewer_name: str
    at: datetime
    questions_asked: list[str] = []
    topics_covered: list[str] = []
    notes: Optional[str] = None


class InterviewLogOut(BaseModel):
    application_id: str
    job_id: str
    entries: list[InterviewLogEntryOut] = []


class TalentPoolCreate(BaseModel):
    candidate_id: str
    note: Optional[str] = None


class TalentPoolOut(BaseModel):
    id: str
    recruiter_id: str
    candidate_id: str
    note: Optional[str] = None
    candidate_opt_in: str
    created_at: datetime


class TalentPoolRespond(BaseModel):
    accept: bool
