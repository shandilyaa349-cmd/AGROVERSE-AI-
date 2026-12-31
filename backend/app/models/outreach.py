"""Persisted, agriculture-focused sales and outreach workspace models.

These models intentionally keep research evidence, CRM state, campaigns, replies,
and outbound drafts separate.  Outbound drafts cannot be sent unless a user has
approved the exact single-recipient message and the contact has a verified,
opted-in address.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


CANONICAL_LIFECYCLE_STAGES: tuple[str, ...] = (
    "DISCOVERED",
    "EVIDENCE_CHECKED",
    "CONTACTED",
    "REPLIED",
    "QUALIFIED",
    "RFQ_RECEIVED",
    "NEGOTIATION",
    "ORDER_CONFIRMED",
    "REPEAT_CUSTOMER",
)

LEGACY_TO_LIFECYCLE_STAGE: dict[str, str] = {
    "new": "DISCOVERED",
    "researched": "EVIDENCE_CHECKED",
    "ready": "EVIDENCE_CHECKED",
    "drafted": "EVIDENCE_CHECKED",
    "contacted": "CONTACTED",
    "replied": "REPLIED",
    "meeting": "QUALIFIED",
    "won": "ORDER_CONFIRMED",
    "lost": "DISCOVERED",
}


def map_legacy_stage_to_lifecycle(stage: str) -> str:
    """Deterministically map a legacy outreach prospect stage to a canonical lifecycle stage.

    Directory listings and pre-contact stages ('new', 'researched', 'ready', 'drafted')
    are never auto-promoted to buying intent ('RFQ_RECEIVED' or later).
    Unknown or empty stage values fall back to 'DISCOVERED'.
    """
    if not isinstance(stage, str):
        return "DISCOVERED"
    normalized = stage.strip().lower()
    return LEGACY_TO_LIFECYCLE_STAGE.get(normalized, "DISCOVERED")


class OutreachProspect(Base):
    __tablename__ = "outreach_prospects"
    __table_args__ = (
        CheckConstraint("role IN ('buyer', 'supplier', 'unknown')", name="ck_outreach_prospect_role"),
        CheckConstraint(
            "contact_status IN ('unknown', 'verified', 'risky', 'invalid')",
            name="ck_outreach_prospect_contact_status",
        ),
        CheckConstraint(
            "stage IN ('new', 'researched', 'ready', 'drafted', 'contacted', 'replied', 'meeting', 'won', 'lost')",
            name="ck_outreach_prospect_stage",
        ),
        CheckConstraint(
            "lifecycle_stage IN ("
            "'DISCOVERED', 'EVIDENCE_CHECKED', 'CONTACTED', 'REPLIED', "
            "'QUALIFIED', 'RFQ_RECEIVED', 'NEGOTIATION', 'ORDER_CONFIRMED', 'REPEAT_CUSTOMER')",
            name="ck_outreach_prospect_lifecycle_stage",
        ),
        UniqueConstraint("organization_id", "source_company_id", name="uq_outreach_prospect_source_company"),
        UniqueConstraint(
            "organization_id",
            "source_intel_company_id",
            name="uq_outreach_prospect_source_intel_company",
        ),
        Index("ix_outreach_prospects_org_stage", "organization_id", "stage"),
        Index("ix_outreach_prospects_org_lifecycle_stage", "organization_id", "lifecycle_stage"),
        Index("ix_outreach_prospects_org_email", "organization_id", "normalized_email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_company_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    source_intel_company_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("intel_companies.id", ondelete="SET NULL"), nullable=True
    )
    source_job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_jobs.id", ondelete="SET NULL"), nullable=True
    )
    company_name: Mapped[str] = mapped_column(String(220), nullable=False)
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    category_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    hs_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    contact_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    contact_title: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    normalized_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    verification_source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    verification_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    opt_in_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    opt_in_basis: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    lifecycle_stage: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="DISCOVERED",
        server_default="DISCOVERED",
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_researched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class OutreachEvidence(Base):
    __tablename__ = "outreach_evidence"
    __table_args__ = (
        Index("ix_outreach_evidence_org_prospect", "organization_id", "prospect_id"),
        Index("ix_outreach_evidence_source_url", "organization_id", "source_url"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False
    )
    source_job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_jobs.id", ondelete="SET NULL"), nullable=True
    )
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence_kind: Mapped[str] = mapped_column(String(60), nullable=False, default="company_profile")
    claim: Mapped[str] = mapped_column(String(500), nullable=False)
    excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
class OutreachCampaign(Base):
    __tablename__ = "outreach_campaigns"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'active', 'paused', 'completed')", name="ck_outreach_campaign_status"),
        Index("ix_outreach_campaigns_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    objective: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    product_context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    hs_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    destination_country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class OutreachMessageDraft(Base):
    __tablename__ = "outreach_message_drafts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'sent', 'rejected', 'failed')",
            name="ck_outreach_message_status",
        ),
        Index("ix_outreach_message_drafts_org_status", "organization_id", "status"),
        Index("ix_outreach_message_drafts_org_campaign_step", "organization_id", "campaign_step_id"),
        UniqueConstraint("organization_id", "dedupe_key", name="uq_outreach_message_dedupe"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_campaigns.id", ondelete="SET NULL"), nullable=True
    )
    campaign_step_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_campaign_steps.id", ondelete="SET NULL"), nullable=True
    )
    source_job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_jobs.id", ondelete="SET NULL"), nullable=True
    )
    recipient_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_approval")
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_used: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class OutreachReply(Base):
    __tablename__ = "outreach_replies"
    __table_args__ = (
        CheckConstraint("direction IN ('inbound', 'outbound')", name="ck_outreach_reply_direction"),
        CheckConstraint("status IN ('unread', 'needs_review', 'responded', 'closed', 'opted_out')", name="ck_outreach_reply_status"),
        Index("ix_outreach_replies_org_status", "organization_id", "status"),
        UniqueConstraint("organization_id", "external_message_id", name="uq_outreach_reply_external_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_campaigns.id", ondelete="SET NULL"), nullable=True
    )
    external_message_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), nullable=False, default="inbound")
    subject: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unread")
    source: Mapped[str] = mapped_column(String(80), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
class OutreachActivity(Base):
    __tablename__ = "outreach_activities"
    __table_args__ = (Index("ix_outreach_activities_org_created", "organization_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    prospect_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_prospects.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OutreachCampaignStep(Base):
    """An ordered, tenant-scoped step in an outreach campaign."""

    __tablename__ = "outreach_campaign_steps"
    __table_args__ = (
        CheckConstraint("step_type IN ('email', 'task', 'wait')", name="ck_outreach_campaign_step_type"),
        CheckConstraint("delay_days >= 0", name="ck_outreach_campaign_step_delay_days"),
        UniqueConstraint("campaign_id", "step_number", name="uq_outreach_campaign_step_order"),
        Index("ix_outreach_campaign_steps_org_campaign", "organization_id", "campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    step_type: Mapped[str] = mapped_column(String(20), nullable=False, default="email")
    delay_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    subject_template: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    body_template: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class OutreachApproval(Base):
    """Approval history for campaigns, steps, drafts, replies, and prospects."""

    __tablename__ = "outreach_approvals"
    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('campaign', 'campaign_step', 'message_draft', 'reply', 'prospect')",
            name="ck_outreach_approval_resource_type",
        ),
        CheckConstraint(
            "state IN ('pending', 'approved', 'rejected', 'withdrawn')",
            name="ck_outreach_approval_state",
        ),
        Index("ix_outreach_approvals_org_resource", "organization_id", "resource_type", "resource_id"),
        Index("ix_outreach_approvals_org_state", "organization_id", "state"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resource_type: Mapped[str] = mapped_column(String(30), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reviewed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class OutreachAuditEvent(Base):
    """Tenant-scoped audit trail for outreach state transitions."""

    __tablename__ = "outreach_audit_events"
    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('campaign', 'campaign_step', 'message_draft', 'reply', 'prospect', 'evidence', 'activity')",
            name="ck_outreach_audit_resource_type",
        ),
        Index(
            "ix_outreach_audit_org_resource_created",
            "organization_id",
            "resource_type",
            "resource_id",
            "created_at",
        ),
        Index("ix_outreach_audit_org_action_created", "organization_id", "action", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resource_type: Mapped[str] = mapped_column(String(30), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    previous_state: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_state: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    request_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

__all__ = [
    "CANONICAL_LIFECYCLE_STAGES",
    "LEGACY_TO_LIFECYCLE_STAGE",
    "map_legacy_stage_to_lifecycle",
    "OutreachProspect",
    "OutreachEvidence",
    "OutreachCampaign",
    "OutreachCampaignStep",
    "OutreachMessageDraft",
    "OutreachReply",
    "OutreachActivity",
    "OutreachApproval",
    "OutreachAuditEvent",
]
