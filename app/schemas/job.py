from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from app.core.constants import EXPERIENCE_LEVELS, JOB_CATEGORIES, LOCATION_TYPES, POSTER_TYPES


class JobCreate(BaseModel):
    title: str
    description: str
    location: str
    remote: bool = False
    employment_type: str = "full_time"
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    min_experience_years: float = 0
    salary_min: int = Field(gt=0)
    salary_max: int = Field(gt=0)
    currency: str = "USD"

    # Posting-honesty fields
    poster_type: str  # internal | agency
    experience_level: str  # one of EXPERIENCE_LEVELS
    category: str  # one of JOB_CATEGORIES
    location_type: str  # fully_remote | hybrid | onsite
    office_city: Optional[str] = None
    hybrid_days_per_week: Optional[int] = None
    notice_period_days: int = Field(ge=0)
    hire_deadline: datetime
    budget_approved: bool
    micro_screen_questions: list[str]
    skill_test_enabled: bool = False
    skill_test_questions: list[str] = []
    probation_period_months: Optional[int] = None
    probation_salary: Optional[int] = None
    probation_benefits_notes: Optional[str] = None
    experience_mismatch_justification: Optional[str] = None

    @model_validator(mode="after")
    def check_salary_range(self):
        if self.salary_max < self.salary_min:
            raise ValueError("salary_max must be greater than or equal to salary_min")
        return self

    @model_validator(mode="after")
    def check_posting_honesty_fields(self):
        if self.poster_type not in POSTER_TYPES:
            raise ValueError(f"poster_type must be one of {POSTER_TYPES}")
        if self.experience_level not in EXPERIENCE_LEVELS:
            raise ValueError(f"experience_level must be one of {EXPERIENCE_LEVELS}")
        if self.category not in JOB_CATEGORIES:
            raise ValueError(f"category must be one of {JOB_CATEGORIES}")
        if self.location_type not in LOCATION_TYPES:
            raise ValueError(f"location_type must be one of {LOCATION_TYPES}")
        if self.location_type in ("hybrid", "onsite") and not self.office_city:
            raise ValueError("office_city is required for hybrid/onsite roles")
        if self.location_type == "hybrid" and not self.hybrid_days_per_week:
            raise ValueError("hybrid_days_per_week is required for hybrid roles")
        if not self.budget_approved:
            raise ValueError("budget_approved must be confirmed before posting a job")
        if not (2 <= len(self.micro_screen_questions) <= 3):
            raise ValueError("micro_screen_questions must contain 2-3 questions")
        if self.skill_test_enabled and not self.skill_test_questions:
            raise ValueError("skill_test_questions is required when skill_test_enabled is true")
        return self


class JobUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    remote: Optional[bool] = None
    employment_type: Optional[str] = None
    required_skills: Optional[list[str]] = None
    preferred_skills: Optional[list[str]] = None
    location_type: Optional[str] = None
    office_city: Optional[str] = None
    hybrid_days_per_week: Optional[int] = None
    notice_period_days: Optional[int] = None
    probation_period_months: Optional[int] = None
    probation_salary: Optional[int] = None
    probation_benefits_notes: Optional[str] = None


class JobOut(BaseModel):
    id: str
    company_id: str
    recruiter_id: str
    title: str
    description: str
    location: str
    remote: bool
    employment_type: str
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    min_experience_years: float
    salary_min: int
    salary_max: int
    currency: str
    status: str
    created_at: datetime
    last_refreshed_at: datetime
    expires_at: datetime
    refresh_count: int
    ghost_status: str
    ghost_score: float
    ghost_reason: Optional[str] = None
    bias_flags: list = []
    fraud_flags: list = []
    fraud_score: float

    poster_type: str
    experience_level: str
    category: str
    category_review_status: str = "ok"
    location_type: str
    office_city: Optional[str] = None
    hybrid_days_per_week: Optional[int] = None
    notice_period_days: int
    hire_deadline: datetime
    budget_approved: bool
    micro_screen_questions: list[str] = []
    skill_test_enabled: bool = False
    skill_test_questions: list[str] = []
    probation_period_months: Optional[int] = None
    probation_salary: Optional[int] = None
    probation_benefits_notes: Optional[str] = None
    filled_internally: bool = False
    duplicate_of_job_id: Optional[str] = None
    location_change_pending: bool = False


class JobListOut(BaseModel):
    id: str
    company_id: str
    title: str
    location: str
    remote: bool
    employment_type: str
    salary_min: int
    salary_max: int
    currency: str
    status: str
    ghost_status: str
    created_at: datetime
    company_name: Optional[str] = None

    poster_type: str
    experience_level: str
    category: str
    category_review_status: str = "ok"
    location_type: str
    office_city: Optional[str] = None
    hybrid_days_per_week: Optional[int] = None
    notice_period_days: int
    filled_internally: bool = False


class BiasCheckRequest(BaseModel):
    description: str


class FraudCheckResult(BaseModel):
    flags: list[str]
    score: float
    likely_scam: bool
