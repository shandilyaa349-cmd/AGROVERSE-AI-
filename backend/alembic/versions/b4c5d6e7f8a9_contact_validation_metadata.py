"""store contact domain and validation metadata

Revision ID: b4c5d6e7f8a9
Revises: 8c7d1e2f3a11
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b4c5d6e7f8a9"
down_revision: Union[str, None] = "8c7d1e2f3a11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "contact_observations",
        sa.Column("domain_matches_website", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "contact_observations",
        sa.Column("notes", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("contact_observations", "notes")
    op.drop_column("contact_observations", "domain_matches_website")
