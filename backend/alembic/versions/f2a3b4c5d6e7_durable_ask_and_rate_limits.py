"""Durable ASK dispatch leases and shared API rate-limit windows.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
"""

import sqlalchemy as sa

from alembic import op

revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_jobs", sa.Column("execution_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("research_jobs", sa.Column("lease_token", sa.UUID(), nullable=True))
    op.add_column("research_jobs", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("research_jobs", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_research_jobs_dispatch", "research_jobs", ["status", "next_attempt_at", "lease_expires_at"])
    op.create_table(
        "api_rate_limit_windows",
        sa.Column("bucket", sa.String(40), primary_key=True),
        sa.Column("identity_hash", sa.String(64), primary_key=True),
        sa.Column("window_start", sa.BigInteger(), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_api_rate_limit_windows_expires_at", "api_rate_limit_windows", ["expires_at"])
    if op.get_bind().dialect.name == "postgresql":
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON api_rate_limit_windows TO {role};
                END IF;
            END $$""")


def downgrade() -> None:
    op.drop_index("ix_api_rate_limit_windows_expires_at", table_name="api_rate_limit_windows")
    op.drop_table("api_rate_limit_windows")
    op.drop_index("ix_research_jobs_dispatch", table_name="research_jobs")
    for name in ("next_attempt_at", "lease_expires_at", "lease_token", "execution_attempts"):
        op.drop_column("research_jobs", name)
