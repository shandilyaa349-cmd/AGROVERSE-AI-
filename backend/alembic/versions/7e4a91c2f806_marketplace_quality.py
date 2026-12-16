"""Record scoped verification reviews and marketplace quality cases."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "7e4a91c2f806"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("companies", sa.Column("show_public_rfqs", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("verification_records", sa.Column("public_source_url", sa.String(300)))
    op.add_column("verification_records", sa.Column("reviewed_at", sa.DateTime(timezone=True)))
    op.add_column("verification_records", sa.Column("registry_result_status", sa.String(20)))
    op.execute("""UPDATE verification_records v SET reviewed_at = verified_at
        WHERE reviewer_user_id IS NOT NULL AND verified_at IS NOT NULL AND EXISTS (
          SELECT 1 FROM verification_evidence e JOIN stored_files f ON f.id = e.file_id
          WHERE e.verification_record_id = v.id AND e.organization_id = v.organization_id
          AND f.organization_id = v.organization_id AND f.quarantine_status = 'clean')""")
    op.drop_constraint("ck_verification_status", "verification_records", type_="check")
    op.create_check_constraint("ck_verification_status", "verification_records",
                               "status IN ('pending','verified','rejected','expired','needs_clarification')")
    op.create_table(
        "marketplace_quality_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decision_notes", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("target_type IN ('company','product')", name="ck_quality_target"),
        sa.CheckConstraint("status IN ('pending','resolved','dismissed','needs_clarification')", name="ck_quality_status"),
    )
    op.create_index("ix_quality_org_status", "marketplace_quality_reviews", ["organization_id", "status"])
    op.create_index("ix_marketplace_quality_reviews_target_id", "marketplace_quality_reviews", ["target_id"])
    op.execute("ALTER TABLE marketplace_quality_reviews ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE marketplace_quality_reviews FORCE ROW LEVEL SECURITY")
    predicate = """current_setting('app.bypass_rls', true) = 'true'
        OR current_setting('app.current_role', true) IN ('admin','moderator')
        OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')"""
    op.execute(f"CREATE POLICY quality_review_scope ON marketplace_quality_reviews FOR ALL USING ({predicate}) WITH CHECK ({predicate})")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON marketplace_quality_reviews TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("marketplace_quality_reviews")
    op.execute("UPDATE verification_records SET status = 'pending' WHERE status = 'needs_clarification'")
    op.drop_constraint("ck_verification_status", "verification_records", type_="check")
    op.create_check_constraint("ck_verification_status", "verification_records", "status IN ('pending','verified','rejected','expired')")
    op.drop_column("verification_records", "reviewed_at")
    op.drop_column("verification_records", "public_source_url")
    op.drop_column("verification_records", "registry_result_status")
    op.drop_column("companies", "show_public_rfqs")
