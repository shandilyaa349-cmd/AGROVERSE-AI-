"""Focused contract tests for the persisted outreach data model."""

from __future__ import annotations

import ast
from pathlib import Path

from app.models import (
    OutreachActivity,
    OutreachApproval,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignStep,
    OutreachEvidence,
    OutreachMessageDraft,
    OutreachProspect,
    OutreachReply,
)
from app.models import outreach as outreach_models

OUTREACH_TABLES = {
    "outreach_prospects",
    "outreach_evidence",
    "outreach_campaigns",
    "outreach_campaign_steps",
    "outreach_message_drafts",
    "outreach_replies",
    "outreach_activities",
    "outreach_approvals",
    "outreach_audit_events",
}


def test_outreach_models_are_tenant_scoped() -> None:
    models = (
        OutreachProspect,
        OutreachEvidence,
        OutreachCampaign,
        OutreachCampaignStep,
        OutreachMessageDraft,
        OutreachReply,
        OutreachActivity,
        OutreachApproval,
        OutreachAuditEvent,
    )

    assert {model.__tablename__ for model in models} == OUTREACH_TABLES
    for model in models:
        organization_id = model.__table__.c.organization_id
        assert organization_id.nullable is False


def test_outreach_models_include_campaign_step_and_approval_audit_state() -> None:
    assert "campaign_step_id" in OutreachMessageDraft.__table__.c
    assert "step_number" in OutreachCampaignStep.__table__.c
    assert "state" in OutreachApproval.__table__.c
    assert "action" in OutreachAuditEvent.__table__.c
    assert "ck_outreach_approval_state" in {c.name for c in OutreachApproval.__table__.constraints}
    assert "ck_outreach_audit_resource_type" in {c.name for c in OutreachAuditEvent.__table__.constraints}


def test_outreach_model_exports_reference_defined_models() -> None:
    assert "ApprovalEvent" not in outreach_models.__all__
    assert all(hasattr(outreach_models, name) for name in outreach_models.__all__)


def test_outreach_migration_has_one_head_and_primary_keys_for_new_tables() -> None:
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "9a1b2c3d4e5f_sales_outreach_workspace.py"
    )
    source = migration_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    create_tables = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "create_table"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    primary_key_ids = sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_uuid"
        and any(
            keyword.arg == "primary_key"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        )
    )

    assert create_tables == OUTREACH_TABLES
    assert primary_key_ids == len(OUTREACH_TABLES)
    assert 'down_revision = "f2a3b4c5d6e7"' in source
