"""grant runtime access to tenant-scoped ASK document storage

Revision ID: f4b5c6d7e8f9
Revises: f3a4b5c6d7e8
"""

from alembic import op

revision = "f4b5c6d7e8f9"
down_revision = "f3a4b5c6d7e8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # These tables are protected by forced RLS. Grants only let the runtime
    # role reach the policies; they do not bypass tenant isolation.
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON ask_documents TO {role};
                GRANT SELECT, INSERT, UPDATE, DELETE ON ask_document_chunks TO {role};
                GRANT USAGE ON TYPE vector TO {role};
            END IF;
        END $$""")


def downgrade() -> None:
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE ON ask_document_chunks FROM {role};
                REVOKE SELECT, INSERT, UPDATE, DELETE ON ask_documents FROM {role};
                REVOKE USAGE ON TYPE vector FROM {role};
            END IF;
        END $$""")
