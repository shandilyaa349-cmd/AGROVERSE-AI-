"""Add operational alerts and protect the audit trail from runtime mutation."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "8f2b4d6a901c"
down_revision = "7e4a91c2f806"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "operational_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(100), nullable=False, unique=True),
        sa.Column("component", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("summary", sa.String(240), nullable=False),
        sa.Column("occurrences", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("acknowledged_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.CheckConstraint("severity IN ('warning','critical')", name="ck_operational_alert_severity"),
    )
    op.execute("ALTER TABLE operational_alerts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operational_alerts FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY operational_alert_admin ON operational_alerts FOR ALL USING
        (current_setting('app.bypass_rls', true) = 'true' OR current_setting('app.current_role', true) = 'admin')
        WITH CHECK (current_setting('app.bypass_rls', true) = 'true' OR current_setting('app.current_role', true) = 'admin')""")
    op.create_index("ix_audit_created_id", "audit_logs", ["created_at", "id"])
    op.create_index("ix_research_status_created", "research_jobs", ["status", "created_at"])
    op.create_index("ix_users_created", "users", ["created_at"])
    op.execute("""CREATE FUNCTION protect_audit_log() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF current_setting('app.audit_maintenance', true) = 'true'
          AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid = 'audit_logs'::regclass), 'MEMBER') THEN
          RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END IF;
        RAISE EXCEPTION 'Audit records are append only';
      END $$""")
    op.execute("CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION protect_audit_log()")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON operational_alerts TO {role};
          REVOKE UPDATE, DELETE ON audit_logs FROM {role}; END IF; END $$""")


def downgrade():
    op.execute("DROP TRIGGER audit_append_only ON audit_logs")
    op.execute("DROP FUNCTION protect_audit_log()")
    op.drop_index("ix_users_created", table_name="users")
    op.drop_index("ix_research_status_created", table_name="research_jobs")
    op.drop_index("ix_audit_created_id", table_name="audit_logs")
    op.drop_table("operational_alerts")
