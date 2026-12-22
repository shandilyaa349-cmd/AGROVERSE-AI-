"""Private ASK answer feedback."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "a4b5c6d7e8f9"
down_revision = "f9a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ask_answer_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ask_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rating", sa.String(24), nullable=False),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("message_id", "user_id", name="uq_ask_answer_feedback_user"),
        sa.CheckConstraint("rating IN ('helpful','unhelpful','incorrect_citation')", name="ck_ask_answer_feedback_rating"),
    )
    op.create_index("ix_ask_answer_feedback_organization_id", "ask_answer_feedback", ["organization_id"])
    op.execute("ALTER TABLE ask_answer_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ask_answer_feedback FORCE ROW LEVEL SECURITY")
    predicate = """(current_setting('app.bypass_rls',true)='true' OR
      (organization_id::text=current_setting('app.current_org_id',true)
       AND user_id::text=current_setting('app.current_user_id',true)))"""
    op.execute(f"CREATE POLICY ask_answer_feedback_owner ON ask_answer_feedback USING {predicate} WITH CHECK {predicate}")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON ask_answer_feedback TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("ask_answer_feedback")
