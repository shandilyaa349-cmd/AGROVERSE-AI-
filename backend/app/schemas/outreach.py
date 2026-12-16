"""API contracts for the agriculture Sales & Outreach workspace."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, computed_field, field_validator


class OutreachModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OutreachOverviewOut(BaseModel):
    prospects: int
    verified_contacts: int
    campaigns: int
    pending_approvals: int
    sent_messages: int
    unread_replies: int
    policy: str


class ProspectCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=220)
    role: Literal["buyer", "supplier", "unknown"] = "unknown"
    domain: str | None = Field(default=None, max_length=255)
    website: HttpUrl | None = None
    country: str | None = Field(default=None, max_length=80)
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    contact_name: str | None = Field(default=None, max_length=180)
    contact_title: str | None = Field(default=None, max_length=180)
    contact_email: EmailStr | None = None
    opt_in_verified: bool = False
    opt_in_basis: str | None = Field(default=None, max_length=255)
    source_job_id: uuid.UUID | None = None
    source_company_id: uuid.UUID | None = None
    notes: str | None = None

    @field_validator("opt_in_basis")
    @classmethod
    def require_basis_for_opt_in(cls, value: str | None, info):
        if info.data.get("opt_in_verified") and not (value or "").strip():
            raise ValueError("opt_in_basis is required when opt_in_verified is true")
        return value


class ProspectOut(OutreachModel):
    id: uuid.UUID
    company_name: str
    role: str
    domain: str | None
    website: str | None
    country: str | None
    category_slug: str | None
    hs_code: str | None
    contact_name: str | None
    contact_title: str | None
    contact_email: str | None
    contact_status: str
    verification_source: str | None
    verification_url: str | None
    opt_in_verified: bool
    opt_in_basis: str | None
    stage: str
    source_company_id: uuid.UUID | None
    source_job_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ProspectEmailVerification(BaseModel):
    verdict: Literal["verified", "risky", "invalid"]
    verification_source: str = Field(min_length=2, max_length=120)
    verification_url: HttpUrl | None = None


class EvidenceCreate(BaseModel):
    source_url: HttpUrl
    evidence_kind: str = Field(default="company_profile", min_length=2, max_length=60)
    claim: str = Field(min_length=3, max_length=500)
    excerpt: str | None = Field(default=None, max_length=4000)
    confidence: int | None = Field(default=None, ge=0, le=100)
    source_job_id: uuid.UUID | None = None


class EvidenceOut(OutreachModel):
    id: uuid.UUID
    prospect_id: uuid.UUID
    source_url: str
    evidence_kind: str
    claim: str
    excerpt: str | None
    confidence: int | None
    source_job_id: uuid.UUID | None
    observed_at: datetime
    created_at: datetime


class CampaignCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    objective: str | None = None
    product_context: str | None = None
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    destination_country: str | None = Field(default=None, max_length=80)


class CampaignOut(OutreachModel):
    id: uuid.UUID
    name: str
    objective: str | None
    product_context: str | None
    category_slug: str | None
    hs_code: str | None
    destination_country: str | None
    status: str
    approval_required: bool
    created_at: datetime
    updated_at: datetime


class DraftCreate(BaseModel):
    prospect_id: uuid.UUID
    campaign_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=12000)
    source_job_id: uuid.UUID | None = None
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class DraftEdit(BaseModel):
    subject: str = Field(min_length=3, max_length=255)
    body: str = Field(min_length=20, max_length=12000)


class DraftApproval(BaseModel):
    approval_confirmed: bool
    content_hash: str | None = Field(default=None, min_length=64, max_length=64)


class DraftOut(OutreachModel):
    id: uuid.UUID
    prospect_id: uuid.UUID
    campaign_id: uuid.UUID | None
    source_job_id: uuid.UUID | None
    recipient_name: str | None
    recipient_email: str
    subject: str
    body: str
    evidence_ids: list[str]
    status: str
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    sent_at: datetime | None
    provider_used: str | None
    provider_message_id: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def content_hash(self) -> str:
        from app.services.agent_approvals import content_hash
        return content_hash({"draft_id": str(self.id), "prospect_id": str(self.prospect_id),
                             "recipient": self.recipient_email, "subject": self.subject, "body": self.body})


class ReplyCreate(BaseModel):
    prospect_id: uuid.UUID
    campaign_id: uuid.UUID | None = None
    external_message_id: str | None = Field(default=None, max_length=255)
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(min_length=1, max_length=20000)
    intent: str | None = Field(default=None, max_length=80)
    source: str = Field(default="manual", max_length=80)


class ReplyOut(OutreachModel):
    id: uuid.UUID
    prospect_id: uuid.UUID
    campaign_id: uuid.UUID | None
    external_message_id: str | None
    direction: str
    subject: str | None
    body: str
    intent: str | None
    status: str
    source: str
    created_at: datetime


class DiscoveryQuery(BaseModel):
    q: str | None = Field(default=None, max_length=160)
    role: Literal["buyer", "supplier", "unknown"] | None = None
    country: str | None = Field(default=None, max_length=80)
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    source_job_id: uuid.UUID | None = None
    limit: int = Field(default=20, ge=1, le=50)


class ImportFromAskRequest(BaseModel):
    job_id: uuid.UUID
    discovered_company_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    role_override: Literal["buyer", "supplier", "unknown"] | None = None


class ImportFromAskResponse(BaseModel):
    imported_count: int
    skipped_count: int
    prospects: list[ProspectOut]


class ProspectOptInUpdate(BaseModel):
    opt_in_verified: bool
    opt_in_basis: str | None = Field(default=None, max_length=255)

    @field_validator("opt_in_basis")
    @classmethod
    def require_basis_when_opted_in(cls, value: str | None, info):
        if info.data.get("opt_in_verified") and not (value or "").strip():
            raise ValueError("opt_in_basis is required when opt_in_verified is true")
        return value


class ProspectPageOut(BaseModel):
    items: list[ProspectOut]
    total: int
    limit: int
    offset: int


class GmailConnectCredentialsBody(BaseModel):
    client_id: str | None = Field(default=None, max_length=400)
    client_secret: str | None = Field(default=None, max_length=400)
    refresh_token: str | None = Field(default=None, max_length=2000)
    access_token: str | None = Field(default=None, max_length=2000)
    expires_in_seconds: int = Field(default=3600, ge=60, le=86400)


class GmailOAuthStartBody(BaseModel):
    client_id: str | None = Field(default=None, max_length=400)
    client_secret: str | None = Field(default=None, max_length=400)
    redirect_uri: str | None = Field(default=None, max_length=500)


class GmailConnectionStatusOut(BaseModel):
    connected: bool
    has_access_token: bool
    has_refresh_token: bool
    has_client_credentials: bool
    expires_at: datetime | None = None
    mode: str
