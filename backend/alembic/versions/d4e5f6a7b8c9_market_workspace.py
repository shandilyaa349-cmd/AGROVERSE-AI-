"""Add tenant-owned market workspace entries."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_workspace_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('lane', 'report', 'preview')", name="ck_market_workspace_kind"),
    )
    op.create_index("ix_market_workspace_org_kind_created", "market_workspace_entries",
                    ["organization_id", "kind", "created_at"])
    op.execute("ALTER TABLE market_workspace_entries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE market_workspace_entries FORCE ROW LEVEL SECURITY")
    predicate = """current_setting('app.bypass_rls', true) = 'true'
        OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')"""
    op.execute(f"CREATE POLICY market_workspace_tenant ON market_workspace_entries FOR ALL "
               f"USING ({predicate}) WITH CHECK ({predicate})")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON market_workspace_entries TO {role};
            END IF;
        END $$""")


def downgrade() -> None:
    op.drop_table("market_workspace_entries")
