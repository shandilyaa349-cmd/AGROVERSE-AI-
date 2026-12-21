"""Durable private trade opportunity monitors."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "e9f0a1b2c3d4"
down_revision = "a7c9e1f3b5d8"
branch_labels = None
depends_on = None


def upgrade():
    u = postgresql.UUID(as_uuid=True)
    op.create_table("trade_opportunity_monitors",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("interval_hours", sa.Integer(), nullable=False),
        sa.Column("refresh_public", sa.Boolean(), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_checked", sa.DateTime(timezone=True)),
        sa.Column("last_public_at", sa.DateTime(timezone=True)),
        sa.Column("fingerprint", sa.String(64)),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active','paused')", name="ck_trade_opportunity_monitor_status"))
    op.create_index("ix_trade_opportunity_monitor_due", "trade_opportunity_monitors", ["status", "next_at"])
    op.create_index("ix_trade_opportunity_monitor_owner", "trade_opportunity_monitors", ["organization_id", "user_id"])
    op.execute("ALTER TABLE trade_opportunity_monitors ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE trade_opportunity_monitors FORCE ROW LEVEL SECURITY")
    predicate = "(current_setting('app.bypass_rls',true)='true' OR (organization_id::text=current_setting('app.current_org_id',true) AND user_id::text=current_setting('app.current_user_id',true)))"
    op.execute(f"CREATE POLICY trade_opportunity_monitor_owner ON trade_opportunity_monitors USING {predicate} WITH CHECK {predicate}")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON trade_opportunity_monitors TO {role}; END IF; END $$""")
    op.create_table("trade_opportunity_access",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewed_by", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hs", sa.String(6), nullable=False), sa.Column("origin", sa.String(2), nullable=False),
        sa.Column("market", sa.String(2), nullable=False), sa.Column("constraint_level", sa.String(12), nullable=False),
        sa.Column("source_url", sa.String(500), nullable=False), sa.Column("note", sa.String(500), nullable=False),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.UniqueConstraint("organization_id", "hs", "origin", "market", name="uq_trade_opportunity_access"),
        sa.CheckConstraint("constraint_level IN ('low','moderate','high')", name="ck_trade_opportunity_access_level"))
    op.execute("ALTER TABLE trade_opportunity_access ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE trade_opportunity_access FORCE ROW LEVEL SECURITY")
    predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
    op.execute(f"CREATE POLICY trade_opportunity_access_tenant ON trade_opportunity_access USING {predicate} WITH CHECK {predicate}")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON trade_opportunity_access TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("trade_opportunity_access")
    op.drop_table("trade_opportunity_monitors")

