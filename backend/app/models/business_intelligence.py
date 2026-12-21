"""Private BI preferences, acknowledgements and durable local summaries."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def now():
    return datetime.now(UTC)


class BIArtifact(Base):
    __tablename__ = "bi_artifacts"
    __table_args__ = (
        CheckConstraint("kind IN ('view','alert','schedule','run')", name="ck_bi_kind"),
        CheckConstraint("visibility IN ('private','organization')", name="ck_bi_visibility"),
        CheckConstraint("status IN ('active','paused','finished','completed','acknowledged')", name="ck_bi_status"),
        UniqueConstraint("organization_id", "user_id", "kind", "key", name="uq_bi_artifact_key"),
        Index("ix_bi_due", "kind", "status", "next_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(160))
    visibility: Mapped[str] = mapped_column(String(20), default="private")
    status: Mapped[str] = mapped_column(String(20), default="active")
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interval_minutes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
