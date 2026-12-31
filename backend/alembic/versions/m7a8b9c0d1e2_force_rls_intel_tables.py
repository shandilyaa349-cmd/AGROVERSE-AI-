"""Enforce FORCE ROW LEVEL SECURITY on intel_provider_runs and intel_demand_signals."""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "m7a8b9c0d1e2"
down_revision: str | None = "l6f7a8b9c0d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE intel_provider_runs FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE intel_demand_signals FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE intel_provider_runs NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE intel_demand_signals NO FORCE ROW LEVEL SECURITY")
