"""Verification, private files, saved leads, moderation, notifications, analytics, and privacy schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class VerificationCreate(BaseModel):
    verification_type: str = Field(
        pattern="^(IEC_DGFT|GSTIN|APEDA_ERCMC|BUSINESS_REGISTRY|PHYTOSANITARY)$"
    )
    identifier_value: str = Field(min_length=4, max_length=100)
    source_name: str = Field(default="Manual Registry Submission", min_length=2, max_length=160)
    source_url: Optional[str] = Field(default=None, max_length=300)
    verification_scope: str = Field(default="Organization business & export registration", max_length=200)
    expires_at: Optional[date] = None


class VerificationReviewBody(BaseModel):
    status: str = Field(pattern="^(verified|rejected|expired|needs_clarification)$")
    review_notes: str = Field(min_length=2, max_length=2000)
    verification_scope: Optional[str] = Field(default=None, max_length=200)
    source_url: Optional[str] = Field(default=None, max_length=300)
    public_source_url: Optional[str] = Field(default=None, max_length=300)


class VerificationEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    verification_record_id: uuid.UUID
    organization_id: uuid.UUID
    file_id: uuid.UUID
    evidence_label: str
    submitted_by_user_id: uuid.UUID
    created_at: datetime


class VerificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    organization_id: uuid.UUID
    verification_type: str
    identifier_value: str
    source_name: str
    source_url: Optional[str] = None
    verification_scope: str
    status: str
    reviewer_user_id: Optional[uuid.UUID] = None
    review_notes: Optional[str] = None
    verified_at: Optional[datetime] = None
    checked_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    public_source_url: Optional[str] = None
    external_status: Optional[str] = None
    expires_at: Optional[date] = None
    is_demo: bool
    created_at: datetime


class ConnectorStatusOut(BaseModel):
    verification_type: str
    label: str
    configured: bool
    status: str  # "available" | "unavailable"
    official_portal_url: str
    reason: Optional[str] = None
    checked_at: datetime


class VerificationCheckOut(BaseModel):
    verification: VerificationOut
    connector_status: str  # "verified" | "unverified" | "unavailable"
    connector_configured: bool
    official_portal_url: str
    checked_at: datetime
    message: str
    evidence_file_id: Optional[uuid.UUID] = None
    raw_summary: Optional[dict] = None


class DownloadTokenResponse(BaseModel):
    file_id: uuid.UUID
    download_token: str
    expires_in_seconds: int
    download_url: str


class SavedLeadCreate(BaseModel):
    target_type: str = Field(pattern="^(company|product|rfq|observation)$")
    target_id: uuid.UUID
    status: str = Field(default="shortlisted", pattern="^(shortlisted|contacted|evaluating|archived)$")
    notes: Optional[str] = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)


class SavedLeadUpdate(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(shortlisted|contacted|evaluating|archived)$")
    notes: Optional[str] = Field(default=None, max_length=2000)
    tags: Optional[list[str]] = None


class SavedLeadOut(BaseModel):
    target_is_demo: bool = False
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    status: str = "shortlisted"
    notes: Optional[str] = None
    tags: list[str]
    target_title: Optional[str] = None
    target_subtitle: Optional[str] = None
    target_country: Optional[str] = None
    target_verification_status: Optional[str] = None
    target_category: Optional[str] = None
    target_url: Optional[str] = None
    company_type: Optional[str] = None
    created_at: datetime


class ModerationDecisionBody(BaseModel):
    status: str = Field(pattern="^(approved|rejected|suspended|pending)$")
    notes: Optional[str] = Field(default=None, max_length=1000)


class QualityReportBody(BaseModel):
    target_type: str = Field(pattern="^(company|product)$")
    target_id: uuid.UUID
    reason: str = Field(pattern="^(possible_duplicate|incorrect_information|outdated_information|other)$")


class QuotaUpdateBody(BaseModel):
    daily_ai_jobs_limit: Optional[int] = Field(default=None, ge=1, le=10000)
    storage_bytes_limit: Optional[int] = Field(default=None, ge=1024, le=10_000_000_000)
    daily_rfqs_limit: Optional[int] = Field(default=None, ge=1, le=10000)
    alert_threshold_pct: Optional[int] = Field(default=None, ge=10, le=100)


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    organization_id: uuid.UUID
    kind: str
    title: str
    body: str
    translation_language: str | None = None
    original_title: str | None = None
    original_body: str | None = None
    link_url: Optional[str] = None
    is_read: bool
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: Optional[uuid.UUID] = None
    actor_org_id: Optional[uuid.UUID] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    request_id: Optional[str] = None
    metadata_json: dict[str, Any]
    created_at: datetime


class AnalyticsEventCreate(BaseModel):
    event_name: str = Field(
        pattern="^(search_executed|shortlist_exported|rfq_created|quote_submitted|order_agreed|page_viewed|registration_completed|onboarding_completed|shortlist_saved|research_completed)$"
    )
    session_anonymous_id: str = Field(default="anon", min_length=2, max_length=120)
    category_slug: Optional[str] = Field(default=None, max_length=80)
    country_code: Optional[str] = Field(default=None, max_length=80)
    consent_granted: bool = False
    properties_json: dict[str, Any] = Field(default_factory=dict)


class DataRequestCreate(BaseModel):
    request_type: str = Field(pattern="^(export|deletion|correction)$")
    reason: Optional[str] = Field(default=None, max_length=1000)
    password: Optional[str] = Field(default=None, max_length=128, repr=False)


class DataRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    organization_id: uuid.UUID
    request_type: str
    status: str
    reason: Optional[str] = None
    retention_notice: Optional[str] = None
    export_payload_json: Optional[dict[str, Any]] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
