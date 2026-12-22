"""Add private, per-user regional preferences."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d7f0a19b4c62"
down_revision = "b7c8d9e0f1a2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("regional_preferences", postgresql.JSONB(), nullable=True))
    op.add_column("organizations", sa.Column("postal_address", postgresql.JSONB(), nullable=True))
    op.add_column("ask_documents", sa.Column("language_hint", sa.String(5), nullable=True))
    op.add_column("ask_documents", sa.Column("localized_titles", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("ask_documents", "localized_titles")
    op.drop_column("ask_documents", "language_hint")
    op.drop_column("organizations", "postal_address")
    op.drop_column("users", "regional_preferences")
