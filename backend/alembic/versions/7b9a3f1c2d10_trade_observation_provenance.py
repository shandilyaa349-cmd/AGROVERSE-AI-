"""add durable official-data provenance to trade observations

Revision ID: 7b9a3f1c2d10
Revises: 34f5f40ecd94
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "7b9a3f1c2d10"
down_revision: Union[str, None] = "34f5f40ecd94"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "trade_observations",
        sa.Column("source_id", sa.String(length=40), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "trade_observations",
        sa.Column("dataset_id", sa.String(length=180), nullable=False, server_default="unknown"),
    )
    op.add_column("trade_observations", sa.Column("quantity_unit", sa.String(length=32), nullable=True))
    op.add_column("trade_observations", sa.Column("trade_flow", sa.String(length=20), nullable=True))
    op.add_column("trade_observations", sa.Column("license_name", sa.String(length=180), nullable=True))
    op.add_column(
        "trade_observations",
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.add_column(
        "trade_observations",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_trade_observations_source_id", "trade_observations", ["source_id"])
    op.create_index("ix_trade_observations_dataset_id", "trade_observations", ["dataset_id"])

    # Preserve the meaning of the existing reference fixtures after adding the
    # explicit flag. They are demo aggregates, not verified live observations.
    op.execute(
        sa.text(
            """
            UPDATE trade_observations
            SET source_id = CASE source_name
                WHEN 'UN_COMTRADE' THEN 'un_comtrade'
                WHEN 'FAOSTAT' THEN 'faostat'
                ELSE source_id
            END,
            dataset_id = CASE source_name
                WHEN 'UN_COMTRADE' THEN 'demo-seed-uncomtrade'
                WHEN 'FAOSTAT' THEN 'demo-seed-faostat'
                ELSE dataset_id
            END,
            license_name = COALESCE(license_name, license_terms),
            is_demo = true
            WHERE raw_payload->>'is_demo_reference' = 'true'
            """
        )
    )

    # Defaults are migration backfills only; new rows must always provide the
    # actual source and dataset through the ingestion service.
    op.alter_column("trade_observations", "source_id", server_default=None)
    op.alter_column("trade_observations", "dataset_id", server_default=None)
    op.alter_column("trade_observations", "retrieved_at", server_default=None)
    op.alter_column("trade_observations", "is_demo", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_trade_observations_dataset_id", table_name="trade_observations")
    op.drop_index("ix_trade_observations_source_id", table_name="trade_observations")
    op.drop_column("trade_observations", "is_demo")
    op.drop_column("trade_observations", "retrieved_at")
    op.drop_column("trade_observations", "license_name")
    op.drop_column("trade_observations", "trade_flow")
    op.drop_column("trade_observations", "quantity_unit")
    op.drop_column("trade_observations", "dataset_id")
    op.drop_column("trade_observations", "source_id")
