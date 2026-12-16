"""Persist organization onboarding progress."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("onboarding_draft", postgresql.JSONB(), nullable=True))
    op.add_column("organizations", sa.Column("onboarding_focus", sa.String(20), nullable=True))
    op.add_column("organizations", sa.Column("onboarding_completed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "onboarding_completed_at")
    op.drop_column("organizations", "onboarding_focus")
    op.drop_column("organizations", "onboarding_draft")
