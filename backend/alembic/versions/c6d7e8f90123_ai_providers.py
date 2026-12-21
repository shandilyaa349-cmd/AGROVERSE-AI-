"""Organization AI provider settings and usage reservations."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c6d7e8f90123"
down_revision = "b5c6d7e8f901"
branch_labels = None
depends_on = None


def upgrade():
    u = postgresql.UUID(as_uuid=True)
    def org():
        return sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    op.create_table("ai_provider_settings", org(),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("base_url", sa.String(250), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("last_status", sa.String(32), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.Column("catalog", postgresql.JSONB(), nullable=False),
        sa.Column("reviewed_vision", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "provider"),
        sa.CheckConstraint("daily_limit > 0", name="ck_ai_provider_daily_limit"))
    op.create_table("ai_provider_calls", sa.Column("id", u, primary_key=True), org(),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("total_tokens", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("estimated_cost_usd", sa.Float()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_ai_provider_calls_org", "ai_provider_calls", ["organization_id", "created_at"])
    for table in ("ai_provider_settings", "ai_provider_calls"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("ai_provider_calls")
    op.drop_table("ai_provider_settings")
