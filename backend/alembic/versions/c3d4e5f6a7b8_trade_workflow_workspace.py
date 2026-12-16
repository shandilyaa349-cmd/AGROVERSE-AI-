"""Add private RFQ drafts, delivery dates, and currency-aware quotes and orders."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("rfqs", sa.Column("delivery_date", sa.Date(), nullable=True))
    op.add_column("inquiry_threads", sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_inquiry_order", "inquiry_threads", "order_records", ["order_id"], ["id"], ondelete="SET NULL")
    op.create_table(
        "rfq_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("published_rfq_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("rfqs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rfq_drafts_organization_id", "rfq_drafts", ["organization_id"])
    op.execute("ALTER TABLE rfq_drafts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rfq_drafts FORCE ROW LEVEL SECURITY")
    predicate = """current_setting('app.bypass_rls', true) = 'true'
        OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')"""
    op.execute(f"CREATE POLICY rfq_drafts_tenant ON rfq_drafts FOR ALL USING ({predicate}) WITH CHECK ({predicate})")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON rfq_drafts TO {role};
            END IF;
        END $$""")
    op.add_column("quotes", sa.Column("unit_price", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotes", sa.Column("currency", sa.String(3), nullable=False, server_default="USD"))
    op.add_column("quotes", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("quotes", sa.Column("specifications", sa.Text(), nullable=True))
    op.execute("UPDATE quotes SET unit_price = unit_price_usd")
    op.alter_column("quotes", "unit_price", nullable=False)
    op.alter_column("quotes", "unit_price_usd", nullable=True)
    op.create_check_constraint("ck_quote_unit_price_positive", "quotes", "unit_price > 0")
    op.create_check_constraint("ck_quote_currency", "quotes", "currency IN ('USD','EUR','GBP','INR','AED')")
    op.add_column("order_records", sa.Column("agreed_unit_price", sa.Numeric(12, 2), nullable=True))
    op.add_column("order_records", sa.Column("agreed_total", sa.Numeric(14, 2), nullable=True))
    op.add_column("order_records", sa.Column("currency", sa.String(3), nullable=False, server_default="USD"))
    op.execute("UPDATE order_records SET agreed_unit_price = agreed_unit_price_usd, agreed_total = agreed_total_usd")
    op.alter_column("order_records", "agreed_unit_price", nullable=False)
    op.alter_column("order_records", "agreed_total", nullable=False)
    op.alter_column("order_records", "agreed_unit_price_usd", nullable=True)
    op.alter_column("order_records", "agreed_total_usd", nullable=True)


def downgrade() -> None:
    # A downgrade must never reinterpret a non-USD amount as USD.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM quotes WHERE currency <> 'USD' LIMIT 1")).first() or bind.execute(
        sa.text("SELECT 1 FROM order_records WHERE currency <> 'USD' LIMIT 1")
    ).first():
        raise RuntimeError("Reconcile non-USD trades before downgrading.")
    for column in ("agreed_unit_price_usd", "agreed_total_usd"):
        op.alter_column("order_records", column, nullable=False)
    for column in ("currency", "agreed_total", "agreed_unit_price"):
        op.drop_column("order_records", column)
    op.drop_constraint("ck_quote_currency", "quotes", type_="check")
    op.drop_constraint("ck_quote_unit_price_positive", "quotes", type_="check")
    op.alter_column("quotes", "unit_price_usd", nullable=False)
    for column in ("specifications", "revision", "currency", "unit_price"):
        op.drop_column("quotes", column)
    op.drop_table("rfq_drafts")
    op.drop_column("rfqs", "delivery_date")
    op.drop_constraint("fk_inquiry_order", "inquiry_threads", type_="foreignkey")
    op.drop_column("inquiry_threads", "order_id")
