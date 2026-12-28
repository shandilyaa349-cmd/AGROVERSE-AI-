"""Security verification for Stripe webhook authenticity, idempotency, ownership, and lifecycle rules.

Uses official stripe.WebhookSignature signing helpers with test-mode-only synthetic secrets.
Never calls Stripe over the network and never uses live credentials.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import stripe
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings, validate_production_configuration
from app.core.database import AdminSessionLocal, set_rls_context
from app.main import app
from app.models.billing import BillingSubscription
from app.services.billing import limits, require_feature

TEST_WEBHOOK_SECRET = "wh" + "sec_test_stripe_webhook_security_secret_1234567890"
TEST_API_KEY = "sk" + "_test_synthetic_never_live_1234567890"
PRICE_BUYER_MONTHLY = "price_test_pro_buyer_monthly"
PRICE_SUPPLIER_MONTHLY = "price_test_pro_supplier_monthly"


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _configure_stripe_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()
    monkeypatch.setenv("STRIPE_BILLING_ENABLED", "true")
    monkeypatch.setenv("STRIPE_SECRET_KEY", TEST_API_KEY)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", TEST_WEBHOOK_SECRET)
    monkeypatch.setenv("STRIPE_PRICE_PRO_BUYER_MONTHLY", PRICE_BUYER_MONTHLY)
    monkeypatch.setenv("STRIPE_PRICE_PRO_SUPPLIER_MONTHLY", PRICE_SUPPLIER_MONTHLY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _sign_stripe_payload(raw: bytes, secret: str = TEST_WEBHOOK_SECRET, ts: int | None = None) -> str:
    timestamp = ts if ts is not None else int(time.time())
    signed_payload = f"{timestamp}.{raw.decode('utf-8')}"
    signature = stripe.WebhookSignature._compute_signature(signed_payload, secret)
    return f"t={timestamp},v1={signature}"


def _register_and_bind_customer(client: TestClient, *, prefix: str) -> tuple[dict, str]:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@stripe-sec.example",
            "password": "StrongStripeTestPassword123!",
            "full_name": f"Stripe Sec {prefix}",
            "org_name": f"Stripe Sec Org {suffix}",
            "org_type": "buyer",
            "country_code": "AE",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    customer_id = f"cus_test_{uuid.uuid4().hex[:14]}"
    org_id = uuid.UUID(data["org"]["id"])
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        sub = admin.query(BillingSubscription).filter_by(organization_id=org_id).first()
        if not sub:
            now = datetime.now(UTC)
            sub = BillingSubscription(
                organization_id=org_id,
                plan="free",
                status="active",
                interval="monthly",
                currency="USD",
                period_start=now,
                period_end=now + timedelta(days=30),
                overrides={},
                payment_provider="stripe",
                stripe_customer_id=customer_id,
            )
            admin.add(sub)
        else:
            sub.payment_provider = "stripe"
            sub.stripe_customer_id = customer_id
        admin.commit()
    finally:
        admin.close()
    return data, customer_id


def _sub_event(
    *,
    event_id: str | None = None,
    event_type: str = "customer.subscription.updated",
    customer_id: str,
    subscription_id: str,
    status: str = "active",
    price_id: str = PRICE_BUYER_MONTHLY,
    created: int | None = None,
    period_end_offset_days: int = 30,
    org_id: str | None = None,
) -> dict:
    now_ts = int(time.time())
    period_end = now_ts + period_end_offset_days * 86400
    obj: dict = {
        "id": subscription_id,
        "customer": customer_id,
        "status": status,
        "current_period_start": now_ts,
        "current_period_end": period_end,
        "cancel_at_period_end": False,
        "items": {"data": [{"price": {"id": price_id}}]},
    }
    if org_id:
        obj["metadata"] = {"organization_id": org_id}
    return {
        "id": event_id or f"evt_test_{uuid.uuid4().hex[:16]}",
        "object": "event",
        "type": event_type,
        "created": created if created is not None else now_ts,
        "data": {"object": obj},
    }


def _post_webhook(client: TestClient, event: dict | bytes, *, signature: str | None = None, secret: str = TEST_WEBHOOK_SECRET):
    raw = event if isinstance(event, bytes) else json.dumps(event).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers["Stripe-Signature"] = signature
    elif secret:
        headers["Stripe-Signature"] = _sign_stripe_payload(raw, secret=secret)
    return client.post("/api/v1/billing/webhooks/stripe", content=raw, headers=headers)


def _get_sub(org_id: str) -> BillingSubscription:
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        return admin.query(BillingSubscription).filter_by(organization_id=uuid.UUID(org_id)).one()
    finally:
        admin.close()


def test_valid_signed_subscription_and_idempotent_replay(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="valid")
    org_id = user["org"]["id"]
    sub_id = f"sub_test_{uuid.uuid4().hex[:12]}"
    event = _sub_event(customer_id=customer_id, subscription_id=sub_id, org_id=org_id)

    res = _post_webhook(client, event)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "processed"

    sub = _get_sub(org_id)
    assert sub.plan == "pro_buyer"
    assert sub.status == "active"
    assert sub.payment_provider == "stripe"
    assert "xlsx_export" in limits(sub)["features"]

    # Replay exact same event -> duplicate, zero error/side effects
    replay = _post_webhook(client, event)
    assert replay.status_code == 200
    assert replay.json()["status"] == "duplicate"

    # Reusing same event_id with tampered payload -> 409 Conflict
    tampered = {**event, "data": {"object": {**event["data"]["object"], "status": "canceled"}}}
    conflict = _post_webhook(client, tampered)
    assert conflict.status_code == 409


def test_missing_invalid_modified_and_forged_webhooks_rejected(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="forged")
    org_id = user["org"]["id"]
    sub_id = f"sub_test_{uuid.uuid4().hex[:12]}"
    event = _sub_event(customer_id=customer_id, subscription_id=sub_id, org_id=org_id)
    raw = json.dumps(event).encode("utf-8")

    # 1. Missing signature
    assert client.post("/api/v1/billing/webhooks/stripe", content=raw).status_code == 400
    # 2. Invalid signature
    assert _post_webhook(client, event, signature="t=123,v1=deadbeef").status_code == 400
    # 3. Signed with wrong secret
    assert _post_webhook(client, event, secret="wh" + "sec_wrong_secret_0000000000000000").status_code == 400
    # 4. Valid signature for original body, then body modified in flight
    valid_sig = _sign_stripe_payload(raw)
    modified = raw.replace(b'"pro_buyer"', b'"enterprise"').replace(PRICE_BUYER_MONTHLY.encode(), b"price_evil")
    assert _post_webhook(client, modified, signature=valid_sig).status_code == 400
    # 5. Arbitrary forged JSON claiming paid
    forged_json = json.dumps({"isPaid": True, "plan": "enterprise", "org_id": org_id}).encode("utf-8")
    assert client.post("/api/v1/billing/webhooks/stripe", content=forged_json).status_code == 400

    assert _get_sub(org_id).plan == "free"


def test_missing_webhook_secret_fails_closed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "")
    get_settings.cache_clear()
    _, customer_id = _register_and_bind_customer(client, prefix="nosec")
    event = _sub_event(customer_id=customer_id, subscription_id=f"sub_{uuid.uuid4().hex[:10]}")
    assert _post_webhook(client, event).status_code == 503


def test_live_stripe_key_forbidden_outside_production() -> None:
    cfg = Settings(
        APP_ENV="staging",
        STRIPE_BILLING_ENABLED=True,
        STRIPE_SECRET_KEY="sk_live_should_never_be_allowed_in_staging",
        STRIPE_WEBHOOK_SECRET=TEST_WEBHOOK_SECRET,
        STRIPE_PRICE_PRO_BUYER_MONTHLY=PRICE_BUYER_MONTHLY,
    )
    with pytest.raises(RuntimeError, match="live keys are restricted to production"):
        validate_production_configuration(cfg)


def test_unsupported_event_and_unknown_price_grant_no_access(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="unsup")
    org_id = user["org"]["id"]

    ping = {"id": f"evt_ping_{uuid.uuid4().hex[:12]}", "type": "payment_intent.created", "created": int(time.time()), "data": {"object": {}}}
    res = _post_webhook(client, ping)
    assert res.status_code == 200
    assert res.json()["status"] == "ignored_unsupported"

    bad_price = _sub_event(
        customer_id=customer_id,
        subscription_id=f"sub_bad_{uuid.uuid4().hex[:10]}",
        price_id="price_unknown_attacker",
    )
    assert _post_webhook(client, bad_price).status_code == 400
    assert _get_sub(org_id).plan == "free"


def test_customer_a_cannot_upgrade_org_b(client: TestClient) -> None:
    _org_a, customer_a = _register_and_bind_customer(client, prefix="cust-a")
    org_b, _customer_b = _register_and_bind_customer(client, prefix="org-b")

    spoofed = _sub_event(
        customer_id=customer_a,
        subscription_id=f"sub_spoof_{uuid.uuid4().hex[:10]}",
        org_id=org_b["org"]["id"],
    )
    assert _post_webhook(client, spoofed).status_code == 400
    assert _get_sub(org_b["org"]["id"]).plan == "free"


def test_lifecycle_downgrades_and_out_of_order_protection(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="life")
    org_id = user["org"]["id"]
    sub_id = f"sub_life_{uuid.uuid4().hex[:10]}"
    t0 = int(time.time())

    # 1. Activate
    assert _post_webhook(client, _sub_event(customer_id=customer_id, subscription_id=sub_id, created=t0)).status_code == 200
    assert "xlsx_export" in limits(_get_sub(org_id))["features"]

    # 2. Payment failure -> immediate downgrade to Free entitlements
    inv_fail = {
        "id": f"evt_fail_{uuid.uuid4().hex[:12]}",
        "type": "invoice.payment_failed",
        "created": t0 + 10,
        "data": {"object": {"customer": customer_id, "subscription": sub_id}},
    }
    assert _post_webhook(client, inv_fail).status_code == 200
    assert "xlsx_export" not in limits(_get_sub(org_id))["features"]

    # 3. Server-side require_feature denies access with 402
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        with pytest.raises(HTTPException) as exc:
            require_feature(admin, uuid.UUID(org_id), "xlsx_export")
        assert exc.value.status_code == 402
    finally:
        admin.close()

    # 4. Reactivate at t0 + 20, then refund at t0 + 30
    assert _post_webhook(client, _sub_event(customer_id=customer_id, subscription_id=sub_id, created=t0 + 20)).status_code == 200
    refund = {
        "id": f"evt_ref_{uuid.uuid4().hex[:12]}",
        "type": "charge.refunded",
        "created": t0 + 30,
        "data": {"object": {"customer": customer_id, "amount": 8200, "amount_refunded": 8200}},
    }
    assert _post_webhook(client, refund).status_code == 200
    sub = _get_sub(org_id)
    assert sub.plan == "free"
    assert sub.revoked_reason == "refunded"

    # 5. Stale out-of-order active event (t0 + 25) MUST NOT resurrect refunded access
    stale = _post_webhook(client, _sub_event(customer_id=customer_id, subscription_id=sub_id, created=t0 + 25))
    assert stale.status_code == 200
    assert stale.json()["status"] == "ignored_stale"
    assert _get_sub(org_id).plan == "free"

    # 6. Even a newer active event MUST NOT resurrect a refunded subscription automatically
    resurrect = _post_webhook(client, _sub_event(customer_id=customer_id, subscription_id=sub_id, created=t0 + 40))
    assert resurrect.status_code == 200
    assert resurrect.json()["status"] == "ignored_revoked"
    assert _get_sub(org_id).plan == "free"


def test_dispute_and_deleted_subscription_and_checkout_rejects_extra_fields(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="disp")
    org_id = user["org"]["id"]
    sub_id = f"sub_disp_{uuid.uuid4().hex[:10]}"
    t0 = int(time.time())

    # Checkout strictly rejects client-supplied isPaid / user_id / organization_id / amount
    bad_checkout = client.post(
        "/api/v1/billing/checkout",
        headers={"Authorization": f"Bearer {user['access_token']}", "Idempotency-Key": "chk-extra-1"},
        json={"plan": "pro_buyer", "interval": "monthly", "isPaid": True, "amount": 0},
    )
    assert bad_checkout.status_code == 422

    # Active then disputed -> immediate Free
    assert _post_webhook(client, _sub_event(customer_id=customer_id, subscription_id=sub_id, created=t0)).status_code == 200
    dispute = {
        "id": f"evt_dsp_{uuid.uuid4().hex[:12]}",
        "type": "charge.dispute.created",
        "created": t0 + 10,
        "data": {"object": {"customer": customer_id}},
    }
    assert _post_webhook(client, dispute).status_code == 200
    assert _get_sub(org_id).revoked_reason == "disputed"
    assert _get_sub(org_id).plan == "free"

    # Deleted event cleanly marks canceled
    deleted = {
        "id": f"evt_del_{uuid.uuid4().hex[:12]}",
        "type": "customer.subscription.deleted",
        "created": t0 + 20,
        "data": {"object": {"id": sub_id, "customer": customer_id}},
    }
    assert _post_webhook(client, deleted).status_code == 200
    assert _get_sub(org_id).plan == "free"
    assert _get_sub(org_id).status == "canceled"


def test_expired_period_end_grants_no_paid_access(client: TestClient) -> None:
    user, customer_id = _register_and_bind_customer(client, prefix="exp")
    org_id = user["org"]["id"]
    sub_id = f"sub_exp_{uuid.uuid4().hex[:10]}"
    # Period ended yesterday -> strictly Free
    res = _post_webhook(
        client,
        _sub_event(customer_id=customer_id, subscription_id=sub_id, period_end_offset_days=-1),
    )
    assert res.status_code == 200
    assert "xlsx_export" not in limits(_get_sub(org_id))["features"]
