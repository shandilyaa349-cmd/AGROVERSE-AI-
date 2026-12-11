"""Pydantic contracts for the CRM/campaign API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, model_validator


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProspectCreate(Model):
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
    contact_status: Literal["unknown", "verified", "risky", "invalid"] = "unknown"
    verification_source: str | None = Field(default=None, max_length=120)
    verification_url: HttpUrl | None = None
    opt_in_verified: bool = False
    opt_in_basis: str | None = Field(default=None, max_length=255)
    source_job_id: UUID | None = None
    source_company_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=20_000)

    @model_validator(mode="after")
    def validate_contact(self) -> "ProspectCreate":
        if self.opt_in_verified and not self.opt_in_basis:
            raise ValueError("opt_in_basis is required when opt_in_verified is true")
        if self.contact_status == "verified" and not self.verification_source:
            raise ValueError("verification_source is required for a verified contact")
        return self


class ProspectUpdate(Model):
    company_name: str | None = Field(default=None, min_length=2, max_length=220)
    role: Literal["buyer", "supplier", "unknown"] | None = None
    domain: str | None = Field(default=None, max_length=255)
    website: HttpUrl | None = None
    country: str | None = Field(default=None, max_length=80)
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    contact_name: str | None = Field(default=None, max_length=180)
    contact_title: str | None = Field(default=None, max_length=180)
    contact_email: EmailStr | None = None
    contact_status: Literal["unknown", "verified", "risky", "invalid"] | None = None
    verification_source: str | None = Field(default=None, max_length=120)
    verification_url: HttpUrl | None = None
    opt_in_verified: bool | None = None
    opt_in_basis: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=20_000)


class ProspectOut(Model):
    id: UUID
    organization_id: UUID
    created_by_user_id: UUID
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
    normalized_email: str | None
    contact_status: str
    verification_source: str | None
    verification_url: str | None
    opt_in_verified: bool
    opt_in_basis: str | None
    stage: str
    source_company_id: UUID | None
    source_job_id: UUID | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class CampaignCreate(Model):
    name: str = Field(min_length=2, max_length=180)
    objective: str | None = Field(default=None, max_length=20_000)
    product_context: str | None = Field(default=None, max_length=20_000)
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    destination_country: str | None = Field(default=None, max_length=80)


class CampaignUpdate(Model):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    objective: str | None = Field(default=None, max_length=20_000)
    product_context: str | None = Field(default=None, max_length=20_000)
    category_slug: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, max_length=20)
    destination_country: str | None = Field(default=None, max_length=80)
    status: Literal["draft", "active", "paused", "completed"] | None = None


class CampaignOut(Model):
    id: UUID
    organization_id: UUID
    created_by_user_id: UUID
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


class ActivityCreate(Model):
    prospect_id: UUID | None = None
    event_type: str = Field(min_length=2, max_length=60)
    payload: dict[str, Any] = Field(default_factory=dict)


class ActivityUpdate(Model):
    prospect_id: UUID | None = None
    event_type: str | None = Field(default=None, min_length=2, max_length=60)
    payload: dict[str, Any] | None = None


class ActivityOut(Model):
    id: UUID
    organization_id: UUID
    actor_user_id: UUID | None
    prospect_id: UUID | None
    event_type: str
    payload: dict[str, Any]
    created_at: datetime


class DraftCreate(Model):
    prospect_id: UUID
    campaign_id: UUID | None = None
    recipient_email: EmailStr | None = None
    recipient_name: str | None = Field(default=None, max_length=180)
    subject: str = Field(min_length=3, max_length=255)
    body: str = Field(min_length=1, max_length=12_000)
    source_job_id: UUID | None = None
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=20)
    dedupe_key: str | None = Field(default=None, max_length=120)


class DraftUpdate(Model):
    subject: str | None = Field(default=None, min_length=3, max_length=255)
    body: str | None = Field(default=None, min_length=1, max_length=12_000)
    recipient_name: str | None = Field(default=None, max_length=180)


class DraftApproval(Model):
    approval_confirmed: bool
    note: str | None = Field(default=None, max_length=2_000)


class DraftReject(Model):
    note: str = Field(default="Rejected by reviewer", min_length=2, max_length=2_000)


class DraftOut(Model):
    id: UUID
    organization_id: UUID
    created_by_user_id: UUID
    prospect_id: UUID
    campaign_id: UUID | None
    source_job_id: UUID | None
    recipient_name: str | None
    recipient_email: str
    subject: str
    body: str
    evidence_ids: list[str]
    status: str
    approved_by_user_id: UUID | None
    approved_at: datetime | None
    sent_at: datetime | None
    provider_used: str | None
    provider_message_id: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class DryRunSendOut(Model):
    draft_id: UUID
    status: Literal["dry_run"]
    would_send: bool
    recipient_email: str
    subject: str
    approval_id: UUID
    message: str
