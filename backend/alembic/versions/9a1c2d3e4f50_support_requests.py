"""Add private support requests with tenant isolation."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "9a1c2d3e4f50"
down_revision = "8f2b4d6a901c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "support_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic", sa.String(30), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reply", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('open','in_review','resolved')", name="ck_support_status"),
    )
    op.create_index("ix_support_requests_organization_id", "support_requests", ["organization_id"])
    op.create_index("ix_support_requests_user_id", "support_requests", ["user_id"])
    op.execute("ALTER TABLE support_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE support_requests FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY support_private ON support_requests FOR ALL USING (
      current_setting('app.bypass_rls', true) = 'true' OR
      (organization_id::text = current_setting('app.current_org_id', true) AND user_id::text = current_setting('app.current_user_id', true))
    ) WITH CHECK (current_setting('app.bypass_rls', true) = 'true' OR
      (organization_id::text = current_setting('app.current_org_id', true) AND user_id::text = current_setting('app.current_user_id', true)))""")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON support_requests TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("support_requests")
