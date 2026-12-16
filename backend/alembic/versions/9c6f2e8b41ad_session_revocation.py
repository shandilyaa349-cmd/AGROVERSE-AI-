"""Bind access tokens to revocable sessions and store webhook replay receipts.

Revision ID: 9c6f2e8b41ad
Revises: e5f6a7b8c9d0
"""

import sqlalchemy as sa

from alembic import op

revision = "9c6f2e8b41ad"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("refresh_tokens", sa.Column("session_id", sa.String(64), nullable=True))
    op.execute("UPDATE refresh_tokens SET session_id = token_jti WHERE session_id IS NULL")
    op.alter_column("refresh_tokens", "session_id", nullable=False)
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"])
    op.create_table(
        "webhook_receipts",
        sa.Column("provider", sa.String(40), primary_key=True),
        sa.Column("event_hash", sa.String(64), primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("webhook_receipts")
    op.drop_index("ix_refresh_tokens_session_id", table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "session_id")
