"""Private research reports and version history."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "f1b2c3d4e5a6"
down_revision = "e9f0a1b2c3d4"
branch_labels = None
depends_on = None


def upgrade():
    u = postgresql.UUID(as_uuid=True)
    j = postgresql.JSONB()
    op.create_table("research_reports",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("commodity", sa.String(100), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("template", sa.String(60), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("sections", j, nullable=False), sa.Column("sources", j, nullable=False),
        sa.Column("grants", j, nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft','finalized')", name="ck_research_report_status"))
    op.create_index("ix_research_report_org_updated", "research_reports", ["organization_id", "updated_at"])
    op.create_table("research_report_versions",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("report_id", u, sa.ForeignKey("research_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", u, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("snapshot", j, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_report_version_org_report", "research_report_versions",
                    ["organization_id", "report_id", "version"])
    op.create_table("research_report_templates",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("visibility", sa.String(20), nullable=False),
        sa.Column("sections", j, nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("visibility IN ('private','organization')", name="ck_report_template_visibility"))
    op.create_index("ix_research_report_templates_organization_id", "research_report_templates", ["organization_id"])
    for table in ("research_reports", "research_report_versions", "research_report_templates"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("research_report_templates")
    op.drop_table("research_report_versions")
    op.drop_table("research_reports")
