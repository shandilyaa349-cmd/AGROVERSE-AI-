"""add tenant-scoped ASK document chunks and upload metadata

Revision ID: c8d9e0f1a2b3
Revises: b4c5d6e7f8a9
Create Date: 2026-12-10
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, None] = "b4c5d6e7f8a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_stored_file_purpose", "stored_files", type_="check")
    op.create_check_constraint(
        "ck_stored_file_purpose",
        "stored_files",
        "purpose IN ('verification_evidence', 'trade_document', 'product_spec', 'message_attachment', 'ask_document')",
    )

    op.create_table(
        "ask_documents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.UUID(), nullable=False),
        sa.Column("stored_file_id", sa.UUID(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status = 'ready'", name="ck_ask_document_status"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["stored_file_id"], ["stored_files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stored_file_id"),
    )
    op.create_index("ix_ask_documents_organization_id", "ask_documents", ["organization_id"])
    op.create_index("ix_ask_documents_org_created", "ask_documents", ["organization_id", "created_at"])

    op.create_table(
        "ask_document_chunks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("location", sa.String(length=180), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["ask_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_ask_document_chunk_index"),
    )
    op.create_index("ix_ask_document_chunks_organization_id", "ask_document_chunks", ["organization_id"])
    op.create_index("ix_ask_document_chunks_document_id", "ask_document_chunks", ["document_id"])
    op.create_index(
        "ix_ask_document_chunks_org_document", "ask_document_chunks", ["organization_id", "document_id"]
    )

    for table in ("ask_documents", "ask_document_chunks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_policy ON {table} FOR ALL USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR current_setting('app.current_role', true) = 'admin'
                OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
            ) WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR current_setting('app.current_role', true) = 'admin'
                OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
            );
            """
        )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS ask_document_chunks_tenant_policy ON ask_document_chunks")
    op.execute("DROP POLICY IF EXISTS ask_documents_tenant_policy ON ask_documents")
    op.drop_index("ix_ask_document_chunks_org_document", table_name="ask_document_chunks")
    op.drop_index("ix_ask_document_chunks_document_id", table_name="ask_document_chunks")
    op.drop_index("ix_ask_document_chunks_organization_id", table_name="ask_document_chunks")
    op.drop_table("ask_document_chunks")
    op.drop_index("ix_ask_documents_org_created", table_name="ask_documents")
    op.drop_index("ix_ask_documents_organization_id", table_name="ask_documents")
    op.drop_table("ask_documents")
    op.drop_constraint("ck_stored_file_purpose", "stored_files", type_="check")
    op.create_check_constraint(
        "ck_stored_file_purpose",
        "stored_files",
        "purpose IN ('verification_evidence', 'trade_document', 'product_spec', 'message_attachment')",
    )
