"""Add tenant-scoped BI artifacts."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision = "b9e3a5d7f012"
down_revision = "a8d2f4c6e901"
branch_labels = None
depends_on = None


def upgrade():
    u, dt = pg.UUID(as_uuid=True), sa.DateTime(timezone=True)
    op.drop_constraint("ck_research_job_type", "research_jobs", type_="check")
    op.create_check_constraint("ck_research_job_type", "research_jobs",
        "job_type IN ('buyer_discovery','supplier_discovery','trade_flow_sync','rfq_matching',"
        "'ask_auto','ask_agent','ask_search','ask_fetch','ask_browser','ask_monitor','ask_research','ask_datasets','bi_summary')")
    op.create_table("bi_artifacts",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("key", sa.String(120), nullable=False),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("visibility", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("data", pg.JSONB(), nullable=False),
        sa.Column("next_at", dt), sa.Column("interval_minutes", sa.Integer()),
        sa.Column("created_at", dt, nullable=False), sa.Column("updated_at", dt, nullable=False),
        sa.CheckConstraint("kind IN ('view','alert','schedule','run')", name="ck_bi_kind"),
        sa.CheckConstraint("visibility IN ('private','organization')", name="ck_bi_visibility"),
        sa.CheckConstraint("status IN ('active','paused','finished','completed','acknowledged')", name="ck_bi_status"),
        sa.UniqueConstraint("organization_id", "user_id", "kind", "key", name="uq_bi_artifact_key"))
    op.create_index("ix_bi_artifacts_organization_id", "bi_artifacts", ["organization_id"])
    op.create_index("ix_bi_due", "bi_artifacts", ["kind", "status", "next_at"])
    op.execute("ALTER TABLE bi_artifacts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE bi_artifacts FORCE ROW LEVEL SECURITY")
    predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
    op.execute(f"CREATE POLICY bi_artifacts_tenant ON bi_artifacts USING {predicate} WITH CHECK {predicate}")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON bi_artifacts TO {role}; END IF; END $$""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM research_jobs WHERE job_type='bi_summary') THEN
        RAISE EXCEPTION 'Retain or archive BI summary jobs before downgrading'; END IF; END $$""")
    op.drop_table("bi_artifacts")
    op.drop_constraint("ck_research_job_type", "research_jobs", type_="check")
    op.create_check_constraint("ck_research_job_type", "research_jobs",
        "job_type IN ('buyer_discovery','supplier_discovery','trade_flow_sync','rfq_matching',"
        "'ask_auto','ask_agent','ask_search','ask_fetch','ask_browser','ask_monitor','ask_research','ask_datasets')")
