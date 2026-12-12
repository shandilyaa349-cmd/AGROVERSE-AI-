"""Add tenant and user scoped persistent ASK agent memory.

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
"""

import sqlalchemy as sa

from alembic import op

revision = "e2f3a4b5c6d7"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_memories",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("namespace", sa.String(80), nullable=False),
        sa.Column("memory_key", sa.String(160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", "namespace", "memory_key", name="uq_agent_memory_scope_key"),
    )
    op.create_index("ix_agent_memories_organization_id", "agent_memories", ["organization_id"])
    op.create_index("ix_agent_memories_user_id", "agent_memories", ["user_id"])
    op.create_index("ix_agent_memories_scope_updated", "agent_memories", ["organization_id", "user_id", "updated_at"])
    op.execute("ALTER TABLE agent_memories ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_memories FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY agent_memories_tenant_policy ON agent_memories FOR ALL USING (
            current_setting('app.bypass_rls', true) = 'true'
            OR (organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
                AND user_id::text = NULLIF(current_setting('app.current_user_id', true), ''))
        ) WITH CHECK (
            current_setting('app.bypass_rls', true) = 'true'
            OR (organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
                AND user_id::text = NULLIF(current_setting('app.current_user_id', true), ''))
        )
    """)
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON agent_memories TO {role}; END IF; END $$""")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS agent_memories_tenant_policy ON agent_memories")
    op.drop_index("ix_agent_memories_scope_updated", table_name="agent_memories")
    op.drop_index("ix_agent_memories_user_id", table_name="agent_memories")
    op.drop_index("ix_agent_memories_organization_id", table_name="agent_memories")
    op.drop_table("agent_memories")
