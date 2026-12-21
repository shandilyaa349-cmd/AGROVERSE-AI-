"""Routing policies, private comparisons and detailed usage reservations."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d7e8f9012345"
down_revision = "c6d7e8f90123"
branch_labels = None
depends_on = None


def upgrade():
    u = postgresql.UUID(as_uuid=True)
    op.add_column("ai_provider_calls", sa.Column("input_tokens", sa.Integer()))
    op.add_column("ai_provider_calls", sa.Column("output_tokens", sa.Integer()))
    op.add_column("ai_provider_calls", sa.Column("actual_cost_usd", sa.Float()))
    op.add_column("ai_provider_calls", sa.Column("request_type", sa.String(32), nullable=False, server_default="chat"))
    def org():
        return sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    op.create_table("ai_routing_settings", org(), sa.Column("config", postgresql.JSONB(), nullable=False),
                    sa.PrimaryKeyConstraint("organization_id"))
    op.create_table("ai_comparisons", sa.Column("id", u, primary_key=True), org(),
        sa.Column("user_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_key", sa.String(80), nullable=False), sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("question", sa.String(4000), nullable=False),
        sa.Column("results", postgresql.JSONB(), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("preferred", sa.String(200)), sa.Column("saved", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", "request_key", name="uq_ai_comparison_request"))
    op.create_index("ix_ai_comparisons_org", "ai_comparisons", ["organization_id", "created_at"])
    for table in ("ai_routing_settings", "ai_comparisons"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("ai_comparisons")
    op.drop_table("ai_routing_settings")
    for column in ("request_type", "actual_cost_usd", "output_tokens", "input_tokens"):
        op.drop_column("ai_provider_calls", column)
