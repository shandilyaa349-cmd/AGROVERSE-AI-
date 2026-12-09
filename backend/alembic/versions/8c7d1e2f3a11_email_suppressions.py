"""add transactional email suppression records

Revision ID: 8c7d1e2f3a11
Revises: 7b9a3f1c2d10
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "8c7d1e2f3a11"
down_revision: Union[str, None] = "7b9a3f1c2d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "email_suppressions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("normalized_email", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_event_id", sa.String(length=180), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_email", name="uq_email_suppression_email"),
    )
    op.create_index(
        "ix_email_suppressions_reason_created",
        "email_suppressions",
        ["reason", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_email_suppressions_reason_created", table_name="email_suppressions")
    op.drop_table("email_suppressions")
