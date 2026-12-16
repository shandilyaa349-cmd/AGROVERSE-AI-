"""Add user-scoped ASK memory consent preferences.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
"""
import sqlalchemy as sa

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ask_documents", sa.Column("embedding_model", sa.String(64), nullable=True))
    op.create_table(
        "agent_memory_preferences",
        sa.Column("organization_id", sa.UUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("ALTER TABLE agent_memory_preferences ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_memory_preferences FORCE ROW LEVEL SECURITY")
    predicate = """current_setting('app.bypass_rls', true) = 'true' OR
        (organization_id::text = NULLIF(current_setting('app.current_org_id', true), '') AND
         user_id::text = NULLIF(current_setting('app.current_user_id', true), ''))"""
    op.execute(f"CREATE POLICY agent_memory_preferences_scope ON agent_memory_preferences "
               f"FOR ALL USING ({predicate}) WITH CHECK ({predicate})")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON agent_memory_preferences TO {role}; END IF; END $$""")


def downgrade():
    op.drop_table("agent_memory_preferences")
    op.drop_column("ask_documents", "embedding_model")
