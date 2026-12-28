"""Stripe billing hardening: unique customer/subscription binding, event ordering, and revocation tracking."""

import sqlalchemy as sa

from alembic import op

revision = "f8b9c0d1e2f3"
down_revision = "e7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "billing_subscriptions",
        sa.Column("payment_provider", sa.String(20), nullable=False, server_default="simulated"),
    )
    op.add_column("billing_subscriptions", sa.Column("stripe_customer_id", sa.String(100), nullable=True))
    op.add_column("billing_subscriptions", sa.Column("stripe_subscription_id", sa.String(100), nullable=True))
    op.add_column("billing_subscriptions", sa.Column("stripe_price_id", sa.String(100), nullable=True))
    op.add_column("billing_subscriptions", sa.Column("last_event_id", sa.String(120), nullable=True))
    op.add_column("billing_subscriptions", sa.Column("last_event_created_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("billing_subscriptions", sa.Column("revoked_reason", sa.String(60), nullable=True))
    op.create_unique_constraint(
        "uq_billing_subscriptions_stripe_customer_id", "billing_subscriptions", ["stripe_customer_id"]
    )
    op.create_unique_constraint(
        "uq_billing_subscriptions_stripe_subscription_id", "billing_subscriptions", ["stripe_subscription_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_billing_subscriptions_stripe_subscription_id", "billing_subscriptions", type_="unique")
    op.drop_constraint("uq_billing_subscriptions_stripe_customer_id", "billing_subscriptions", type_="unique")
    for col in (
        "revoked_reason",
        "last_event_created_at",
        "last_event_id",
        "stripe_price_id",
        "stripe_subscription_id",
        "stripe_customer_id",
        "payment_provider",
    ):
        op.drop_column("billing_subscriptions", col)
