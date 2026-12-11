"""enforce unique aggregate observations and orders per quote

Revision ID: e1f2a3b4c5d6
Revises: c8d9e0f1a2b3
Create Date: 2026-12-10
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, None] = "c8d9e0f1a2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _assert_no_duplicates(query: str, description: str) -> None:
    duplicate = op.get_bind().execute(sa.text(query)).first()
    if duplicate:
        raise RuntimeError(
            f"Cannot add {description}: duplicate rows already exist. "
            "Review and reconcile the affected records, then rerun this migration."
        )


def upgrade() -> None:
    _assert_no_duplicates(
        """
        SELECT quote_id
        FROM order_records
        WHERE quote_id IS NOT NULL
        GROUP BY quote_id
        HAVING count(*) > 1
        LIMIT 1
        """,
        "one-order-per-quote constraint",
    )
    _assert_no_duplicates(
        """
        SELECT source_id, dataset_id, hs_code, reporter_country, partner_country, period_label, trade_flow
        FROM trade_observations
        WHERE observation_type = 'aggregate_trade_flow'
        GROUP BY source_id, dataset_id, hs_code, reporter_country, partner_country, period_label, trade_flow
        HAVING count(*) > 1
        LIMIT 1
        """,
        "aggregate trade observation identity index",
    )

    op.create_unique_constraint(
        "uq_order_records_quote_id",
        "order_records",
        ["quote_id"],
    )
    op.create_index(
        "uq_trade_observations_aggregate_identity",
        "trade_observations",
        [
            "source_id",
            "dataset_id",
            "hs_code",
            "reporter_country",
            "partner_country",
            "period_label",
            "trade_flow",
        ],
        unique=True,
        postgresql_where=sa.text("observation_type = 'aggregate_trade_flow'"),
        postgresql_nulls_not_distinct=True,
        sqlite_where=sa.text("observation_type = 'aggregate_trade_flow'"),
    )


def downgrade() -> None:
    op.drop_index("uq_trade_observations_aggregate_identity", table_name="trade_observations")
    op.drop_constraint("uq_order_records_quote_id", "order_records", type_="unique")
