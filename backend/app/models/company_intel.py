"""Persistent PostgreSQL models for the Autonomous Company Intelligence Engine."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IntelCompany(Base):
    __tablename__ = "intel_companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    country: Mapped[str | None] = mapped_column(String(4), nullable=True, index=True)
    jurisdiction: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role_hint: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, default="external")
    registration_number: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    lei: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    cik: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    iec: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    gstin: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    apeda_rcmc: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    entity_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified", index=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    public_emails: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    public_phones: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    commodities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    identifiers: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    raw_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    evidence: Mapped[list[IntelEvidence]] = relationship(
        back_populates="company", cascade="all, delete-orphan", lazy="selectin"
    )


class IntelEvidence(Base):
    __tablename__ = "intel_evidence"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    url: Mapped[str] = mapped_column(String(600), nullable=False)
    license_note: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    snippet: Mapped[str] = mapped_column(Text, nullable=False, default="")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    company: Mapped[IntelCompany] = relationship(back_populates="evidence")


class IntelResearchJob(Base):
    __tablename__ = "intel_research_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    query: Mapped[str] = mapped_column(String(240), nullable=False)
    country: Mapped[str | None] = mapped_column(String(4), nullable=True)
    product: Mapped[str | None] = mapped_column(String(120), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    role_hint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", index=True)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    ai_summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    worker_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    use_ollama_summary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class IntelProviderRun(Base):
    __tablename__ = "intel_provider_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    provider_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    query_text: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elapsed_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    from_cache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)


class IntelDemandSignal(Base):
    __tablename__ = "intel_demand_signals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private", index=True)  # public | private | quarantined
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # public_procurement | internal_rfq | trade_notice
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    buyer_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    product: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    hs_code: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    quantity_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    destination_country: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    deadline: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_url: Mapped[str] = mapped_column(String(600), nullable=False, index=True)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
