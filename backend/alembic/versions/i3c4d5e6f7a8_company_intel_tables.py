"""Create persistent company intelligence tables with RLS on research jobs.

Revision ID: i3c4d5e6f7a8
Revises: h2b3c4d5e6f7
"""

import sqlalchemy as sa

from alembic import op

revision = "i3c4d5e6f7a8"
down_revision = "h2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intel_companies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=240), nullable=False),
        sa.Column("normalized_name", sa.String(length=240), nullable=False),
        sa.Column("country", sa.String(length=4), nullable=True),
        sa.Column("jurisdiction", sa.String(length=32), nullable=True),
        sa.Column("role_hint", sa.String(length=32), nullable=True),
        sa.Column("industry", sa.String(length=120), nullable=True),
        sa.Column("source_type", sa.String(length=16), nullable=False, server_default="external"),
        sa.Column("registration_number", sa.String(length=80), nullable=True),
        sa.Column("lei", sa.String(length=24), nullable=True),
        sa.Column("cik", sa.String(length=16), nullable=True),
        sa.Column("iec", sa.String(length=24), nullable=True),
        sa.Column("gstin", sa.String(length=24), nullable=True),
        sa.Column("apeda_rcmc", sa.String(length=48), nullable=True),
        sa.Column("website", sa.String(length=500), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("entity_status", sa.String(length=64), nullable=True),
        sa.Column("verification_state", sa.String(length=24), nullable=False, server_default="unverified"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("public_emails", sa.JSON(), nullable=False),
        sa.Column("public_phones", sa.JSON(), nullable=False),
        sa.Column("commodities", sa.JSON(), nullable=False),
        sa.Column("identifiers", sa.JSON(), nullable=False),
        sa.Column("raw_summary", sa.JSON(), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in (
        "name",
        "normalized_name",
        "country",
        "role_hint",
        "industry",
        "registration_number",
        "lei",
        "cik",
        "iec",
        "gstin",
        "apeda_rcmc",
        "verification_state",
    ):
        op.create_index(f"ix_intel_companies_{col}", "intel_companies", [col])

    op.create_table(
        "intel_evidence",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("intel_companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=48), nullable=False),
        sa.Column("source_name", sa.String(length=160), nullable=False),
        sa.Column("url", sa.String(length=600), nullable=False),
        sa.Column("license_note", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("snippet", sa.Text(), nullable=False, server_default=""),
        sa.Column("state", sa.String(length=24), nullable=False, server_default="unverified"),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_intel_evidence_company_id", "intel_evidence", ["company_id"])
    op.create_index("ix_intel_evidence_source_id", "intel_evidence", ["source_id"])

    op.create_table(
        "intel_research_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("query", sa.String(length=240), nullable=False),
        sa.Column("country", sa.String(length=4), nullable=True),
        sa.Column("product", sa.String(length=120), nullable=True),
        sa.Column("industry", sa.String(length=120), nullable=True),
        sa.Column("role_hint", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("ai_summary_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_intel_research_jobs_org_id", "intel_research_jobs", ["org_id"])
    op.create_index("ix_intel_research_jobs_status", "intel_research_jobs", ["status"])

    op.create_table(
        "intel_provider_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("provider_id", sa.String(length=48), nullable=False),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("query_text", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("elapsed_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("from_cache", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_intel_provider_runs_provider_id", "intel_provider_runs", ["provider_id"])
    op.create_index("ix_intel_provider_runs_status", "intel_provider_runs", ["status"])
    op.create_index("ix_intel_provider_runs_created_at", "intel_provider_runs", ["created_at"])

    # Enable RLS on tenant-scoped intel_research_jobs (PostgreSQL only)
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE intel_research_jobs ENABLE ROW LEVEL SECURITY")
        op.execute(
            """
            CREATE POLICY intel_research_jobs_org_isolation ON intel_research_jobs
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR org_id = current_setting('app.current_org_id', true)
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS intel_research_jobs_org_isolation ON intel_research_jobs")
    op.drop_table("intel_provider_runs")
    op.drop_table("intel_research_jobs")
    op.drop_table("intel_evidence")
    op.drop_table("intel_companies")
