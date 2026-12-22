"""Add saved_leads.status and inquiry_threads read-tracking timestamps.

Revision ID: a1b2c3d4e5f7
Revises: f4b5c6d7e8f9
Create Date: 2026-12-14 17:20:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, Sequence[str], None] = "f4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "saved_leads",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="shortlisted"),
    )
    op.create_check_constraint(
        "ck_saved_lead_status",
        "saved_leads",
        "status IN ('shortlisted', 'contacted', 'evaluating', 'archived')",
    )
    op.create_index(op.f("ix_saved_leads_status"), "saved_leads", ["status"], unique=False)

    op.add_column(
        "inquiry_threads",
        sa.Column("buyer_last_read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "inquiry_threads",
        sa.Column("supplier_last_read_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("inquiry_threads", "supplier_last_read_at")
    op.drop_column("inquiry_threads", "buyer_last_read_at")

    op.drop_index(op.f("ix_saved_leads_status"), table_name="saved_leads")
    op.drop_constraint("ck_saved_lead_status", "saved_leads", type_="check")
    op.drop_column("saved_leads", "status")
