"""Add private, order-linked shipment operations."""

from alembic import op

revision = "f9a1b2c3d4e5"
down_revision = "e8a1b2c3d4f5"
branch_labels = None
depends_on = None

TABLES = (
    "trade_shipments",
    "trade_shipment_events",
    "trade_operation_documents",
    "trade_shipment_costs",
    "trade_shipment_issues",
)


def upgrade():
    op.execute("""CREATE TABLE trade_checklist_templates (
      organization_id uuid REFERENCES organizations(id) ON DELETE CASCADE, origin varchar(2), destination varchar(2),
      category_slug varchar(80), checklist jsonb NOT NULL, updated_by uuid NOT NULL REFERENCES users(id),
      updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(organization_id,origin,destination,category_slug))""")
    op.execute("ALTER TABLE trade_checklist_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE trade_checklist_templates FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY trade_checklist_owner ON trade_checklist_templates USING
      (current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))
      WITH CHECK (current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))""")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON trade_checklist_templates TO {role}; END IF; END $$""")
    op.execute("""CREATE TABLE trade_notification_preferences (
      organization_id uuid REFERENCES organizations(id) ON DELETE CASCADE,
      user_id uuid REFERENCES users(id) ON DELETE CASCADE, enabled boolean NOT NULL DEFAULT true,
      PRIMARY KEY(organization_id,user_id))""")
    op.execute("ALTER TABLE trade_notification_preferences ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE trade_notification_preferences FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY trade_notification_owner ON trade_notification_preferences USING
      (current_setting('app.bypass_rls',true)='true' OR (organization_id::text=current_setting('app.current_org_id',true)
      AND user_id::text=current_setting('app.current_user_id',true))) WITH CHECK
      (current_setting('app.bypass_rls',true)='true' OR (organization_id::text=current_setting('app.current_org_id',true)
      AND user_id::text=current_setting('app.current_user_id',true)))""")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON trade_notification_preferences TO {role}; END IF; END $$""")
    op.execute("""CREATE TABLE trade_shipments (
      id uuid PRIMARY KEY, order_id uuid NOT NULL REFERENCES order_records(id) ON DELETE CASCADE,
      buyer_org_id uuid NOT NULL, supplier_org_id uuid NOT NULL, commodity varchar(220) NOT NULL,
      quantity numeric(14,3) NOT NULL CHECK(quantity > 0), unit varchar(30) NOT NULL,
      origin varchar(2) NOT NULL, destination varchar(2) NOT NULL, transport_mode varchar(20) NOT NULL,
      carrier varchar(160), reference varchar(100), incoterm varchar(20) NOT NULL,
      incoterms_edition varchar(10), named_place varchar(160), estimated_departure date, estimated_arrival date,
      actual_departure date, actual_arrival date, checklist jsonb NOT NULL DEFAULT '[]',
      overdue_alerted boolean NOT NULL DEFAULT false, missing_docs_alerted boolean NOT NULL DEFAULT false, status varchar(30) NOT NULL
      CHECK(status IN ('planned','documents_prepared','dispatched','in_transit','arrived','delivered','cancelled')),
      created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_trade_shipments_order ON trade_shipments(order_id)")
    op.execute("CREATE INDEX ix_trade_shipments_buyer ON trade_shipments(buyer_org_id)")
    op.execute("CREATE INDEX ix_trade_shipments_supplier ON trade_shipments(supplier_org_id)")
    op.execute("""CREATE TABLE trade_shipment_events (
      id uuid PRIMARY KEY, shipment_id uuid NOT NULL REFERENCES trade_shipments(id) ON DELETE CASCADE,
      status varchar(30) NOT NULL, source varchar(20) NOT NULL, external_id varchar(120), note varchar(1000),
      occurred_at timestamptz NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now(),
      actor_id uuid NOT NULL REFERENCES users(id), UNIQUE(shipment_id,source,external_id))""")
    op.execute("""CREATE TABLE trade_operation_documents (
      id uuid PRIMARY KEY, shipment_id uuid NOT NULL REFERENCES trade_shipments(id) ON DELETE CASCADE,
      file_id uuid NOT NULL REFERENCES stored_files(id), owner_org_id uuid NOT NULL, kind varchar(40) NOT NULL,
      version integer NOT NULL, shared boolean NOT NULL DEFAULT false, status varchar(20) NOT NULL,
      review_note varchar(1000), reviewed_by uuid REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(shipment_id,owner_org_id,kind,version))""")
    op.execute("""CREATE TABLE trade_shipment_costs (
      id uuid PRIMARY KEY, shipment_id uuid NOT NULL REFERENCES trade_shipments(id) ON DELETE CASCADE,
      owner_org_id uuid NOT NULL, kind varchar(30) NOT NULL, amount numeric(16,4) NOT NULL CHECK(amount >= 0),
      currency varchar(3) NOT NULL, unit varchar(30), basis varchar(20) NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(), actor_id uuid NOT NULL REFERENCES users(id))""")
    op.execute("""CREATE TABLE trade_shipment_issues (
      id uuid PRIMARY KEY, shipment_id uuid NOT NULL REFERENCES trade_shipments(id) ON DELETE CASCADE,
      kind varchar(30) NOT NULL, description varchar(1000) NOT NULL, due_date date, assignee_id uuid REFERENCES users(id),
      owner_org_id uuid NOT NULL, status varchar(20) NOT NULL, resolution varchar(1000), history jsonb NOT NULL DEFAULT '[]',
      overdue_alerted boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())""")
    for table in TABLES[1:]:
        op.execute(f"CREATE INDEX ix_{table}_shipment ON {table}(shipment_id)")
    org = "NULLIF(current_setting('app.current_org_id',true),'')"
    party = f"(buyer_org_id::text={org} OR supplier_org_id::text={org})"

    def parent(table):
        return f"EXISTS (SELECT 1 FROM trade_shipments s WHERE s.id={table}.shipment_id AND (s.buyer_org_id::text={org} OR s.supplier_org_id::text={org}))"

    predicates = {
        "trade_shipments": party,
        "trade_shipment_events": parent("trade_shipment_events"),
        "trade_operation_documents": f"(owner_org_id::text={org} OR (shared AND {parent('trade_operation_documents')}))",
        "trade_shipment_costs": f"(owner_org_id::text={org} AND {parent('trade_shipment_costs')})",
        "trade_shipment_issues": f"(owner_org_id::text={org} AND {parent('trade_shipment_issues')})",
    }
    for table, predicate in predicates.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        policy = f"(current_setting('app.bypass_rls',true)='true' OR {predicate})"
        op.execute(f"CREATE POLICY {table}_party ON {table} USING {policy} WITH CHECK {policy}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP TABLE trade_notification_preferences")
    op.execute("DROP TABLE trade_checklist_templates")
