"""Add tenant-scoped enterprise roles, settings, invitations and reviews."""
from alembic import op

revision = "b7c8d9e0f1a2"
down_revision = "a9b8c7d6e5f4"
branch_labels = None
depends_on = None

TABLES = ("workspace_settings", "workspace_invites", "workspace_shares", "workspace_approvals")


def upgrade():
    op.execute("SELECT set_config('app.bypass_rls','true',true)")
    op.execute("""ALTER TABLE memberships ADD COLUMN workspace_role varchar(30), ADD CONSTRAINT ck_workspace_role
      CHECK (workspace_role IS NULL OR workspace_role IN ('owner','admin','procurement_manager','supplier_manager','research_analyst','finance_viewer','team_member'))""")
    op.execute("""UPDATE memberships SET workspace_role=CASE WHEN is_primary THEN 'owner'
      WHEN role='buyer' THEN 'procurement_manager' WHEN role='supplier' THEN 'supplier_manager' ELSE 'team_member' END""")
    op.execute("""CREATE TABLE workspace_settings (organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
      approval_rules jsonb NOT NULL DEFAULT '{}', ai_settings jsonb NOT NULL DEFAULT '{}')""")
    op.execute("""CREATE TABLE workspace_invites (id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      email_digest varchar(64) NOT NULL, token_digest varchar(64) NOT NULL UNIQUE, role varchar(30) NOT NULL,
      trade_role varchar(20) NOT NULL, created_by uuid NOT NULL REFERENCES users(id), expires_at timestamptz NOT NULL,
      revoked_at timestamptz, accepted_at timestamptz, created_at timestamptz NOT NULL)""")
    op.execute("""CREATE TABLE workspace_shares (id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      owner_id uuid NOT NULL REFERENCES users(id), resource_type varchar(30) NOT NULL, resource_id uuid NOT NULL,
      title varchar(200) NOT NULL, collection varchar(100), created_at timestamptz NOT NULL,
      CONSTRAINT uq_workspace_share UNIQUE(organization_id,resource_type,resource_id))""")
    op.execute("""CREATE TABLE workspace_approvals (id uuid PRIMARY KEY, organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      action varchar(30) NOT NULL, target varchar(120) NOT NULL, digest varchar(64) NOT NULL, summary jsonb NOT NULL,
      requested_by uuid NOT NULL REFERENCES users(id), decided_by uuid REFERENCES users(id), status varchar(20) NOT NULL,
      created_at timestamptz NOT NULL, decided_at timestamptz)""")
    op.execute("CREATE INDEX ix_workspace_approval_org_status ON workspace_approvals(organization_id,status,created_at)")
    for table in ("workspace_invites", "workspace_shares"):
        op.execute(f"CREATE INDEX ix_{table}_org ON {table}(organization_id)")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON {table} USING
          (current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))
          WITH CHECK (current_setting('app.bypass_rls',true)='true' OR organization_id::text=current_setting('app.current_org_id',true))""")
        for role in ("agroverse", "agroverse_runtime"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
              GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def downgrade():
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE memberships DROP CONSTRAINT ck_workspace_role, DROP COLUMN workspace_role")
