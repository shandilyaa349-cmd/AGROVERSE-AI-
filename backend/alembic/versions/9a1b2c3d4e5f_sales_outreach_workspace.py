"""Persist the agriculture Sales & Outreach workspace."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "9a1b2c3d4e5f"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def _uuid(
    name: str,
    *,
    nullable: bool = False,
    fk: str | None = None,
    primary_key: bool = False,
):
    args = [sa.UUID(),]
    if fk:
        args.append(sa.ForeignKey(fk, ondelete="CASCADE" if not nullable else "SET NULL"))
    return sa.Column(name, *args, nullable=nullable, primary_key=primary_key)


def upgrade() -> None:
    op.create_table(
        "outreach_prospects",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("created_by_user_id", fk="users.id"),
        _uuid("source_company_id", nullable=True, fk="companies.id"),
        _uuid("source_job_id", nullable=True, fk="research_jobs.id"),
        sa.Column("company_name", sa.String(220), nullable=False),
        sa.Column("domain", sa.String(255), nullable=True),
        sa.Column("website", sa.String(500), nullable=True),
        sa.Column("country", sa.String(80), nullable=True),
        sa.Column("role", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("category_slug", sa.String(80), nullable=True),
        sa.Column("hs_code", sa.String(20), nullable=True),
        sa.Column("contact_name", sa.String(180), nullable=True),
        sa.Column("contact_title", sa.String(180), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("normalized_email", sa.String(255), nullable=True),
        sa.Column("contact_status", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("verification_source", sa.String(120), nullable=True),
        sa.Column("verification_url", sa.String(500), nullable=True),
        sa.Column("opt_in_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opt_in_basis", sa.String(255), nullable=True),
        sa.Column("stage", sa.String(20), nullable=False, server_default="new"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_researched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('buyer', 'supplier', 'unknown')", name="ck_outreach_prospect_role"),
        sa.CheckConstraint("contact_status IN ('unknown', 'verified', 'risky', 'invalid')", name="ck_outreach_prospect_contact_status"),
        sa.CheckConstraint("stage IN ('new', 'researched', 'ready', 'drafted', 'contacted', 'replied', 'meeting', 'won', 'lost')", name="ck_outreach_prospect_stage"),
        sa.UniqueConstraint("organization_id", "source_company_id", name="uq_outreach_prospect_source_company"),
    )
    op.create_index("ix_outreach_prospects_organization_id", "outreach_prospects", ["organization_id"])
    op.create_index("ix_outreach_prospects_org_stage", "outreach_prospects", ["organization_id", "stage"])
    op.create_index("ix_outreach_prospects_org_email", "outreach_prospects", ["organization_id", "normalized_email"])

    op.create_table(
        "outreach_evidence",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("prospect_id", fk="outreach_prospects.id"),
        _uuid("source_job_id", nullable=True, fk="research_jobs.id"),
        sa.Column("source_url", sa.String(500), nullable=False),
        sa.Column("evidence_kind", sa.String(60), nullable=False, server_default="company_profile"),
        sa.Column("claim", sa.String(500), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_outreach_evidence_organization_id", "outreach_evidence", ["organization_id"])
    op.create_index("ix_outreach_evidence_org_prospect", "outreach_evidence", ["organization_id", "prospect_id"])
    op.create_index("ix_outreach_evidence_source_url", "outreach_evidence", ["organization_id", "source_url"])

    op.create_table(
        "outreach_campaigns",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("created_by_user_id", fk="users.id"),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("product_context", sa.Text(), nullable=True),
        sa.Column("category_slug", sa.String(80), nullable=True),
        sa.Column("hs_code", sa.String(20), nullable=True),
        sa.Column("destination_country", sa.String(80), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("approval_required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'active', 'paused', 'completed')", name="ck_outreach_campaign_status"),
    )
    op.create_index("ix_outreach_campaigns_organization_id", "outreach_campaigns", ["organization_id"])
    op.create_index("ix_outreach_campaigns_org_status", "outreach_campaigns", ["organization_id", "status"])

    op.create_table(
        "outreach_campaign_steps",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("campaign_id", fk="outreach_campaigns.id"),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("step_type", sa.String(20), nullable=False, server_default="email"),
        sa.Column("delay_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subject_template", sa.String(255), nullable=True),
        sa.Column("body_template", sa.Text(), nullable=True),
        sa.Column("settings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("step_type IN ('email', 'task', 'wait')", name="ck_outreach_campaign_step_type"),
        sa.CheckConstraint("delay_days >= 0", name="ck_outreach_campaign_step_delay_days"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("campaign_id", "step_number", name="uq_outreach_campaign_step_order"),
    )
    op.create_index("ix_outreach_campaign_steps_organization_id", "outreach_campaign_steps", ["organization_id"])
    op.create_index("ix_outreach_campaign_steps_campaign_id", "outreach_campaign_steps", ["campaign_id"])
    op.create_index("ix_outreach_campaign_steps_org_campaign", "outreach_campaign_steps", ["organization_id", "campaign_id"])

    op.create_table(
        "outreach_message_drafts",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("created_by_user_id", fk="users.id"),
        _uuid("prospect_id", fk="outreach_prospects.id"),
        _uuid("campaign_id", nullable=True, fk="outreach_campaigns.id"),
        _uuid("campaign_step_id", nullable=True, fk="outreach_campaign_steps.id"),
        _uuid("source_job_id", nullable=True, fk="research_jobs.id"),
        sa.Column("recipient_name", sa.String(180), nullable=True),
        sa.Column("recipient_email", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_approval"),
        _uuid("approved_by_user_id", nullable=True, fk="users.id"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_used", sa.String(60), nullable=True),
        sa.Column("provider_message_id", sa.String(255), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("dedupe_key", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'pending_approval', 'approved', 'sent', 'rejected', 'failed')", name="ck_outreach_message_status"),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_outreach_message_dedupe"),
    )
    op.create_index("ix_outreach_message_drafts_organization_id", "outreach_message_drafts", ["organization_id"])
    op.create_index("ix_outreach_message_drafts_org_status", "outreach_message_drafts", ["organization_id", "status"])
    op.create_index("ix_outreach_message_drafts_org_campaign_step", "outreach_message_drafts", ["organization_id", "campaign_step_id"])

    op.create_table(
        "outreach_replies",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("prospect_id", fk="outreach_prospects.id"),
        _uuid("campaign_id", nullable=True, fk="outreach_campaigns.id"),
        sa.Column("external_message_id", sa.String(255), nullable=True),
        sa.Column("direction", sa.String(20), nullable=False, server_default="inbound"),
        sa.Column("subject", sa.String(255), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(80), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="unread"),
        sa.Column("source", sa.String(80), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("direction IN ('inbound', 'outbound')", name="ck_outreach_reply_direction"),
        sa.CheckConstraint("status IN ('unread', 'needs_review', 'responded', 'closed', 'opted_out')", name="ck_outreach_reply_status"),
        sa.UniqueConstraint("organization_id", "external_message_id", name="uq_outreach_reply_external_id"),
    )
    op.create_index("ix_outreach_replies_organization_id", "outreach_replies", ["organization_id"])
    op.create_index("ix_outreach_replies_org_status", "outreach_replies", ["organization_id", "status"])

    op.create_table(
        "outreach_activities",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        _uuid("actor_user_id", nullable=True, fk="users.id"),
        _uuid("prospect_id", nullable=True, fk="outreach_prospects.id"),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_outreach_activities_organization_id", "outreach_activities", ["organization_id"])
    op.create_index("ix_outreach_activities_org_created", "outreach_activities", ["organization_id", "created_at"])

    op.create_table(
        "outreach_approvals",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        sa.Column("resource_type", sa.String(30), nullable=False),
        _uuid("resource_id"),
        _uuid("requested_by_user_id", fk="users.id"),
        _uuid("reviewed_by_user_id", nullable=True, fk="users.id"),
        sa.Column("state", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "resource_type IN ('campaign', 'campaign_step', 'message_draft', 'reply', 'prospect')",
            name="ck_outreach_approval_resource_type",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'approved', 'rejected', 'withdrawn')",
            name="ck_outreach_approval_state",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outreach_approvals_organization_id", "outreach_approvals", ["organization_id"])
    op.create_index("ix_outreach_approvals_org_resource", "outreach_approvals", ["organization_id", "resource_type", "resource_id"])
    op.create_index("ix_outreach_approvals_org_state", "outreach_approvals", ["organization_id", "state"])

    op.create_table(
        "outreach_audit_events",
        _uuid("id", primary_key=True),
        _uuid("organization_id", fk="organizations.id"),
        sa.Column("resource_type", sa.String(30), nullable=False),
        _uuid("resource_id"),
        _uuid("actor_user_id", nullable=True, fk="users.id"),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("previous_state", sa.String(30), nullable=True),
        sa.Column("new_state", sa.String(30), nullable=True),
        sa.Column("details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("request_id", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "resource_type IN ('campaign', 'campaign_step', 'message_draft', 'reply', 'prospect', 'evidence', 'activity')",
            name="ck_outreach_audit_resource_type",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outreach_audit_events_organization_id", "outreach_audit_events", ["organization_id"])
    op.create_index("ix_outreach_audit_org_resource_created", "outreach_audit_events", ["organization_id", "resource_type", "resource_id", "created_at"])
    op.create_index("ix_outreach_audit_org_action_created", "outreach_audit_events", ["organization_id", "action", "created_at"])

    if op.get_bind().dialect.name == "postgresql":
        tables = [
            "outreach_prospects",
            "outreach_evidence",
            "outreach_campaigns",
            "outreach_campaign_steps",
            "outreach_message_drafts",
            "outreach_replies",
            "outreach_activities",
            "outreach_approvals",
            "outreach_audit_events",
        ]
        for table in tables:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"""CREATE POLICY {table}_tenant_policy ON {table} FOR ALL USING (
                    current_setting('app.bypass_rls', true) = 'true'
                    OR current_setting('app.current_role', true) IN ('admin', 'moderator')
                    OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
                ) WITH CHECK (
                    current_setting('app.bypass_rls', true) = 'true'
                    OR current_setting('app.current_role', true) IN ('admin', 'moderator')
                    OR organization_id::text = NULLIF(current_setting('app.current_org_id', true), '')
                )"""
            )
            op.execute(
                f"""DO $$ BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agroverse') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO agroverse;
                    END IF;
                END $$"""
            )


def downgrade() -> None:
    op.drop_index("ix_outreach_audit_org_action_created", table_name="outreach_audit_events")
    op.drop_index("ix_outreach_audit_org_resource_created", table_name="outreach_audit_events")
    op.drop_index("ix_outreach_audit_events_organization_id", table_name="outreach_audit_events")
    op.drop_table("outreach_audit_events")

    op.drop_index("ix_outreach_approvals_org_state", table_name="outreach_approvals")
    op.drop_index("ix_outreach_approvals_org_resource", table_name="outreach_approvals")
    op.drop_index("ix_outreach_approvals_organization_id", table_name="outreach_approvals")
    op.drop_table("outreach_approvals")

    op.drop_index("ix_outreach_message_drafts_org_campaign_step", table_name="outreach_message_drafts")
    op.drop_column("outreach_message_drafts", "campaign_step_id")

    op.drop_index("ix_outreach_campaign_steps_org_campaign", table_name="outreach_campaign_steps")
    op.drop_index("ix_outreach_campaign_steps_campaign_id", table_name="outreach_campaign_steps")
    op.drop_index("ix_outreach_campaign_steps_organization_id", table_name="outreach_campaign_steps")
    op.drop_table("outreach_campaign_steps")

    for table in ("outreach_activities", "outreach_replies", "outreach_message_drafts", "outreach_campaigns", "outreach_evidence", "outreach_prospects"):
        op.drop_table(table)
