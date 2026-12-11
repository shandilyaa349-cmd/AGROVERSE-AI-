"""Focused tests for tenant isolation, CRUD, and the dry-run approval gate."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import get_current_auth, get_rls_db
from app.crm_campaigns.router import router
from app.models import (
    ApprovalEvent,
    OutreachActivity,
    OutreachCampaign,
    OutreachEvidence,
    OutreachMessageDraft,
    OutreachProspect,
)


@pytest.fixture
def client_and_context() -> tuple[TestClient, dict[str, object]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    tables = [
        OutreachProspect.__table__,
        OutreachEvidence.__table__,
        OutreachCampaign.__table__,
        OutreachActivity.__table__,
        OutreachMessageDraft.__table__,
        ApprovalEvent.__table__,
    ]
    for table in tables:
        table.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    db = sessions()
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    context: dict[str, object] = {"org_id": uuid4(), "user_id": uuid4()}

    def auth() -> SimpleNamespace:
        return SimpleNamespace(**context)

    def db_dependency():
        yield db

    app.dependency_overrides[get_current_auth] = auth
    app.dependency_overrides[get_rls_db] = db_dependency
    try:
        with TestClient(app) as client:
            yield client, context
    finally:
        db.close()
        engine.dispose()


def _verified_prospect(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/v1/outreach-crm/prospects",
        json={
            "company_name": "Harvest Imports",
            "role": "buyer",
            "contact_name": "Asha Rao",
            "contact_email": "asha@example.com",
            "contact_status": "verified",
            "verification_source": "manual-review",
            "opt_in_verified": True,
            "opt_in_basis": "Requested supplier catalogue",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_crud_is_tenant_scoped_for_all_four_resources(client_and_context) -> None:
    client, context = client_and_context
    headers = {"Authorization": "Bearer test"}
    prospect = _verified_prospect(client, headers)
    prospect_id = prospect["id"]

    campaign = client.post(
        "/api/v1/outreach-crm/campaigns",
        json={"name": "UAE Rice Buyers", "objective": "Qualify import demand"},
        headers=headers,
    )
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()["id"]

    activity = client.post(
        "/api/v1/outreach-crm/activities",
        json={
            "prospect_id": prospect_id,
            "event_type": "qualification_note",
            "payload": {"requested_volume_mt": 20},
        },
        headers=headers,
    )
    assert activity.status_code == 201, activity.text
    activity_id = activity.json()["id"]

    draft = client.post(
        "/api/v1/outreach-crm/message-drafts",
        json={
            "prospect_id": prospect_id,
            "campaign_id": campaign_id,
            "subject": "Basmati rice supply",
            "body": "Hello Asha, may we share our catalogue?",
        },
        headers=headers,
    )
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]

    assert client.patch(
        f"/api/v1/outreach-crm/prospects/{prospect_id}",
        json={"notes": "Qualified for an initial catalogue conversation."},
        headers=headers,
    ).status_code == 200
    assert client.patch(
        f"/api/v1/outreach-crm/campaigns/{campaign_id}",
        json={"status": "active"},
        headers=headers,
    ).json()["status"] == "active"
    assert client.patch(
        f"/api/v1/outreach-crm/activities/{activity_id}",
        json={"event_type": "meeting"},
        headers=headers,
    ).json()["event_type"] == "meeting"
    assert client.patch(
        f"/api/v1/outreach-crm/message-drafts/{draft_id}",
        json={"subject": "Updated rice supply"},
        headers=headers,
    ).json()["subject"] == "Updated rice supply"

    context["org_id"] = uuid4()
    for path in (
        f"/api/v1/outreach-crm/prospects/{prospect_id}",
        f"/api/v1/outreach-crm/campaigns/{campaign_id}",
        f"/api/v1/outreach-crm/activities/{activity_id}",
        f"/api/v1/outreach-crm/message-drafts/{draft_id}",
    ):
        assert client.get(path, headers=headers).status_code == 404


def test_send_is_blocked_without_approval_and_never_calls_external_mail(client_and_context) -> None:
    client, _ = client_and_context
    headers = {"Authorization": "Bearer test"}
    prospect = _verified_prospect(client, headers)
    draft = client.post(
        "/api/v1/outreach-crm/message-drafts",
        json={
            "prospect_id": prospect["id"],
            "subject": "Quote",
            "body": "Please review this agricultural supply quote.",
        },
        headers=headers,
    )
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]

    blocked = client.post(f"/api/v1/outreach-crm/message-drafts/{draft_id}/send", headers=headers)
    assert blocked.status_code == 409
    assert "approval" in blocked.json()["detail"].lower()

    rejected = client.post(
        f"/api/v1/outreach-crm/message-drafts/{draft_id}/approve",
        json={"approval_confirmed": False},
        headers=headers,
    )
    assert rejected.status_code == 409

    # A new approval is only possible after the rejected draft is edited back to draft state.
    edited = client.patch(
        f"/api/v1/outreach-crm/message-drafts/{draft_id}",
        json={"subject": "Reviewed quote"},
        headers=headers,
    )
    assert edited.status_code == 200
    approved = client.post(
        f"/api/v1/outreach-crm/message-drafts/{draft_id}/approve",
        json={"approval_confirmed": True, "note": "Human reviewed exact content."},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    dry_run = client.post(f"/api/v1/outreach-crm/message-drafts/{draft_id}/send", headers=headers)
    assert dry_run.status_code == 200, dry_run.text
    assert dry_run.json()["status"] == "dry_run"
    assert dry_run.json()["would_send"] is True
    assert "no external email was sent" in dry_run.json()["message"].lower()


def test_service_import_and_router_are_new_only() -> None:
    """Keep this slice's integration surface explicit without touching existing models."""
    paths = {route.path for route in router.routes}
    assert "/outreach-crm/prospects" in paths
    assert "/outreach-crm/activities/{item_id}" in paths
    assert "/outreach-crm/campaigns/{item_id}" in paths
    assert "/outreach-crm/message-drafts/{item_id}/send" in paths
