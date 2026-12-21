"""Private agricultural document processing and review."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision = "a8d2f4c6e901"
down_revision = "f1b2c3d4e5a6"
branch_labels = None
depends_on = None


def upgrade():
    u, j, dt = pg.UUID(as_uuid=True), pg.JSONB(), sa.DateTime(timezone=True)
    op.create_table("intelligence_documents",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", u, sa.ForeignKey("stored_files.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("ask_document_id", u, sa.ForeignKey("ask_documents.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(40), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("progress_stage", sa.String(24), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False), sa.Column("pages", j, nullable=False),
        sa.Column("extracted", j, nullable=False), sa.Column("reviewed", j), sa.Column("history", j, nullable=False),
        sa.Column("warnings", j, nullable=False), sa.Column("error", sa.String(300)),
        sa.Column("attempts", sa.Integer, nullable=False), sa.Column("lease_token", u),
        sa.Column("lease_expires_at", dt), sa.Column("version", sa.Integer, nullable=False),
        sa.Column("reviewer_id", u, sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("reviewed_at", dt),
        sa.Column("created_at", dt, nullable=False), sa.Column("updated_at", dt, nullable=False),
        sa.CheckConstraint("status IN ('queued','processing','ready_for_review','needs_correction','approved','rejected','failed')",
                           name="ck_intelligence_document_status"))
    op.create_index("ix_intelligence_document_queue", "intelligence_documents", ["status", "lease_expires_at"])
    op.create_index("ix_intelligence_document_owner", "intelligence_documents", ["organization_id", "owner_id", "created_at"])
    op.create_table("intelligence_document_links",
        sa.Column("id", u, primary_key=True),
        sa.Column("organization_id", u, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", u, sa.ForeignKey("intelligence_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("record_type", sa.String(30), nullable=False), sa.Column("record_id", u, nullable=False),
        sa.Column("snapshot", j, nullable=False), sa.Column("confirmed", sa.Boolean, nullable=False),
        sa.Column("actor_id", u, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", dt, nullable=False),
        sa.UniqueConstraint("document_id", "record_type", "record_id", name="uq_intelligence_link"))
    for table in ("intelligence_documents", "intelligence_document_links"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = "(current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))"
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("intelligence_document_links")
    op.drop_table("intelligence_documents")
