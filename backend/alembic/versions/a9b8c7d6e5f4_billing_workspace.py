"""Organization subscriptions, usage and simulated billing records."""
from alembic import op

revision = "a9b8c7d6e5f4"
down_revision = "d2e3f4a5b6c7"
branch_labels = None
depends_on = None

TABLES = ("billing_subscriptions", "billing_usage", "billing_records", "billing_invoices")


def upgrade():
    op.execute("ALTER TABLE org_quotas ALTER COLUMN storage_bytes_limit TYPE bigint, ALTER COLUMN storage_bytes_used TYPE bigint")
    op.execute("""CREATE TABLE billing_subscriptions (
      organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
      plan varchar(30) NOT NULL, status varchar(20) NOT NULL CHECK (status IN ('trial','active','past_due','canceled')),
      interval varchar(10) NOT NULL CHECK (interval IN ('monthly','annual')), currency varchar(3) NOT NULL,
      period_start timestamptz NOT NULL, period_end timestamptz NOT NULL, cancel_at_end boolean NOT NULL,
      overrides jsonb NOT NULL, provider_ref varchar(100) UNIQUE, event_sequence bigint NOT NULL,
      updated_at timestamptz NOT NULL)""")
    op.execute("""CREATE TABLE billing_usage (
      id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      operation_key varchar(120) NOT NULL, metric varchar(30) NOT NULL, quantity bigint NOT NULL CHECK (quantity > 0),
      estimated_cost numeric(18,6), actual_cost numeric(18,6), cost_currency varchar(3), created_at timestamptz NOT NULL,
      CONSTRAINT uq_billing_usage_operation UNIQUE (organization_id, operation_key))""")
    op.execute("""CREATE TABLE billing_records (
      id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      operation_key varchar(120) NOT NULL, kind varchar(30) NOT NULL, data jsonb NOT NULL,
      actor_id uuid REFERENCES users(id) ON DELETE SET NULL, created_at timestamptz NOT NULL,
      CONSTRAINT uq_billing_record_operation UNIQUE (organization_id, operation_key))""")
    op.execute("""CREATE TABLE billing_invoices (
      id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      number varchar(60) NOT NULL UNIQUE, currency varchar(3) NOT NULL, amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
      status varchar(20) NOT NULL, simulated boolean NOT NULL, line_items jsonb NOT NULL, created_at timestamptz NOT NULL)""")
    op.execute("""CREATE TABLE billing_webhooks (
      event_id varchar(120) PRIMARY KEY, digest varchar(64) NOT NULL, status varchar(20) NOT NULL, created_at timestamptz NOT NULL)""")
    for table in TABLES[1:]:
        op.execute(f"CREATE INDEX ix_{table}_org ON {table}(organization_id)")
    op.execute("CREATE INDEX ix_billing_usage_metric ON billing_usage(metric)")
    op.execute("CREATE INDEX ix_billing_usage_created ON billing_usage(organization_id, created_at)")
    # Preserve existing organizations' capacity. New organizations use the draft Free plan.
    op.execute("SELECT set_config('app.bypass_rls', 'true', true)")
    op.execute("""UPDATE org_quotas q SET storage_bytes_used = q.storage_bytes_used + t.bytes
      FROM (SELECT r.organization_id, sum(a.size_bytes) AS bytes FROM support_attachments a
        JOIN support_requests r ON r.id=a.request_id GROUP BY r.organization_id) t
      WHERE q.organization_id=t.organization_id""")
    op.execute("""INSERT INTO billing_subscriptions
      SELECT o.id, 'free', 'active', 'monthly', 'INR', now(), now() + interval '1 month', false,
        jsonb_build_object('legacy', true, 'seats', greatest(1,(SELECT count(*) FROM memberships m WHERE m.organization_id=o.id)),
          'research', greatest(5,coalesce(q.daily_ai_jobs_limit,50)*31),
          'storage', greatest(1,coalesce(q.storage_bytes_limit,104857600))),
        NULL, 0, now()
      FROM organizations o LEFT JOIN org_quotas q ON q.organization_id=o.id""")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON {table} USING (
          current_setting('app.bypass_rls', true) = 'true' OR
          organization_id::text = current_setting('app.current_org_id', true))
          WITH CHECK (current_setting('app.bypass_rls', true) = 'true' OR
          organization_id::text = current_setting('app.current_org_id', true))""")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
          GRANT SELECT, INSERT, UPDATE ON billing_subscriptions TO {role};
          GRANT SELECT, INSERT ON billing_usage, billing_records, billing_invoices TO {role};
          END IF; END $$""")
    # Serialize seat allocation even when a membership is inserted outside the API.
    op.execute("""CREATE FUNCTION billing_check_seat() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE cap bigint; used bigint;
      BEGIN
        PERFORM 1 FROM organizations WHERE id=NEW.organization_id FOR UPDATE;
        SELECT CASE WHEN s.status IN ('active','trial') THEN coalesce((s.overrides->>'seats')::bigint, 1) ELSE 1 END
          INTO cap FROM billing_subscriptions s WHERE s.organization_id=NEW.organization_id;
        cap := coalesce(cap,1);
        SELECT count(*) INTO used FROM memberships WHERE organization_id=NEW.organization_id;
        IF used >= cap THEN RAISE EXCEPTION 'Organization seat limit reached' USING ERRCODE='23514'; END IF;
        RETURN NEW;
      END $$""")
    op.execute("CREATE TRIGGER billing_seat_guard BEFORE INSERT ON memberships FOR EACH ROW EXECUTE FUNCTION billing_check_seat()")


def downgrade():
    op.execute("DROP TRIGGER billing_seat_guard ON memberships")
    op.execute("DROP FUNCTION billing_check_seat()")
    for table in ("billing_webhooks", *reversed(TABLES)):
        op.execute(f"DROP TABLE {table}")
    op.execute("SELECT set_config('app.bypass_rls', 'true', true)")
    op.execute("""UPDATE org_quotas q SET storage_bytes_used = greatest(0, q.storage_bytes_used - t.bytes)
      FROM (SELECT r.organization_id, sum(a.size_bytes) AS bytes FROM support_attachments a
        JOIN support_requests r ON r.id=a.request_id GROUP BY r.organization_id) t
      WHERE q.organization_id=t.organization_id""")
    op.execute("ALTER TABLE org_quotas ALTER COLUMN storage_bytes_limit TYPE integer, ALTER COLUMN storage_bytes_used TYPE integer")
