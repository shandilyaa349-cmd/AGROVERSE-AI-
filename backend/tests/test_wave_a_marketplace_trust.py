"""Wave A verification: status endpoint, ProductMedia, PriceTiers, IdempotencyKey, SampleOrder, OrderReview."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.database import AdminSessionLocal, set_rls_context
from app.core.observability import init_observability
from app.main import app
from app.models import Company, OrderRecord, Product


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient, *, org_type: str, prefix: str) -> dict:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@wavea.example",
            "password": "StrongWaveAPassword123!",
            "full_name": f"WaveA {prefix}",
            "org_name": f"WaveA {prefix} Org {suffix}",
            "org_type": org_type,
            "country_code": "AE" if org_type == "buyer" else "IN",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _hdr(token: str, extra: dict | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if extra:
        headers.update(extra)
    return headers


def _seed_approved_product(supplier_org_id: str) -> tuple[str, str]:
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        org_uuid = uuid.UUID(supplier_org_id)
        company = admin.query(Company).filter(Company.organization_id == org_uuid).one()
        company.moderation_status = "approved"
        product = Product(
            company_id=company.id,
            organization_id=org_uuid,
            title=f"Wave A Basmati Rice {uuid.uuid4().hex[:6]}",
            slug=f"wavea-rice-{uuid.uuid4().hex[:8]}",
            category_slug="rice",
            hs_code="100630",
            origin_country="IN",
            moq=Decimal("10.000"),
            unit="mt",
            moderation_status="approved",
            is_demo=False,
        )
        admin.add(product)
        admin.commit()
        return str(company.id), str(product.id)
    finally:
        admin.close()


def test_public_status_and_observability_noop(client: TestClient) -> None:
    # Empty SENTRY_DSN safely returns False
    assert init_observability() is False
    res = client.get("/api/v1/status")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] in {"operational", "degraded"}
    assert "components" in body
    assert "database" in body["components"]
    assert "cache" in body["components"]


def test_wave_a_price_tiers_and_overlap_rejection(client: TestClient) -> None:
    supplier = _register(client, org_type="supplier", prefix="sup-tier")
    other = _register(client, org_type="supplier", prefix="other-tier")
    _, product_id = _seed_approved_product(supplier["org"]["id"])

    # Overlapping ranges rejected with 422
    overlap = client.put(
        f"/api/v1/products/{product_id}/price-tiers",
        headers=_hdr(supplier["access_token"]),
        json=[
            {"min_quantity": 1, "max_quantity": 20, "unit_price": 950, "currency": "USD"},
            {"min_quantity": 15, "max_quantity": 50, "unit_price": 900, "currency": "USD"},
        ],
    )
    assert overlap.status_code == 422

    # Non-owner denied with 403
    denied = client.put(
        f"/api/v1/products/{product_id}/price-tiers",
        headers=_hdr(other["access_token"]),
        json=[{"min_quantity": 1, "max_quantity": 10, "unit_price": 950, "currency": "USD"}],
    )
    assert denied.status_code == 403

    # Valid tiered pricing succeeds and is publicly readable
    ok = client.put(
        f"/api/v1/products/{product_id}/price-tiers",
        headers=_hdr(supplier["access_token"]),
        json=[
            {"min_quantity": 1, "max_quantity": 10, "unit_price": 950, "currency": "USD", "incoterm": "FOB"},
            {"min_quantity": 11, "max_quantity": 50, "unit_price": 900, "currency": "USD", "incoterm": "FOB"},
            {"min_quantity": 51, "unit_price": 860, "currency": "USD", "incoterm": "CIF"},
        ],
    )
    assert ok.status_code == 200, ok.text
    assert len(ok.json()) == 3

    listed = client.get(f"/api/v1/products/{product_id}/price-tiers")
    assert listed.status_code == 200
    assert len(listed.json()) == 3


def test_wave_a_sample_order_idempotency_and_transitions(client: TestClient) -> None:
    supplier = _register(client, org_type="supplier", prefix="sup-smp")
    buyer = _register(client, org_type="buyer", prefix="buy-smp")
    outsider = _register(client, org_type="buyer", prefix="out-smp")
    _, product_id = _seed_approved_product(supplier["org"]["id"])

    idem = f"smp-idem-{uuid.uuid4().hex}"
    payload = {
        "product_id": product_id,
        "quantity": 2.5,
        "unit": "kg",
        "shipping_address_note": "Dubai test warehouse",
    }
    first = client.post("/api/v1/samples", json=payload, headers=_hdr(buyer["access_token"], {"Idempotency-Key": idem}))
    assert first.status_code == 201, first.text
    sample_id = first.json()["id"]

    # Exact replay returns identical sample record
    replay = client.post("/api/v1/samples", json=payload, headers=_hdr(buyer["access_token"], {"Idempotency-Key": idem}))
    assert replay.status_code == 201
    assert replay.json()["id"] == sample_id

    # Same key with different payload returns 409
    mismatch = client.post(
        "/api/v1/samples",
        json={**payload, "quantity": 5},
        headers=_hdr(buyer["access_token"], {"Idempotency-Key": idem}),
    )
    assert mismatch.status_code == 409

    # Outsider cannot update
    assert (
        client.patch(
            f"/api/v1/samples/{sample_id}",
            json={"status": "approved"},
            headers=_hdr(outsider["access_token"]),
        ).status_code
        in {403, 404}
    )

    # Supplier approves & dispatches; buyer confirms receipt
    assert (
        client.patch(
            f"/api/v1/samples/{sample_id}",
            json={"status": "approved"},
            headers=_hdr(supplier["access_token"]),
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/samples/{sample_id}",
            json={"status": "dispatched", "courier_reference": "DHL-TEST-123"},
            headers=_hdr(supplier["access_token"]),
        ).status_code
        == 200
    )
    received = client.patch(
        f"/api/v1/samples/{sample_id}",
        json={"status": "received"},
        headers=_hdr(buyer["access_token"]),
    )
    assert received.status_code == 200
    assert received.json()["status"] == "received"


def test_wave_a_verified_order_review_lifecycle(client: TestClient) -> None:
    supplier = _register(client, org_type="supplier", prefix="sup-rev")
    buyer = _register(client, org_type="buyer", prefix="buy-rev")
    company_id, _ = _seed_approved_product(supplier["org"]["id"])

    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        order = OrderRecord(
            order_number=f"AGV-TST-{uuid.uuid4().hex[:8].upper()}",
            buyer_org_id=uuid.UUID(buyer["org"]["id"]),
            supplier_org_id=uuid.UUID(supplier["org"]["id"]),
            product_title="Basmati Rice Review Test",
            category_slug="rice",
            quantity=Decimal("25.000"),
            unit="mt",
            agreed_unit_price=Decimal("900.00"),
            agreed_total=Decimal("22500.00"),
            currency="USD",
            incoterm="FOB",
            status="agreed",
            is_live_payment_enabled=False,
            created_at=datetime.now(timezone.utc),
        )
        admin.add(order)
        admin.commit()
        order_id = str(order.id)
    finally:
        admin.close()

    review_body = {
        "rating_overall": 5,
        "rating_quality": 5,
        "rating_packaging": 4,
        "rating_communication": 5,
        "comment": "Clean grading and on-time documents.",
    }
    # Rejected before delivered status
    assert (
        client.post(f"/api/v1/orders/{order_id}/review", json=review_body, headers=_hdr(buyer["access_token"])).status_code
        == 409
    )

    # Mark delivered, review succeeds once, duplicate blocked
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        row = admin.get(OrderRecord, uuid.UUID(order_id))
        row.status = "delivered"
        admin.commit()
    finally:
        admin.close()

    created = client.post(f"/api/v1/orders/{order_id}/review", json=review_body, headers=_hdr(buyer["access_token"]))
    assert created.status_code == 201, created.text
    assert (
        client.post(f"/api/v1/orders/{order_id}/review", json=review_body, headers=_hdr(buyer["access_token"])).status_code
        == 409
    )

    summary = client.get(f"/api/v1/companies/{company_id}/reviews")
    assert summary.status_code == 200
    assert summary.json()["total_reviews"] == 1
    assert summary.json()["avg_overall"] == 5.0
