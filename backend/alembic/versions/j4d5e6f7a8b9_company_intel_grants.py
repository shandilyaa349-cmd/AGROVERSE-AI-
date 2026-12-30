"""Grant runtime role privileges on company intelligence tables.

Revision ID: j4d5e6f7a8b9
Revises: i3c4d5e6f7a8
"""

from alembic import op

revision = "j4d5e6f7a8b9"
down_revision = "i3c4d5e6f7a8"
branch_labels = None
depends_on = None

RUNTIME_ROLES = ("agroverse", "agroverse_runtime", "agroverse_test")
INTEL_TABLES = ("intel_companies", "intel_evidence", "intel_research_jobs", "intel_provider_runs")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    tables_sql = ", ".join(INTEL_TABLES)
    for role in RUNTIME_ROLES:
        op.execute(
            f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON {tables_sql} TO {role};
                END IF;
            END $$"""
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    tables_sql = ", ".join(INTEL_TABLES)
    for role in RUNTIME_ROLES:
        op.execute(
            f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    REVOKE SELECT, INSERT, UPDATE, DELETE ON {tables_sql} FROM {role};
                END IF;
            END $$"""
        )
