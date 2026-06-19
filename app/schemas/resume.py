from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ResumeOptimizeRequest(BaseModel):
    resume_text: str
    job_id: Optional[str] = None
    job_description: Optional[str] = None


class ResumeOptimizeResult(BaseModel):
    missing_keywords: list[str]
    suggestions: list[str]
    optimized_resume: str


class ResumeVersionOut(BaseModel):
    id: str
    job_id: Optional[str] = None
    base_resume_text: str
    optimized_text: Optional[str] = None
    missing_keywords: Optional[str] = None
    suggestions: Optional[str] = None
    created_at: datetime
