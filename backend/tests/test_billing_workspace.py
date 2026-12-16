"""Synthetic billing acceptance checks. Run against the disposable database runner."""
import hashlib
import hmac
import json
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.core.security import create_email_verification_token
from app.main import app
from app.models.billing import BillingInvoice, BillingSubscription, BillingUsage
from app.models.organization import Membership
from app.services.billing import billing_manager, guard_storage, reserve_research

BASE = "/api/v1/billing"


def register(client):
    tag = secrets.token_hex(6)
    response = client.post("/api/v1/auth/register", json={"email": f"{tag}@billing.example",
        "password": "SyntheticBilling#2026", "full_name": "Synthetic Buyer", "org_name": "Synthetic " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201
    data = response.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data


def action(client, headers, path, payload, key=None):
    return client.post(BASE + path, headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())}, json=payload)


def test_billing_acceptance_and_webhooks(monkeypatch):
    app.state.security_runtime.rate_limiter.reset()
    secret = secrets.token_hex(32)
    monkeypatch.setattr(get_settings(), "BILLING_SIMULATION_WEBHOOK_SECRET", secret)
    with TestClient(app) as client:
        buyer, b = register(client)
        other, _ = register(client)
        assert client.get(BASE + "/plans").json()["preview"] is True
        initial = client.get(BASE + "/subscription", headers=buyer).json()
        assert initial["plan"] == "free" and initial["limits"]["research"] == 5
        assert initial["can_manage"]
        for i in range(5):
            r = client.post("/api/ask/jobs", headers={**buyer, "Idempotency-Key": f"research-{i}"},
                            json={"mode": "research", "goal": "Research basmati rice"})
            assert r.status_code == 201, r.text
        replay = client.post("/api/ask/jobs", headers={**buyer, "Idempotency-Key": "research-0"},
                             json={"mode": "research", "goal": "Research basmati rice"})
        assert replay.status_code == 201
        assert client.post("/api/ask/jobs", headers=buyer, json={"goal": "Another research run"}).status_code == 429
        assert client.get(BASE + "/subscription", headers=buyer).json()["usage"]["research"] == 5
        payload = {"plan": "pro_buyer", "interval": "annual", "currency": "INR"}
        assert action(client, buyer, "/subscription/plan", payload, "upgrade").status_code == 200
        assert action(client, buyer, "/subscription/plan", payload, "upgrade").status_code == 200
        assert action(client, buyer, "/subscription/plan", {**payload, "plan": "pro_supplier"}, "upgrade").status_code == 409
        assert client.post("/api/ask/jobs", headers=buyer, json={"goal": "Research turmeric"}).status_code == 201
        invoices = client.get(BASE + "/invoices", headers=buyer).json()
        assert len(invoices) == 1 and invoices[0]["simulated"]
        invoice_id = invoices[0]["id"]
        assert client.get(BASE + "/invoices/" + invoice_id + "/download", headers=other).status_code == 404
        assert client.get(BASE + "/invoices/" + invoice_id + "/download", headers=buyer).status_code == 200
        refund = {"invoice_id": invoice_id, "reason": "Synthetic review"}
        assert action(client, buyer, "/refund-requests", refund, "refund").status_code == 200
        assert action(client, buyer, "/refund-requests", refund, "refund").status_code == 200
        assert action(client, buyer, "/refund-requests", refund).status_code == 409
        assert action(client, buyer, "/subscription/cancel", {}, "cancel").json()["cancel_at_end"]
        assert client.get(BASE + "/admin/revenue", headers=buyer).status_code == 403
        with get_admin_session() as db:
            sub = db.get(BillingSubscription, uuid.UUID(b["org"]["id"]))
            ref = sub.provider_ref
        event = {"event_id": "synthetic-2", "reference": ref, "sequence": 2, "status": "past_due"}
        def send(data, valid=True):
            raw = json.dumps(data).encode()
            stamp = str(int(time.time()))
            sig = hmac.new(secret.encode(),
                           stamp.encode() + b"." + raw, hashlib.sha256).hexdigest() if valid else "invalid"
            return client.post(BASE + "/webhooks/simulator", content=raw,
                headers={"X-Billing-Timestamp": stamp, "X-Billing-Signature": sig})
        assert send(event, False).status_code == 401
        assert send(event).json()["status"] == "processed"
        assert send(event).json()["status"] == "duplicate"
        assert send({**event, "event_id": "synthetic-1", "sequence": 1, "status": "active"}).json()["status"] == "ignored"
        with get_admin_session() as db:
            assert db.get(BillingSubscription, uuid.UUID(b["org"]["id"])).status == "past_due"
            assert db.query(BillingInvoice).filter_by(organization_id=b["org"]["id"]).count() == 1


