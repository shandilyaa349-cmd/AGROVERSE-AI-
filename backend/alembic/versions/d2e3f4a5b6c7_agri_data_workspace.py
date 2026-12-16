"""Add the governed agricultural catalog, price series and import queue."""
import json

from sqlalchemy import text

from alembic import op
from app.services.agri_catalog_v1 import CATALOG, CLASSIFICATION_URL

revision = "d2e3f4a5b6c7"
down_revision = "c1d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE agri_commodities (
        slug varchar(80) PRIMARY KEY, name varchar(160) NOT NULL, category varchar(60) NOT NULL,
        varieties jsonb NOT NULL, hs_code varchar(10) NOT NULL, hs_version varchar(12) NOT NULL,
        classification_status varchar(20) NOT NULL, source_url text NOT NULL,
        description text NOT NULL, unit varchar(20) NOT NULL)""")
    op.execute("CREATE INDEX ix_agri_commodities_name ON agri_commodities(name)")
    op.execute("CREATE INDEX ix_agri_commodities_category ON agri_commodities(category)")
    op.execute("""CREATE TABLE market_prices (
        id uuid PRIMARY KEY, identity_key varchar(64) NOT NULL UNIQUE, organization_id uuid REFERENCES organizations(id) ON DELETE CASCADE,
        commodity_slug varchar(80) NOT NULL REFERENCES agri_commodities(slug), country varchar(2) NOT NULL,
        market varchar(160) NOT NULL, observed_on date NOT NULL, price numeric(20,6) NOT NULL,
        currency varchar(3) NOT NULL, unit varchar(20) NOT NULL, kind varchar(20) NOT NULL,
        source_id varchar(40) NOT NULL, dataset_id varchar(120) NOT NULL, source_url text NOT NULL,
        license_terms varchar(300) NOT NULL, retrieved_at timestamptz NOT NULL, is_demo boolean NOT NULL,
        export_allowed boolean NOT NULL,
        flags jsonb NOT NULL, revision integer NOT NULL, review_state varchar(20) NOT NULL, review_note text,
        reviewed_by uuid REFERENCES users(id) ON DELETE SET NULL, reviewed_at timestamptz,
        CHECK (price > 0), CHECK (kind IN ('reported','estimate')))""")
    op.execute("CREATE INDEX ix_market_price_commodity_date ON market_prices(commodity_slug, observed_on)")
    op.execute("""CREATE TABLE market_price_revisions (
        id uuid PRIMARY KEY, price_id uuid NOT NULL REFERENCES market_prices(id) ON DELETE CASCADE,
        revision integer NOT NULL, snapshot jsonb NOT NULL, created_at timestamptz NOT NULL)""")
    op.execute("""CREATE TABLE agri_data_import_jobs (
        id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        actor_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, status varchar(20) NOT NULL,
        payload jsonb NOT NULL, result jsonb NOT NULL, attempts integer NOT NULL, repeat_minutes integer,
        paused boolean NOT NULL,
        next_attempt_at timestamptz NOT NULL, lease_until timestamptz, created_at timestamptz NOT NULL,
        completed_at timestamptz, CHECK (status IN ('queued','running','completed','failed')))""")
    op.execute("CREATE INDEX ix_agri_data_import_jobs_status ON agri_data_import_jobs(status)")
    op.execute("""CREATE TABLE market_price_alert_rules (
        id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, commodity_slug varchar(80) NOT NULL REFERENCES agri_commodities(slug),
        threshold numeric(8,2) NOT NULL, paused boolean NOT NULL, created_at timestamptz NOT NULL,
        CHECK (threshold > 0 AND threshold <= 1000))""")
    op.execute("""CREATE TABLE market_price_alert_events (
        id uuid PRIMARY KEY, rule_id uuid NOT NULL REFERENCES market_price_alert_rules(id) ON DELETE CASCADE,
        price_id uuid NOT NULL REFERENCES market_prices(id) ON DELETE CASCADE, revision integer NOT NULL,
        change_percent numeric(12,2) NOT NULL, created_at timestamptz NOT NULL,
        UNIQUE(rule_id, price_id, revision))""")
    bind = op.get_bind()
    for slug, name, category, varieties, hs, status in CATALOG:
        bind.execute(text("""INSERT INTO agri_commodities
          (slug,name,category,varieties,hs_code,hs_version,classification_status,source_url,description,unit)
          VALUES (:slug,:name,:category,CAST(:varieties AS jsonb),:hs,'2022',:status,:url,:description,'kg')"""),
          dict(slug=slug, name=name, category=category, varieties=json.dumps(varieties), hs=hs,
               status=status, url=CLASSIFICATION_URL, description=f"{name} agricultural commodity. Classification requires shipment-specific review."))
    bypass = "current_setting('app.bypass_rls', true) = 'true'"
    org = "organization_id::text = current_setting('app.current_org_id', true)"
    owner = org + " AND user_id::text = current_setting('app.current_user_id', true)"
    policies = {
        "agri_commodities": ("true", "false"),
        "market_prices": (f"organization_id IS NULL OR ({org})", "false"),
        "market_price_revisions": ("EXISTS (SELECT 1 FROM market_prices p WHERE p.id = price_id)", "false"),
        "agri_data_import_jobs": (org, "false"),
        "market_price_alert_rules": (owner, owner),
        "market_price_alert_events": ("EXISTS (SELECT 1 FROM market_price_alert_rules r WHERE r.id = rule_id)", "false"),
    }
    for table, (read, write) in policies.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_read ON {table} FOR SELECT USING (({bypass}) OR ({read}))")
        op.execute(f"CREATE POLICY {table}_write ON {table} FOR ALL USING (({bypass}) OR ({write})) WITH CHECK (({bypass}) OR ({write}))")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
              GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    for table in ("market_price_alert_events", "market_price_alert_rules", "agri_data_import_jobs",
                  "market_price_revisions", "market_prices", "agri_commodities"):
        op.drop_table(table)
