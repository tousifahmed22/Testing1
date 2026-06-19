from datetime import datetime

from pydantic import BaseModel, Field


class ReviewCreate(BaseModel):
    application_id: str
    rating: int = Field(ge=1, le=5)
    process_rating: int = Field(ge=1, le=5)
    title: str
    body: str


class ReviewOut(BaseModel):
    id: str
    company_id: str
    candidate_id: str
    application_id: str
    rating: int
    process_rating: int
    title: str
    body: str
    created_at: datetime


class JdAccuracySurveyCreate(BaseModel):
    application_id: str
    accuracy_rating: int = Field(ge=1, le=5)


class JdAccuracySurveyOut(BaseModel):
    id: str
    application_id: str
    job_id: str
    company_id: str
    candidate_id: str
    accuracy_rating: int
    submitted_at: datetime
