"""Add supplier-declared stock and trade details to listings."""
import sqlalchemy as sa

from alembic import op

revision = "6d82f9a4c1e7"
down_revision = "b9e3a5d7f012"
branch_labels = None
depends_on = None


def upgrade():
    for column in (
        sa.Column("available_quantity", sa.Numeric(14, 3), nullable=True),
        sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=True),
        sa.Column("incoterm", sa.String(10), nullable=True),
        sa.Column("incoterms_edition", sa.String(4), nullable=True),
        sa.Column("named_place", sa.String(160), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        sa.Column("payment_terms", sa.String(255), nullable=True),
    ):
        op.add_column("products", column)
    op.create_check_constraint("ck_product_available_quantity", "products", "available_quantity IS NULL OR available_quantity >= 0")
    op.create_check_constraint("ck_product_gst_rate", "products", "gst_rate_percent IS NULL OR gst_rate_percent BETWEEN 0 AND 100")
    op.create_check_constraint("ck_product_lead_time", "products", "lead_time_days IS NULL OR lead_time_days BETWEEN 0 AND 3650")


def downgrade():
    for name in ("ck_product_available_quantity", "ck_product_gst_rate", "ck_product_lead_time"):
        op.drop_constraint(name, "products", type_="check")
    for name in ("payment_terms", "lead_time_days", "named_place", "incoterms_edition", "incoterm",
                 "gst_rate_percent", "available_quantity"):
        op.drop_column("products", name)
