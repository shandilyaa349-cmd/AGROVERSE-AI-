"""Authentication and session schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=180)
    org_name: str = Field(min_length=2, max_length=200)
    org_type: str = Field(pattern="^(buyer|supplier|both)$")
    country_code: str = Field(default="IN", min_length=2, max_length=80)
    state_region: Optional[str] = Field(default=None, max_length=100)
    city: Optional[str] = Field(default=None, max_length=100)
    turnstile_token: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    turnstile_token: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class RecoveryRequestBody(BaseModel):
    email: EmailStr
    turnstile_token: Optional[str] = None


class RecoveryConfirmBody(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequestBody(BaseModel):
    email: Optional[EmailStr] = None
    turnstile_token: Optional[str] = None


class VerifyEmailConfirmBody(BaseModel):
    token: str = Field(min_length=16, max_length=1024)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    is_verified_email: bool
    is_demo: bool
    created_at: datetime


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    org_type: str
    country: str
    state: Optional[str] = None
    city: Optional[str] = None
    is_demo: bool
    onboarding_focus: Optional[str] = None
    created_at: datetime


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: str
    is_primary: bool


class CompanySessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    company_type: str
    moderation_status: str
    verification_status: str


class AuthTokenResponse(BaseModel):
    user: UserOut
    org: OrganizationOut
    membership: MembershipOut
    company: Optional[CompanySessionOut] = None
    org_type: Optional[str] = None
    company_type: Optional[str] = None
    moderation_status: Optional[str] = None
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"


class QuotaSummaryOut(BaseModel):
    daily_ai_jobs_limit: int
    daily_ai_jobs_used: int
    storage_bytes_limit: int
    storage_bytes_used: int
    daily_rfqs_limit: int
    daily_rfqs_used: int
    alert_threshold_pct: int


class MeResponse(BaseModel):
    user: UserOut
    org: OrganizationOut
    membership: MembershipOut
    company: Optional[CompanySessionOut] = None
    org_type: Optional[str] = None
    company_type: Optional[str] = None
    moderation_status: Optional[str] = None
    quota: Optional[QuotaSummaryOut] = None
