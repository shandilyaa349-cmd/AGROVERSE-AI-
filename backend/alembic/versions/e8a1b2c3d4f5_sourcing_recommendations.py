"""Add private sourcing preferences, feedback and monitored searches."""
from alembic import op

revision = "e8a1b2c3d4f5"
down_revision = "d7f0a19b4c62"
branch_labels = None
depends_on = None

TABLES = ("sourcing_preferences", "sourcing_feedback", "sourcing_searches")


def upgrade():
    op.execute("""CREATE TABLE sourcing_preferences (
      organization_id uuid REFERENCES organizations(id) ON DELETE CASCADE,
      user_id uuid REFERENCES users(id) ON DELETE CASCADE,
      criteria jsonb NOT NULL DEFAULT '{}', feedback_enabled boolean NOT NULL DEFAULT true,
      updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (organization_id,user_id))""")
    op.execute("""CREATE TABLE sourcing_feedback (
      id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind varchar(16) NOT NULL,
      target_id uuid NOT NULL, decision varchar(16) NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT uq_sourcing_feedback UNIQUE (organization_id,user_id,kind,target_id),
      CONSTRAINT ck_sourcing_feedback_decision CHECK (decision IN ('useful','not_useful','hidden')),
      CONSTRAINT ck_sourcing_feedback_kind CHECK (kind IN ('products','suppliers','buyers','rfqs')))""")
    op.execute("""CREATE TABLE sourcing_searches (
      id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, name varchar(120) NOT NULL,
      kind varchar(16) NOT NULL CHECK (kind IN ('products','suppliers','buyers','rfqs')),
      criteria jsonb NOT NULL DEFAULT '{}', paused boolean NOT NULL DEFAULT false,
      seen_ids jsonb NOT NULL DEFAULT '[]', new_ids jsonb NOT NULL DEFAULT '[]', last_error varchar(120),
      new_count integer NOT NULL DEFAULT 0,
      next_run_at timestamptz NOT NULL DEFAULT now(), checked_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_sourcing_search_due ON sourcing_searches(paused,next_run_at)")
    op.execute("CREATE INDEX ix_sourcing_search_owner ON sourcing_searches(organization_id,user_id)")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = """(current_setting('app.bypass_rls',true)='true' OR
          (organization_id::text=current_setting('app.current_org_id',true)
           AND user_id::text=current_setting('app.current_user_id',true)))"""
        op.execute(f"CREATE POLICY {table}_owner ON {table} USING {predicate} WITH CHECK {predicate}")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
              GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
