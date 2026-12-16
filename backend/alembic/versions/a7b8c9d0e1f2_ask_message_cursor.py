"""Support bounded ASK history and category-sorted catalog scans.

Revision ID: a7b8c9d0e1f2
Revises: 9c6f2e8b41ad
"""

import sqlalchemy as sa

from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "9c6f2e8b41ad"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_products_category_newest", "products",
                    ["category_slug", "moderation_status", sa.text("created_at DESC"), "id"])
    op.create_index("ix_ask_messages_conv_cursor", "ask_messages", ["conversation_id", "created_at", "id"])
    op.drop_index("ix_ask_messages_conv_created", table_name="ask_messages")


def downgrade():
    op.create_index("ix_ask_messages_conv_created", "ask_messages", ["conversation_id", "created_at"])
    op.drop_index("ix_ask_messages_conv_cursor", table_name="ask_messages")
    op.drop_index("ix_products_category_newest", table_name="products")
