"""Versioned AI workspace definitions and durable workflow orchestration."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "a7c9e1f3b5d8"
down_revision = "d7e8f9012345"
branch_labels = None
depends_on = None


def upgrade():
    u = postgresql.UUID(as_uuid=True)
    j = postgresql.JSONB()
    def common():
        return [sa.Column("id", u, primary_key=True),
                sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
                sa.Column("user_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)]
    op.create_table("ai_workspace_definitions", *common(),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("name", sa.String(160), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("visibility", sa.String(20), nullable=False),
        sa.Column("config", j, nullable=False), sa.Column("revisions", j, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('agent','workflow','template')"),
        sa.CheckConstraint("status IN ('draft','saved','disabled')"),
        sa.CheckConstraint("visibility IN ('private','organization')"))
    op.create_index("ix_ai_workspace_def_org", "ai_workspace_definitions", ["organization_id", "kind"])
    op.create_table("ai_workspace_runs", *common(),
        sa.Column("definition_id", u, sa.ForeignKey("ai_workspace_definitions.id", ondelete="SET NULL")),
        sa.Column("request_key", sa.String(120), nullable=False), sa.Column("name", sa.String(160), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("snapshot", j, nullable=False),
        sa.Column("visibility", sa.String(20), nullable=False),
        sa.Column("steps", j, nullable=False), sa.Column("report", j),
        sa.Column("next_poll_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "request_key"),
        sa.CheckConstraint("status IN ('queued','running','waiting','completed','failed','cancelled')"),
        sa.CheckConstraint("visibility IN ('private','organization')"))
    op.create_index("ix_ai_workspace_run_org_user", "ai_workspace_runs", ["organization_id", "user_id", "created_at"])
    op.create_index("ix_ai_workspace_run_poll", "ai_workspace_runs", ["status", "next_poll_at"])
    op.create_table("ai_workspace_schedules", *common(),
        sa.Column("definition_id", u, sa.ForeignKey("ai_workspace_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inputs", j, nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("interval_minutes", sa.Integer()), sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.String(240)), sa.CheckConstraint("status IN ('active','paused','finished')"))
    op.create_index("ix_ai_workspace_schedule_due", "ai_workspace_schedules", ["status", "next_at"])
    op.create_table("ai_workspace_favorites", *common(), sa.Column("ref", sa.String(100), nullable=False),
                    sa.UniqueConstraint("organization_id", "user_id", "ref"))
    for table in ("ai_workspace_definitions", "ai_workspace_runs", "ai_workspace_schedules", "ai_workspace_favorites"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")
    op.drop_constraint("ck_agent_approval_action", "agent_approval_requests", type_="check")
    op.create_check_constraint("ck_agent_approval_action", "agent_approval_requests",
                               "action_type IN ('outreach_draft','mcp_call','workspace_action')")


def downgrade():
    # Existing workspace approvals must be retained until explicitly reviewed or removed.
    op.drop_constraint("ck_agent_approval_action", "agent_approval_requests", type_="check")
    op.create_check_constraint("ck_agent_approval_action", "agent_approval_requests",
                               "action_type IN ('outreach_draft','mcp_call')")
    for table in ("ai_workspace_favorites", "ai_workspace_schedules", "ai_workspace_runs", "ai_workspace_definitions"):
        op.drop_table(table)
