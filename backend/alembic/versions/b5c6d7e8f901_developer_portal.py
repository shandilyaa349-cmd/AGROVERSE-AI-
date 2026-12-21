"""Organization-scoped developer portal and isolated sandbox."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "b5c6d7e8f901"
down_revision = "a4b5c6d7e8f9"
branch_labels = None
depends_on = None

def upgrade():
    U = postgresql.UUID(as_uuid=True)
    def org():
        return sa.Column("organization_id", U, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    def ident():
        return sa.Column("id", U, primary_key=True)
    def stamp(name, nullable=False):
        return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)
    op.create_table("developer_apps", ident(), org(), sa.Column("name", sa.String(100), nullable=False), stamp("created_at"))
    op.create_table("developer_keys", ident(), org(),
        sa.Column("app_id", U, sa.ForeignKey("developer_apps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", U, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False), sa.Column("prefix", sa.String(32), nullable=False, unique=True),
        sa.Column("secret_hash", sa.String(64), nullable=False), sa.Column("environment", sa.String(12), nullable=False),
        sa.Column("scopes", postgresql.JSONB(), nullable=False), sa.Column("requests_per_minute", sa.Integer()),
        stamp("expires_at"), stamp("revoked_at", True),
        stamp("last_used_at", True), stamp("created_at"))
    op.create_table("developer_windows", org(), sa.Column("subject", sa.String(80), nullable=False),
        sa.Column("minute", sa.Integer(), nullable=False), sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "subject", "minute"))
    op.create_table("developer_policies", sa.Column("organization_id", U,
        sa.ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("requests_per_minute", sa.Integer(), nullable=False),
        sa.CheckConstraint("requests_per_minute > 0", name="ck_developer_policy_limit"))
    op.create_table("developer_requests", ident(), org(),
        sa.Column("key_id", U, sa.ForeignKey("developer_keys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("endpoint", sa.String(160), nullable=False), sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False), stamp("created_at"))
    op.create_table("developer_sandbox_rfqs", ident(), org(),
        sa.Column("app_id", U, sa.ForeignKey("developer_apps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False), sa.Column("payload", postgresql.JSONB(), nullable=False),
        stamp("created_at"), sa.UniqueConstraint("app_id", "idempotency_key", name="uq_sandbox_rfq_idempotency"))
    op.create_table("developer_sandbox_research", ident(), org(),
        sa.Column("app_id", U, sa.ForeignKey("developer_apps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False), sa.Column("topic", sa.String(100), nullable=False),
        stamp("created_at"), sa.UniqueConstraint("app_id", "idempotency_key", name="uq_sandbox_research_idempotency"))
    tables = ("developer_apps", "developer_keys", "developer_windows", "developer_policies", "developer_requests", "developer_sandbox_rfqs", "developer_sandbox_research")
    for table in tables:
        op.create_index("ix_" + table + "_org", table, ["organization_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
              GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")

def downgrade():
    for table in ("developer_sandbox_research", "developer_sandbox_rfqs", "developer_requests", "developer_policies", "developer_windows", "developer_keys", "developer_apps"):
        op.drop_table(table)

