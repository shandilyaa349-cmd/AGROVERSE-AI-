"""Wave A: marketplace trust tables, RLS policies, idempotency, and pg_trgm/FTS search indexes."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "e7a8b9c0d1e2"
down_revision = "6d82f9a4c1e7"
branch_labels = None
depends_on = None


def _grant_runtime(table_name: str) -> None:
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(
            f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO {role};
            END IF; END $$"""
        )


def upgrade() -> None:
    op.create_table(
        "product_media",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stored_files.id", ondelete="SET NULL"), nullable=True),
        sa.Column("media_type", sa.String(24), nullable=False, server_default="image"),
        sa.Column("caption", sa.String(240), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("media_type IN ('image', 'lab_report', 'packaging_spec')", name="ck_product_media_type"),
        sa.CheckConstraint("sort_order >= 0", name="ck_product_media_sort_nonneg"),
    )
    op.create_index("ix_product_media_product_id", "product_media", ["product_id"])
    op.create_index("ix_product_media_organization_id", "product_media", ["organization_id"])
    op.create_index("ix_product_media_product_sort", "product_media", ["product_id", "sort_order"])

    op.create_table(
        "product_price_tiers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("min_quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("max_quantity", sa.Numeric(14, 3), nullable=True),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("incoterm", sa.String(16), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("min_quantity > 0", name="ck_price_tier_min_positive"),
        sa.CheckConstraint("max_quantity IS NULL OR max_quantity >= min_quantity", name="ck_price_tier_range_valid"),
        sa.CheckConstraint("unit_price > 0", name="ck_price_tier_unit_price_positive"),
    )
    op.create_index("ix_product_price_tiers_product_id", "product_price_tiers", ["product_id"])
    op.create_index("ix_product_price_tiers_organization_id", "product_price_tiers", ["organization_id"])
    op.create_index("ix_product_price_tiers_product_min", "product_price_tiers", ["product_id", "min_quantity"])

    op.create_table(
        "order_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("order_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rating_overall", sa.Integer(), nullable=False),
        sa.Column("rating_quality", sa.Integer(), nullable=False),
        sa.Column("rating_packaging", sa.Integer(), nullable=False),
        sa.Column("rating_communication", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("moderation_status", sa.String(20), nullable=False, server_default="published"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_id", name="uq_order_reviews_order_id"),
        sa.CheckConstraint("rating_overall BETWEEN 1 AND 5", name="ck_review_overall"),
        sa.CheckConstraint("rating_quality BETWEEN 1 AND 5", name="ck_review_quality"),
        sa.CheckConstraint("rating_packaging BETWEEN 1 AND 5", name="ck_review_packaging"),
        sa.CheckConstraint("rating_communication BETWEEN 1 AND 5", name="ck_review_communication"),
        sa.CheckConstraint("moderation_status IN ('published', 'flagged', 'removed')", name="ck_review_moderation_status"),
    )
    op.create_index("ix_order_reviews_buyer_org_id", "order_reviews", ["buyer_org_id"])
    op.create_index("ix_order_reviews_supplier_org_id", "order_reviews", ["supplier_org_id"])
    op.create_index("ix_order_reviews_supplier_status", "order_reviews", ["supplier_org_id", "moderation_status", "created_at"])

    op.create_table(
        "sample_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sample_number", sa.String(40), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 3), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default="kg"),
        sa.Column("shipping_address_note", sa.Text(), nullable=True),
        sa.Column("courier_reference", sa.String(120), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="requested"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("sample_number", name="uq_sample_orders_sample_number"),
        sa.CheckConstraint("quantity > 0", name="ck_sample_order_qty_positive"),
        sa.CheckConstraint("unit IN ('kg', 'g', 'packet')", name="ck_sample_order_unit"),
        sa.CheckConstraint("status IN ('requested', 'approved', 'dispatched', 'received', 'cancelled', 'rejected')", name="ck_sample_order_status"),
    )
    op.create_index("ix_sample_orders_product_id", "sample_orders", ["product_id"])
    op.create_index("ix_sample_orders_buyer_org_id", "sample_orders", ["buyer_org_id"])
    op.create_index("ix_sample_orders_supplier_org_id", "sample_orders", ["supplier_org_id"])
    op.create_index("ix_sample_orders_status", "sample_orders", ["status"])
    op.create_index("ix_sample_orders_parties_status", "sample_orders", ["buyer_org_id", "supplier_org_id", "status"])

    op.create_table(
        "idempotency_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("method", sa.String(12), nullable=False),
        sa.Column("path", sa.String(240), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "idempotency_key", "method", "path", name="uq_idempotency_org_key_route"),
    )
    op.create_index("ix_idempotency_keys_organization_id", "idempotency_keys", ["organization_id"])
    op.create_index("ix_idempotency_expires_at", "idempotency_keys", ["expires_at"])

    # Enable RLS with least-privilege tenant isolation
    for table in ("product_media", "product_price_tiers"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""CREATE POLICY {table}_read_public_or_owner ON {table} FOR SELECT USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR organization_id::text = current_setting('app.current_org_id', true)
                OR EXISTS (
                    SELECT 1 FROM products p
                    WHERE p.id = {table}.product_id AND p.moderation_status = 'approved'
                )
            )"""
        )
        op.execute(
            f"""CREATE POLICY {table}_write_owner ON {table} FOR ALL USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR organization_id::text = current_setting('app.current_org_id', true)
            ) WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR organization_id::text = current_setting('app.current_org_id', true)
            )"""
        )
        _grant_runtime(table)

    op.execute("ALTER TABLE order_reviews ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE order_reviews FORCE ROW LEVEL SECURITY")
    op.execute(
        """CREATE POLICY order_reviews_select ON order_reviews FOR SELECT USING (
            current_setting('app.bypass_rls', true) = 'true'
            OR moderation_status = 'published'
            OR buyer_org_id::text = current_setting('app.current_org_id', true)
            OR supplier_org_id::text = current_setting('app.current_org_id', true)
        )"""
    )
    op.execute(
        """CREATE POLICY order_reviews_insert_buyer ON order_reviews FOR INSERT WITH CHECK (
            current_setting('app.bypass_rls', true) = 'true'
            OR buyer_org_id::text = current_setting('app.current_org_id', true)
        )"""
    )
    op.execute(
        """CREATE POLICY order_reviews_update_admin ON order_reviews FOR UPDATE USING (
            current_setting('app.bypass_rls', true) = 'true'
            OR current_setting('app.current_role', true) IN ('admin', 'moderator')
        )"""
    )
    _grant_runtime("order_reviews")

    op.execute("ALTER TABLE sample_orders ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sample_orders FORCE ROW LEVEL SECURITY")
    sample_pred = """(
        current_setting('app.bypass_rls', true) = 'true'
        OR buyer_org_id::text = current_setting('app.current_org_id', true)
        OR supplier_org_id::text = current_setting('app.current_org_id', true)
    )"""
    op.execute(f"CREATE POLICY sample_orders_parties ON sample_orders USING {sample_pred} WITH CHECK {sample_pred}")
    _grant_runtime("sample_orders")

    op.execute("ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE idempotency_keys FORCE ROW LEVEL SECURITY")
    idem_pred = """(
        current_setting('app.bypass_rls', true) = 'true'
        OR organization_id::text = current_setting('app.current_org_id', true)
    )"""
    op.execute(f"CREATE POLICY idempotency_keys_owner ON idempotency_keys USING {idem_pred} WITH CHECK {idem_pred}")
    _grant_runtime("idempotency_keys")

    # Weighted full-text search GIN index for products (no extension required)
    op.execute(
        """CREATE INDEX IF NOT EXISTS ix_products_fts ON products USING gin ((
            setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(hs_code, '')), 'A') ||
            setweight(to_tsvector('english', coalesce(variety_grade, '')), 'B') ||
            setweight(to_tsvector('english', coalesce(description, '')), 'C')
        ))"""
    )
    # Optional pg_trgm trigram indexes when extension creation is permitted
    op.execute(
        """DO $$ BEGIN
            CREATE EXTENSION IF NOT EXISTS pg_trgm;
            CREATE INDEX IF NOT EXISTS ix_products_title_trgm ON products USING gin (title gin_trgm_ops);
            CREATE INDEX IF NOT EXISTS ix_companies_name_trgm ON companies USING gin (display_name gin_trgm_ops);
        EXCEPTION WHEN insufficient_privilege THEN
            NULL;
        END $$"""
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_companies_name_trgm")
    op.execute("DROP INDEX IF EXISTS ix_products_title_trgm")
    op.execute("DROP INDEX IF EXISTS ix_products_fts")
    for table in ("idempotency_keys", "sample_orders", "order_reviews", "product_price_tiers", "product_media"):
        op.drop_table(table)
