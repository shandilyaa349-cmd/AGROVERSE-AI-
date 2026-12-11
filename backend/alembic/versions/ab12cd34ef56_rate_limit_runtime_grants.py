"""Grant durable rate-limit table access to configured runtime roles."""

from alembic import op

revision = "ab12cd34ef56"
down_revision = "9a1b2c3d4e5f"
branch_labels = None
depends_on = None


def _grant_or_revoke(action: str) -> None:
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                {action} SELECT, INSERT, UPDATE, DELETE ON api_rate_limit_windows TO {role};
            END IF;
        END $$""")


def upgrade() -> None:
    _grant_or_revoke("GRANT")


def downgrade() -> None:
    _grant_or_revoke("REVOKE")
