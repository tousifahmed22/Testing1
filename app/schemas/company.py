from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class CompanyUpdate(BaseModel):
    description: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    photos: Optional[list[str]] = None
    benefits: Optional[list[str]] = None
    culture_notes: Optional[str] = None
    registration_document_ref: Optional[str] = None
    headcount_growth_pct: Optional[int] = None
    recent_funding: Optional[str] = None
    expansion_notes: Optional[str] = None
    logo: Optional[str] = None
    banner: Optional[str] = None
    size: Optional[str] = None  # e.g. "1-10", "11-50", "51-200", "201-500", "501-1000", "1000+"
    company_type: Optional[str] = None  # public | private | nonprofit | government
    founded: Optional[int] = None
    specialties: Optional[list[str]] = None
    tagline: Optional[str] = None


class CompanyOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    photos: list[str] = []
    benefits: list[str] = []
    culture_notes: Optional[str] = None
    verification_status: str
    headcount_growth_pct: Optional[int] = None
    recent_funding: Optional[str] = None
    expansion_notes: Optional[str] = None
    created_at: datetime
    jd_accuracy_avg: Optional[float] = None
    referral_bias_flag: bool = False
    salary_lowballing_flag: bool = False
    frequently_internal_flag: bool = False
    ghosting_strikes: int = 0
    evergreen_flag_count: int = 0
    logo: Optional[str] = None
    banner: Optional[str] = None
    size: Optional[str] = None
    company_type: Optional[str] = None
    founded: Optional[int] = None
    specialties: list[str] = []
    tagline: Optional[str] = None
    followers_count: int = 0
    is_following: bool = False
