"""Trade intelligence, research jobs, trade observations, and outreach draft models."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResearchJob(Base):
    __tablename__ = "research_jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ("
            "'buyer_discovery', 'supplier_discovery', 'trade_flow_sync', 'rfq_matching', "
            "'ask_auto', 'ask_agent', 'ask_search', 'ask_fetch', 'ask_browser', "
            "'ask_monitor', 'ask_research', 'ask_datasets', 'bi_summary'"
            ")",
            name="ck_research_job_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled', 'partial')",
            name="ck_research_job_status",
        ),
        Index("ix_research_jobs_org_status", "organization_id", "status"),
        Index("ix_research_jobs_dispatch", "status", "next_attempt_at", "lease_expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ask_conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_type: Mapped[str] = mapped_column(String(40), nullable=False)
    mode: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    depth: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    query_params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    budget_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    usage_summary_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    provider_used: Mapped[str] = mapped_column(String(60), nullable=False, default="fallback")
    result_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    lease_token: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class TradeObservation(Base):
    __tablename__ = "trade_observations"
    __table_args__ = (
        CheckConstraint(
            "observation_type IN ('aggregate_trade_flow', 'opt_in_contact')",
            name="ck_trade_obs_type",
        ),
        Index("ix_trade_obs_hs_reporter", "hs_code", "reporter_country", "partner_country"),
        Index(
            "uq_trade_observations_aggregate_identity",
            "source_id",
            "dataset_id",
            "hs_code",
            "reporter_country",
            "partner_country",
            "period_label",
            "trade_flow",
            unique=True,
            postgresql_where=text("observation_type = 'aggregate_trade_flow'"),
            postgresql_nulls_not_distinct=True,
            sqlite_where=text("observation_type = 'aggregate_trade_flow'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Durable provenance fields.  These deliberately live beside the observation
    # rather than only in raw_payload so scheduled imports can be audited/queryable.
    source_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True, default="unknown")
    source_name: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(String(180), nullable=False, index=True, default="unknown")
    observation_type: Mapped[str] = mapped_column(String(40), nullable=False, default="aggregate_trade_flow")
    commodity_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    hs_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    reporter_country: Mapped[str] = mapped_column(String(80), nullable=False)
    partner_country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    trade_value_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    quantity_mt: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 3), nullable=True)
    quantity_unit: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    period_label: Mapped[str] = mapped_column(String(40), nullable=False)
    trade_flow: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    license_terms: Mapped[str] = mapped_column(String(255), nullable=False)
    license_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    provenance_url: Mapped[str] = mapped_column(String(300), nullable=False)
    is_public_aggregate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OutreachDraft(Base):
    __tablename__ = "outreach_drafts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'approved', 'sent', 'rejected')",
            name="ck_outreach_draft_status",
        ),
        Index("ix_outreach_drafts_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    target_company_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    rfq_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfqs.id", ondelete="SET NULL"), nullable=True
    )
    recipient_name: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_used: Mapped[str] = mapped_column(String(60), nullable=False, default="fallback")
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
