"""Private, durable market observation monitors."""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TradeOpportunityMonitor(Base):
    __tablename__ = "trade_opportunity_monitors"
    __table_args__ = (
        CheckConstraint("status IN ('active','paused')", name="ck_trade_opportunity_monitor_status"),
        Index("ix_trade_opportunity_monitor_due", "status", "next_at"),
        Index("ix_trade_opportunity_monitor_owner", "organization_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    interval_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    refresh_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_public_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)


class TradeOpportunityAccess(Base):
    __tablename__ = "trade_opportunity_access"
    __table_args__ = (
        UniqueConstraint("organization_id", "hs", "origin", "market", name="uq_trade_opportunity_access"),
        CheckConstraint("constraint_level IN ('low','moderate','high')", name="ck_trade_opportunity_access_level"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    reviewed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    hs: Mapped[str] = mapped_column(String(6), nullable=False)
    origin: Mapped[str] = mapped_column(String(2), nullable=False)
    market: Mapped[str] = mapped_column(String(2), nullable=False)
    constraint_level: Mapped[str] = mapped_column(String(12), nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    reviewed_on: Mapped[date] = mapped_column(Date, nullable=False)

