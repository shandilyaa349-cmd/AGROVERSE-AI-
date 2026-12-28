"""Organization billing records. No payment credentials or card data are stored."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def now():
    return datetime.now(UTC)


class BillingSubscription(Base):
    __tablename__ = "billing_subscriptions"
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[str] = mapped_column(String(30), default="free")
    status: Mapped[str] = mapped_column(String(20), default="active")
    interval: Mapped[str] = mapped_column(String(10), default="monthly")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancel_at_end: Mapped[bool] = mapped_column(default=False)
    overrides: Mapped[dict] = mapped_column(JSONB, default=dict)
    provider_ref: Mapped[str | None] = mapped_column(String(100), unique=True)
    payment_provider: Mapped[str] = mapped_column(String(20), default="simulated", server_default="simulated")
    stripe_customer_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    stripe_price_id: Mapped[str | None] = mapped_column(String(100))
    last_event_id: Mapped[str | None] = mapped_column(String(120))
    last_event_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(60))
    event_sequence: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class BillingUsage(Base):
    __tablename__ = "billing_usage"
    __table_args__ = (UniqueConstraint("organization_id", "operation_key", name="uq_billing_usage_operation"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    operation_key: Mapped[str] = mapped_column(String(120))
    metric: Mapped[str] = mapped_column(String(30), index=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    estimated_cost: Mapped[float | None] = mapped_column(Numeric(18, 6))
    actual_cost: Mapped[float | None] = mapped_column(Numeric(18, 6))
    cost_currency: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class BillingRecord(Base):
    __tablename__ = "billing_records"
    __table_args__ = (UniqueConstraint("organization_id", "operation_key", name="uq_billing_record_operation"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    operation_key: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BillingInvoice(Base):
    __tablename__ = "billing_invoices"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    number: Mapped[str] = mapped_column(String(60), unique=True)
    currency: Mapped[str] = mapped_column(String(3))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20))
    simulated: Mapped[bool] = mapped_column(default=True)
    line_items: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BillingWebhook(Base):
    __tablename__ = "billing_webhooks"
    event_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