def test_trial_expiry_isolation_and_seat_guard():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        buyer, b = register(client)
        other, o = register(client)
        assert action(client, buyer, "/subscription/trial", {"plan": "pro_supplier"}).json()["status"] == "trial"
        assert action(client, buyer, "/subscription/trial", {"plan": "pro_supplier"}).status_code == 409
        with get_admin_session() as db:
            sub = db.get(BillingSubscription, uuid.UUID(b["org"]["id"]))
            sub.period_end = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()
        assert client.get(BASE + "/subscription", headers=buyer).json()["plan"] == "free"
        with SessionLocal() as db:
            set_rls_context(db, user_id=o["user"]["id"], org_id=o["org"]["id"], role="buyer")
            assert db.get(BillingSubscription, uuid.UUID(b["org"]["id"])) is None
            assert db.query(BillingUsage).filter_by(organization_id=b["org"]["id"]).count() == 0
        with get_admin_session() as db:
            db.add(Membership(user_id=uuid.UUID(o["user"]["id"]), organization_id=uuid.UUID(b["org"]["id"]),
                              role="buyer", is_primary=False))
            with pytest.raises(DBAPIError, match="Organization seat limit reached"):
                db.flush()
            db.rollback()
        with get_admin_session() as db:
            with pytest.raises(HTTPException) as exc:
                guard_storage(db, uuid.UUID(b["org"]["id"]), 101 * 1024**2)
            assert exc.value.status_code == 429
    with pytest.raises(HTTPException):
        billing_manager(SimpleNamespace(role="buyer", membership=SimpleNamespace(is_primary=False)))
    with pytest.raises(HTTPException):
        billing_manager(SimpleNamespace(role="moderator", membership=SimpleNamespace(is_primary=True)))


def test_simulation_cannot_be_enabled_in_production(monkeypatch):
    monkeypatch.setattr(get_settings(), "APP_ENV", "production")
    monkeypatch.setattr(get_settings(), "BILLING_SIMULATION_ENABLED", True)
    from app.services.billing import limits, simulation_enabled

    assert not simulation_enabled()
    assert limits(BillingSubscription(plan="pro_buyer", status="active", overrides={}))["research"] == 5


def test_seat_invitation_and_switch():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, a = register(client)
        recipient, b = register(client)
        assert action(client, owner, "/seats/invitations", {"email": b["user"]["email"], "role": "supplier"}).status_code == 409
        assert action(client, owner, "/subscription/plan", {"plan": "pro_buyer"}).status_code == 200
        invitation = action(client, owner, "/seats/invitations", {"email": b["user"]["email"], "role": "supplier"})
        assert invitation.status_code == 200, invitation.text
        token = invitation.json()["token"]
        assert action(client, owner, "/seats/accept", {"token": token}).status_code == 404
        assert action(client, recipient, "/seats/accept", {"token": token}).status_code == 403
        verification, _, _ = create_email_verification_token(user_id=uuid.UUID(b["user"]["id"]), email=b["user"]["email"])
        assert client.post("/api/v1/auth/verify-email/confirm", json={"token": verification}).status_code == 200
        accepted = action(client, recipient, "/seats/accept", {"token": token})
        assert accepted.status_code == 200, accepted.text
        assert action(client, recipient, "/seats/accept", {"token": token}).status_code == 409
        shared = {"Authorization": "Bearer " + accepted.json()["access_token"]}
        assert client.get(BASE + "/subscription", headers=shared).status_code == 403
        assert client.get(BASE + "/invoices", headers=shared).status_code == 403
        seats = client.get(BASE + "/seats", headers=owner).json()
        assert len(seats) == 2
        assert action(client, owner, "/subscription/plan", {"plan": "free"}).status_code == 409
        member = next(s for s in seats if not s["primary"])
        removed = client.delete(BASE + "/seats/" + member["membership_id"],
                                headers={**owner, "Idempotency-Key": "remove-seat"})
        assert removed.status_code == 200
        assert client.get(BASE + "/subscription", headers=shared).status_code == 401
        assert client.post(BASE + "/organizations/" + a["org"]["id"] + "/switch", headers=recipient).status_code == 404


def test_concurrent_research_reservations():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        _, data = register(client)
    org_id = uuid.UUID(data["org"]["id"])

    def reserve(i):
        with get_admin_session() as db:
            try:
                reserve_research(db, org_id, f"concurrent:{i}")
                db.commit()
                return True
            except HTTPException as exc:
                db.rollback()
                assert exc.status_code == 429
                return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(reserve, range(10))) == 5


def test_enterprise_contract_and_manual_invoice(monkeypatch):
    import os

    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, data = register(client)
        login = client.post("/api/v1/auth/login", json={"email": "admin.demo@agroverse.example",
            "password": os.environ["DEMO_SEED_PASSWORD"]})
        staff = {"Authorization": "Bearer " + login.json()["access_token"]}
        org = data["org"]["id"]
        now = datetime.now(UTC)
        contract = {"seats": 12, "research": 600, "storage": 20 * 1024**3, "reference": "Synthetic contract",
                    "starts": (now - timedelta(days=1)).isoformat(), "ends": (now + timedelta(days=30)).isoformat()}
        path = "/admin/organizations/" + org
        assert action(client, owner, path + "/contract", contract).status_code == 403
        assert action(client, staff, path + "/contract", contract).status_code == 200
        assert client.get(BASE + "/subscription", headers=owner).json()["limits"]["seats"] == 12
        invoice = {"currency": "INR", "amount_minor": 100000, "description": "Synthetic contract draft"}
        assert action(client, staff, path + "/manual-invoice", invoice, "draft").status_code == 200
        assert action(client, staff, path + "/manual-invoice", invoice, "draft").status_code == 200
        assert client.get(BASE + "/invoices", headers=owner).json()[0]["status"] == "draft"
        assert client.get(BASE + "/admin/revenue", headers=staff).status_code == 200
