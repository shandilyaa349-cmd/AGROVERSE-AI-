"""Regression tests for tenant-scoped outreach source references."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.outreach import create_prospect
from app.crm_campaigns.schemas import ProspectCreate
from app.crm_campaigns.service import OutreachConflictError, OutreachCRMService


def _payload(source_company_id):
    return ProspectCreate(
        company_name="Tenant-safe buyer",
        role="buyer",
        source_company_id=source_company_id,
    )


def test_standard_outreach_rejects_company_from_another_tenant() -> None:
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    auth = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), role="buyer")

    with pytest.raises(HTTPException) as exc_info:
        create_prospect(_payload(uuid4()), db=db, auth=auth)

    assert exc_info.value.status_code == 404
    assert "organization" in str(exc_info.value.detail)
    filter_args = db.query.return_value.filter.call_args.args
    assert any("organization_id" in str(expression) for expression in filter_args)


def test_crm_service_rejects_unowned_company_before_persisting() -> None:
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    service = OutreachCRMService()

    with pytest.raises(OutreachConflictError, match="organization"):
        service.create_prospect(db, uuid4(), uuid4(), _payload(uuid4()))

    db.add.assert_not_called()
    db.commit.assert_not_called()
