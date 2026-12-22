"""Company, agricultural product, saved lead, and aggregate analytics event models."""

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
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint("company_type IN ('buyer', 'supplier', 'both')", name="ck_company_type"),
        CheckConstraint(
            "verification_status IN ('unverified', 'pending', 'verified', 'rejected')",
            name="ck_company_verification_status",
        ),
        CheckConstraint(
            "moderation_status IN ('pending', 'approved', 'suspended')",
            name="ck_company_moderation_status",
        ),
        Index("ix_companies_country_status", "country", "moderation_status", "verification_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    legal_name: Mapped[str] = mapped_column(String(220), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    company_type: Mapped[str] = mapped_column(String(20), nullable=False, default="supplier")
    country: Mapped[str] = mapped_column(String(80), nullable=False, default="India", index=True)
    state_province: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    primary_categories: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    export_markets: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    website: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    public_contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    public_contact_phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    show_contact_publicly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    show_public_rfqs: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    iec_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    gstin_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    apeda_rcmc_number: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unverified", index=True)
    moderation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    organization = relationship("Organization", back_populates="company")
    products = relationship("Product", back_populates="company", cascade="all, delete-orphan")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("moq > 0", name="ck_product_moq_positive"),
        CheckConstraint("available_quantity IS NULL OR available_quantity >= 0", name="ck_product_available_quantity"),
        CheckConstraint("gst_rate_percent IS NULL OR gst_rate_percent BETWEEN 0 AND 100", name="ck_product_gst_rate"),
        CheckConstraint("lead_time_days IS NULL OR lead_time_days BETWEEN 0 AND 3650", name="ck_product_lead_time"),
        CheckConstraint(
            "availability_status IN ('in_stock', 'seasonal', 'made_to_order', 'out_of_stock')",
            name="ck_product_availability",
        ),
        CheckConstraint(
            "moderation_status IN ('pending', 'approved', 'rejected')",
            name="ck_product_moderation",
        ),
        Index("ix_products_search", "category_slug", "origin_country", "hs_code", "moderation_status"),
        Index("ix_products_category_newest", "category_slug", "moderation_status", text("created_at DESC"), "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    category_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    hs_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    variety_grade: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    origin_country: Mapped[str] = mapped_column(String(80), nullable=False, default="India", index=True)
    origin_state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    destination_markets: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    moq: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("1.000"))
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="MT")
    price_min_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    price_max_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    available_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    gst_rate_percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    incoterm: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    incoterms_edition: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    named_place: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    lead_time_days: Mapped[Optional[int]] = mapped_column(nullable=True)
    payment_terms: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    availability_status: Mapped[str] = mapped_column(String(30), nullable=False, default="in_stock", index=True)
    harvest_season: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    packaging_details: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    certifications: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    moderation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    company = relationship("Company", back_populates="products")


class SavedLead(Base):
    __tablename__ = "saved_leads"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", "target_type", "target_id", name="uq_saved_lead"),
        CheckConstraint(
            "target_type IN ('company', 'product', 'rfq', 'observation')",
            name="ck_saved_lead_target_type",
        ),
        CheckConstraint(
            "status IN ('shortlisted', 'contacted', 'evaluating', 'archived')",
            name="ck_saved_lead_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="shortlisted", index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"
    __table_args__ = (Index("ix_analytics_event_name_created", "event_name", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    session_anonymous_id: Mapped[str] = mapped_column(String(120), nullable=False)
    category_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    country_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    consent_granted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    properties_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
