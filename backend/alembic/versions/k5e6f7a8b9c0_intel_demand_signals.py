"""Create intel_demand_signals table for active purchasing demand and runtime role grants.

Revision ID: k5e6f7a8b9c0
Revises: j4d5e6f7a8b9
"""

import sqlalchemy as sa

from alembic import op

revision = "k5e6f7a8b9c0"
down_revision = "j4d5e6f7a8b9"
branch_labels = None
depends_on = None

RUNTIME_ROLES = ("agroverse", "agroverse_runtime", "agroverse_test")


def upgrade() -> None:
    op.create_table(
        "intel_demand_signals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_name", sa.String(length=160), nullable=False),
        sa.Column("buyer_name", sa.String(length=240), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("product", sa.String(length=120), nullable=True),
        sa.Column("hs_code", sa.String(length=16), nullable=True),
        sa.Column("quantity_text", sa.String(length=120), nullable=True),
        sa.Column("destination_country", sa.String(length=8), nullable=True),
        sa.Column("deadline", sa.String(length=64), nullable=True),
        sa.Column("source_url", sa.String(length=600), nullable=False),
        sa.Column("verification_state", sa.String(length=24), nullable=False, server_default="unverified"),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("source_type", "product", "hs_code", "destination_country", "source_url"):
        op.create_index(f"ix_intel_demand_signals_{col}", "intel_demand_signals", [col])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for role in RUNTIME_ROLES:
            op.execute(
                f"""DO $$ BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON intel_demand_signals TO {role};
                    END IF;
                END $$"""
            )


def downgrade() -> None:
    op.drop_table("intel_demand_signals")
