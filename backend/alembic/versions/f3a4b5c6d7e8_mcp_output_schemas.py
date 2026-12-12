"""Persist remote MCP output schemas for reviewed tool contracts.

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "f3a4b5c6d7e8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "integration_tool_registry",
        sa.Column(
            "output_schema_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "integration_tool_registry",
        sa.Column("execution_policy", sa.String(length=20), server_default="blocked", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("integration_tool_registry", "execution_policy")
    op.drop_column("integration_tool_registry", "output_schema_json")
