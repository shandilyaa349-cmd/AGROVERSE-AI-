"""Add tenant-scoped, content-bound agent approval requests."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c9d0e1f2a3b4"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("monitor_runs", sa.Column("job_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("research_jobs.id", ondelete="SET NULL"), nullable=True))
    op.create_unique_constraint("uq_monitor_run_job", "monitor_runs", ["job_id"])
    op.create_table(
        "agent_approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action_type", sa.String(30), nullable=False),
        sa.Column("target_id", sa.String(120), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("action_type IN ('outreach_draft', 'mcp_call')", name="ck_agent_approval_action"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'superseded', 'consumed')", name="ck_agent_approval_status"),
    )
    op.create_index("ix_agent_approval_org_status", "agent_approval_requests", ["organization_id", "status", "created_at"])
    op.create_index("ix_agent_approval_target", "agent_approval_requests", ["organization_id", "action_type", "target_id"])
    op.execute("ALTER TABLE agent_approval_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_approval_requests FORCE ROW LEVEL SECURITY")
    predicate = """current_setting('app.bypass_rls', true) = 'true' OR
        organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')"""
    op.execute(f"CREATE POLICY agent_approval_org ON agent_approval_requests FOR ALL USING ({predicate}) WITH CHECK ({predicate})")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON agent_approval_requests TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("agent_approval_requests")
    op.drop_constraint("uq_monitor_run_job", "monitor_runs", type_="unique")
    op.drop_column("monitor_runs", "job_id")
