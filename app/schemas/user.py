from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class RegisterCandidate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    full_name: str


class RegisterRecruiter(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    full_name: str
    company_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: str


class SkillEntryIn(BaseModel):
    entry_type: str  # github | project | certification | video
    title: str
    description: Optional[str] = None
    url: Optional[str] = None


class SkillEntryOut(SkillEntryIn):
    id: str
    created_at: datetime


class CandidateProfileUpdate(BaseModel):
    headline: Optional[str] = None
    bio: Optional[str] = None
    location: Optional[str] = None
    years_experience: Optional[float] = None
    skills: Optional[list[str]] = None
    remote_preference: Optional[bool] = None
    desired_role: Optional[str] = None
    resume_text: Optional[str] = None
    phone: Optional[str] = None
    expected_salary_min: Optional[int] = None
    expected_salary_max: Optional[int] = None
    expected_salary_currency: Optional[str] = None
    profile_url: Optional[str] = None
    website: Optional[str] = None


class PrivacySettingsUpdate(BaseModel):
    hide_from_companies: Optional[list[str]] = None
    profile_visible: Optional[bool] = None
    who_can_message: Optional[str] = None  # everyone | connections | nobody
    show_profile_views: Optional[bool] = None
    show_connections: Optional[bool] = None


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    headline: Optional[str] = None
    bio: Optional[str] = None
    location: Optional[str] = None
    years_experience: Optional[float] = None
    skills: list[str] = []
    remote_preference: bool = False
    desired_role: Optional[str] = None
    resume_text: Optional[str] = None
    phone: Optional[str] = None
    verified_degree: bool = False
    verified_work_history: bool = False
    verified_certifications: bool = False
    privacy_settings: dict = {}
    company_id: Optional[str] = None
    skill_entries: list[SkillEntryOut] = []
    expected_salary_min: Optional[int] = None
    expected_salary_max: Optional[int] = None
    expected_salary_currency: Optional[str] = None
    no_show_count: int = 0
    ats_flag_count: int = 0
    suspended: bool = False
    # LinkedIn-style profile fields
    profile_photo: Optional[str] = None
    banner_image: Optional[str] = None
    profile_url: Optional[str] = None
    website: Optional[str] = None
    experience: list[dict] = []
    education: list[dict] = []
    certifications: list[dict] = []
    projects: list[dict] = []
    publications: list[dict] = []
    volunteer_experience: list[dict] = []
    languages: list[dict] = []
    connections_count: int = 0
    followers_count: int = 0
