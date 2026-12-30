"""Tests for the canonical 9-stage CRM lifecycle on OutreachProspect."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from sqlalchemy import CheckConstraint

from app.models.outreach import (
    CANONICAL_LIFECYCLE_STAGES,
    LEGACY_TO_LIFECYCLE_STAGE,
    OutreachProspect,
    map_legacy_stage_to_lifecycle,
)

EXPECTED_CANONICAL_STAGES = (
    "DISCOVERED",
    "EVIDENCE_CHECKED",
    "CONTACTED",
    "REPLIED",
    "QUALIFIED",
    "RFQ_RECEIVED",
    "NEGOTIATION",
    "ORDER_CONFIRMED",
    "REPEAT_CUSTOMER",
)

EXPECTED_LEGACY_MAPPING = {
    "new": "DISCOVERED",
    "researched": "EVIDENCE_CHECKED",
    "ready": "EVIDENCE_CHECKED",
    "drafted": "EVIDENCE_CHECKED",
    "contacted": "CONTACTED",
    "replied": "REPLIED",
    "meeting": "QUALIFIED",
    "won": "ORDER_CONFIRMED",
    "lost": "DISCOVERED",
}

BUYING_INTENT_STAGES = {
    "RFQ_RECEIVED",
    "NEGOTIATION",
    "ORDER_CONFIRMED",
    "REPEAT_CUSTOMER",
}


def _load_migration_module():
    migration_path = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "l6f7a8b9c0d1_intel_tenant_isolation_and_durable_jobs.py"
    )
    spec = importlib.util.spec_from_file_location("l6f7a8b9c0d1_intel_tenant_isolation_and_durable_jobs", migration_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_canonical_lifecycle_stages_exact_order_and_count():
    assert len(CANONICAL_LIFECYCLE_STAGES) == 9
    assert tuple(CANONICAL_LIFECYCLE_STAGES) == EXPECTED_CANONICAL_STAGES


def test_legacy_mapping_deterministic_and_complete():
    assert LEGACY_TO_LIFECYCLE_STAGE == EXPECTED_LEGACY_MAPPING
    for legacy_stage, expected in EXPECTED_LEGACY_MAPPING.items():
        assert map_legacy_stage_to_lifecycle(legacy_stage) == expected
        assert map_legacy_stage_to_lifecycle(legacy_stage.upper()) == expected
        assert map_legacy_stage_to_lifecycle(f"  {legacy_stage}  ") == expected
        assert map_legacy_stage_to_lifecycle(legacy_stage) in CANONICAL_LIFECYCLE_STAGES


def test_directory_listings_never_auto_promote_to_buying_intent():
    for pre_contact_stage in ("new", "researched", "ready", "drafted", "lost"):
        mapped = map_legacy_stage_to_lifecycle(pre_contact_stage)
        assert mapped not in BUYING_INTENT_STAGES


def test_unknown_stage_falls_back_to_discovered():
    for unknown in ("", "   ", "unknown", "rfq", "negotiating", "bogus_stage"):
        assert map_legacy_stage_to_lifecycle(unknown) == "DISCOVERED"


def test_model_preserves_legacy_stage_and_defines_lifecycle_constraint_and_index():
    table = OutreachProspect.__table__

    # Legacy column stays intact
    assert "stage" in table.c
    assert table.c.stage.nullable is False

    # New lifecycle_stage column
    assert "lifecycle_stage" in table.c
    lifecycle_col = table.c.lifecycle_stage
    assert lifecycle_col.nullable is False
    assert lifecycle_col.type.length == 32
    assert lifecycle_col.default is not None
    assert lifecycle_col.default.arg == "DISCOVERED"
    assert lifecycle_col.server_default is not None
    assert str(lifecycle_col.server_default.arg) == "DISCOVERED"

    # Both check constraints present
    check_constraints = {
        c.name: str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)
    }
    assert "ck_outreach_prospect_stage" in check_constraints
    assert "ck_outreach_prospect_lifecycle_stage" in check_constraints

    lifecycle_sql = check_constraints["ck_outreach_prospect_lifecycle_stage"]
    for stage in EXPECTED_CANONICAL_STAGES:
        assert f"'{stage}'" in lifecycle_sql

    # Index on (organization_id, lifecycle_stage) present
    indexes = {idx.name: [col.name for col in idx.columns] for idx in table.indexes}
    assert indexes.get("ix_outreach_prospects_org_lifecycle_stage") == [
        "organization_id",
        "lifecycle_stage",
    ]
    assert indexes.get("ix_outreach_prospects_org_stage") == [
        "organization_id",
        "stage",
    ]


def test_migration_revision_metadata_and_symbols():
    migration = _load_migration_module()
    assert migration.revision == "l6f7a8b9c0d1"
    assert migration.down_revision == "k5e6f7a8b9c0"
    assert callable(migration.upgrade)
    assert callable(migration.downgrade)
    source = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "l6f7a8b9c0d1_intel_tenant_isolation_and_durable_jobs.py"
    ).read_text(encoding="utf-8")
    assert "lifecycle_stage" in source
    assert "ck_outreach_prospect_lifecycle_stage" in source
    assert "ix_outreach_prospects_org_lifecycle_stage" in source
    assert "WHEN 'lost' THEN 'DISCOVERED'" in source
