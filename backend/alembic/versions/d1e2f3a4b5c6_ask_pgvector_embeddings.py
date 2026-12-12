"""Persist real ASK embeddings with pgvector.

Revision ID: d1e2f3a4b5c6
Revises: ab12cd34ef56
"""

import sqlalchemy as sa

from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "ab12cd34ef56"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("ask_document_chunks", sa.Column("embedding", sa.Text(), nullable=True))
    # Change the newly added column to the extension's native vector type.
    op.execute("ALTER TABLE ask_document_chunks ALTER COLUMN embedding TYPE vector(768) USING NULL::vector(768)")


def downgrade() -> None:
    op.drop_column("ask_document_chunks", "embedding")
