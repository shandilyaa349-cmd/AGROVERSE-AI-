"""Add tenant isolation + RLS on intel_provider_runs and intel_demand_signals,
durable queue columns on intel_research_jobs, and idempotent intel link on outreach_prospects.

Revision ID: l6f7a8b9c0d1
Revises: k5e6f7a8b9c0
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "l6f7a8b9c0d1"
down_revision = "k5e6f7a8b9c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Tenant ownership on intel_provider_runs (legacy rows remain NULL/quarantined)
    op.add_column("intel_provider_runs", sa.Column("org_id", sa.String(length=64), nullable=True))
    op.create_index("ix_intel_provider_runs_org_id", "intel_provider_runs", ["org_id"])

    # 2. Tenant ownership + visibility scope on intel_demand_signals
    op.add_column("intel_demand_signals", sa.Column("org_id", sa.String(length=64), nullable=True))
    op.add_column(
        "intel_demand_signals",
        sa.Column("visibility", sa.String(length=16), nullable=False, server_default="quarantined"),
    )
    op.create_index("ix_intel_demand_signals_org_id", "intel_demand_signals", ["org_id"])
    op.create_index("ix_intel_demand_signals_visibility", "intel_demand_signals", ["visibility"])

    # Classify existing rows safely:
    # - public_procurement notices are genuinely public reference data
    # - internal_rfq or ambiguous rows without org_id remain quarantined (never leaked cross-tenant)
    op.execute(
        """
        UPDATE intel_demand_signals
        SET visibility = 'public'
        WHERE source_type = 'public_procurement'
        """
    )

    # 3. Durable PostgreSQL queue columns on intel_research_jobs
    op.add_column("intel_research_jobs", sa.Column("error_code", sa.String(length=64), nullable=True))
    op.add_column("intel_research_jobs", sa.Column("idempotency_key", sa.String(length=120), nullable=True))
    op.add_column(
        "intel_research_jobs",
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column("intel_research_jobs", sa.Column("worker_id", sa.String(length=120), nullable=True))
    op.add_column(
        "intel_research_jobs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("provider_ids_json", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("use_ollama_summary", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "intel_research_jobs",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_intel_research_jobs_idempotency_key", "intel_research_jobs", ["idempotency_key"])
    op.create_index("ix_intel_research_jobs_lease_expires_at", "intel_research_jobs", ["lease_expires_at"])
    op.create_index("ix_intel_research_jobs_next_run_at", "intel_research_jobs", ["next_run_at"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_intel_research_jobs_org_idempotency
            ON intel_research_jobs (org_id, idempotency_key)
            WHERE idempotency_key IS NOT NULL
            """
        )

    # 4. Idempotent tenant-scoped company-intelligence link and lifecycle_stage on outreach_prospects
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    outreach_cols = {col["name"] for col in inspector.get_columns("outreach_prospects")}
    outreach_checks = {ck["name"] for ck in inspector.get_check_constraints("outreach_prospects")}
    outreach_indexes = {ix["name"] for ix in inspector.get_indexes("outreach_prospects")}

    if "lifecycle_stage" not in outreach_cols:
        op.add_column(
            "outreach_prospects",
            sa.Column(
                "lifecycle_stage",
                sa.String(length=32),
                nullable=False,
                server_default="DISCOVERED",
            ),
        )
        op.execute(
            """
            UPDATE outreach_prospects
            SET lifecycle_stage = CASE stage
                WHEN 'new' THEN 'DISCOVERED'
                WHEN 'researched' THEN 'EVIDENCE_CHECKED'
                WHEN 'ready' THEN 'EVIDENCE_CHECKED'
                WHEN 'drafted' THEN 'EVIDENCE_CHECKED'
                WHEN 'contacted' THEN 'CONTACTED'
                WHEN 'replied' THEN 'REPLIED'
                WHEN 'meeting' THEN 'QUALIFIED'
                WHEN 'won' THEN 'ORDER_CONFIRMED'
                WHEN 'lost' THEN 'DISCOVERED'
                ELSE 'DISCOVERED'
            END
            """
        )
    if "ck_outreach_prospect_lifecycle_stage" not in outreach_checks:
        op.create_check_constraint(
            "ck_outreach_prospect_lifecycle_stage",
            "outreach_prospects",
            "lifecycle_stage IN ("
            "'DISCOVERED',"
            "'EVIDENCE_CHECKED',"
            "'CONTACTED',"
            "'REPLIED',"
            "'QUALIFIED',"
            "'RFQ_RECEIVED',"
            "'NEGOTIATION',"
            "'ORDER_CONFIRMED',"
            "'REPEAT_CUSTOMER'"
            ")",
        )
    if "ix_outreach_prospects_org_lifecycle_stage" not in outreach_indexes:
        op.create_index(
            "ix_outreach_prospects_org_lifecycle_stage",
            "outreach_prospects",
            ["organization_id", "lifecycle_stage"],
        )

    op.add_column(
        "outreach_prospects",
        sa.Column(
            "source_intel_company_id",
            postgresql.UUID(as_uuid=True) if bind.dialect.name == "postgresql" else sa.Uuid(as_uuid=True),
            sa.ForeignKey("intel_companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_outreach_prospect_source_intel_company",
        "outreach_prospects",
        ["organization_id", "source_intel_company_id"],
    )

    # 5. PostgreSQL Row-Level Security on tenant-scoped company intelligence tables
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE intel_provider_runs ENABLE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS intel_provider_runs_org_isolation ON intel_provider_runs")
        op.execute(
            """
            CREATE POLICY intel_provider_runs_org_isolation ON intel_provider_runs
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            """
        )

        op.execute("ALTER TABLE intel_demand_signals ENABLE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_org_isolation ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_select ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_insert ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_update ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_delete ON intel_demand_signals")
        # Public procurement notices are readable by all tenants, but writable ONLY under bypass_rls.
        # Private internal RFQs are readable/writable strictly by their owning organization.
        op.execute(
            """
            CREATE POLICY intel_demand_signals_select ON intel_demand_signals
            FOR SELECT
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR visibility = 'public'
                OR (
                    visibility = 'private'
                    AND org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            """
        )
        op.execute(
            """
            CREATE POLICY intel_demand_signals_insert ON intel_demand_signals
            FOR INSERT
            WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    visibility = 'private'
                    AND org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            """
        )
        op.execute(
            """
            CREATE POLICY intel_demand_signals_update ON intel_demand_signals
            FOR UPDATE
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    visibility = 'private'
                    AND org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    visibility = 'private'
                    AND org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            """
        )
        op.execute(
            """
            CREATE POLICY intel_demand_signals_delete ON intel_demand_signals
            FOR DELETE
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR (
                    visibility = 'private'
                    AND org_id IS NOT NULL
                    AND org_id = current_setting('app.current_org_id', true)
                )
            )
            """
        )

        # Tighten intel_research_jobs with WITH CHECK as well
        op.execute("DROP POLICY IF EXISTS intel_research_jobs_org_isolation ON intel_research_jobs")
        op.execute(
            """
            CREATE POLICY intel_research_jobs_org_isolation ON intel_research_jobs
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR org_id = current_setting('app.current_org_id', true)
            )
            WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR org_id = current_setting('app.current_org_id', true)
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS intel_provider_runs_org_isolation ON intel_provider_runs")
        op.execute("ALTER TABLE intel_provider_runs DISABLE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_org_isolation ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_select ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_insert ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_update ON intel_demand_signals")
        op.execute("DROP POLICY IF EXISTS intel_demand_signals_delete ON intel_demand_signals")
        op.execute("ALTER TABLE intel_demand_signals DISABLE ROW LEVEL SECURITY")
        op.execute("DROP INDEX IF EXISTS uq_intel_research_jobs_org_idempotency")
        op.execute("DROP POLICY IF EXISTS intel_research_jobs_org_isolation ON intel_research_jobs")
        op.execute(
            """
            CREATE POLICY intel_research_jobs_org_isolation ON intel_research_jobs
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR org_id = current_setting('app.current_org_id', true)
            )
            """
        )

    op.drop_constraint("uq_outreach_prospect_source_intel_company", "outreach_prospects", type_="unique")
    op.drop_column("outreach_prospects", "source_intel_company_id")

    inspector = sa.inspect(bind)
    outreach_cols = {col["name"] for col in inspector.get_columns("outreach_prospects")}
    outreach_checks = {ck["name"] for ck in inspector.get_check_constraints("outreach_prospects")}
    outreach_indexes = {ix["name"] for ix in inspector.get_indexes("outreach_prospects")}
    if "ix_outreach_prospects_org_lifecycle_stage" in outreach_indexes:
        op.drop_index("ix_outreach_prospects_org_lifecycle_stage", table_name="outreach_prospects")
    if "ck_outreach_prospect_lifecycle_stage" in outreach_checks:
        op.drop_constraint("ck_outreach_prospect_lifecycle_stage", "outreach_prospects", type_="check")
    if "lifecycle_stage" in outreach_cols:
        op.drop_column("outreach_prospects", "lifecycle_stage")

    for idx in (
        "ix_intel_research_jobs_next_run_at",
        "ix_intel_research_jobs_lease_expires_at",
        "ix_intel_research_jobs_idempotency_key",
    ):
        op.drop_index(idx, table_name="intel_research_jobs")
    for col in (
        "completed_at",
        "use_ollama_summary",
        "provider_ids_json",
        "cancel_requested",
        "next_run_at",
        "heartbeat_at",
        "lease_expires_at",
        "worker_id",
        "max_attempts",
        "attempts",
        "idempotency_key",
        "error_code",
    ):
        op.drop_column("intel_research_jobs", col)

    op.drop_index("ix_intel_demand_signals_visibility", table_name="intel_demand_signals")
    op.drop_index("ix_intel_demand_signals_org_id", table_name="intel_demand_signals")
    op.drop_column("intel_demand_signals", "visibility")
    op.drop_column("intel_demand_signals", "org_id")

    op.drop_index("ix_intel_provider_runs_org_id", table_name="intel_provider_runs")
    op.drop_column("intel_provider_runs", "org_id")
