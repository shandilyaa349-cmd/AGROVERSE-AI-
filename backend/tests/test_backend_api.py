"""Comprehensive backend unit and PostgreSQL integration tests for AGROVERSE AI."""

from __future__ import annotations

import os
import secrets
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.categories import NonAgriculturalCategoryError, validate_agricultural_category
from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.main import app
from app.models import SavedLead
from app.services.email import LocalInboxEmailAdapter


@pytest.fixture(scope="module")
def client() -> TestClient:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _register_user(client: TestClient, *, org_type: str, country: str = "IN") -> dict:
    tag = secrets.token_hex(4)
    email = f"{org_type}_{tag}@agrotest.example"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword#2026",
            "full_name": f"Test {org_type.title()} {tag}",
            "org_name": f"Agro Test {org_type.title()} {tag}",
            "org_type": org_type,
            "country_code": country,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _login_demo(client: TestClient, email: str) -> dict:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": os.environ["DEMO_SEED_PASSWORD"]},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_blank_turnstile_token_allowed_when_not_enforced(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": "buyer.demo@agroverse.example",
            "password": os.environ["DEMO_SEED_PASSWORD"],
            "turnstile_token": "   ",
        },
    )
    assert resp.status_code == 200, resp.text


def test_health_and_readiness(client: TestClient) -> None:
    r1 = client.get("/health")
    assert r1.status_code == 200
    assert r1.json()["status"] == "ok"
    assert "x-request-id" in {k.lower() for k in r1.headers.keys()}

    r2 = client.get("/ready")
    assert r2.status_code == 200
    assert r2.json()["database"] == "connected"
    assert r2.json()["admin_database"] == "connected"


def test_agriculture_category_unit_validation() -> None:
    cat = validate_agricultural_category("rice", title="1121 Basmati Rice", hs_code="100630")
    assert cat.slug == "rice"

    with pytest.raises(NonAgriculturalCategoryError):
        validate_agricultural_category("electronics", title="Laptop", hs_code="847130")

    with pytest.raises(NonAgriculturalCategoryError):
        validate_agricultural_category("grains", title="Laptop Computer", hs_code="847130")

    with pytest.raises(NonAgriculturalCategoryError):
        validate_agricultural_category("grains", title="1121 Rice", hs_code="100630")

    with pytest.raises(NonAgriculturalCategoryError, match="title mentions 'rice'"):
        validate_agricultural_category("spices", title="rice", hs_code="091030")

    with pytest.raises(NonAgriculturalCategoryError, match="title mentions 'turmeric'"):
        validate_agricultural_category("spices", title="Turmeric Fingers", hs_code="090931")


def test_auth_refresh_rotation_logout_and_recovery(client: TestClient) -> None:
    reg = _register_user(client, org_type="buyer", country="AE")
    access = reg["access_token"]
    refresh_1 = reg["refresh_token"]
    email = reg["user"]["email"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == email

    # Refresh rotates token
    ref_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert ref_resp.status_code == 200
    refresh_2 = ref_resp.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reusing revoked refresh_1 fails with 401 and invalidates family
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert reused.status_code == 401

    # Logout and recovery flow via local test inbox
    client.post(
        "/api/v1/auth/logout",
        json={},
        headers={"Authorization": f"Bearer {access}"},
    )
    rec_req = client.post("/api/v1/auth/recovery/request", json={"email": email})
    assert rec_req.status_code == 202

    inbox = LocalInboxEmailAdapter(get_settings().LOCAL_EMAIL_INBOX_PATH)
    msgs = [m for m in inbox.list_messages(limit=30) if m.get("to") == email]
    assert msgs, "Expected recovery email in local test inbox"
    reset_token = msgs[0]["text_body"].strip().splitlines()[-1].strip()

    rec_conf = client.post(
        "/api/v1/auth/recovery/confirm",
        json={"token": reset_token, "new_password": "NewStrongPassword#2026"},
    )
    assert rec_conf.status_code == 200

    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewStrongPassword#2026"},
    )
    assert relogin.status_code == 200


def test_catalog_search_non_ag_enforcement_and_safe_csv(client: TestClient) -> None:
    sup = _register_user(client, org_type="supplier", country="IN")
    sup_headers = {"Authorization": f"Bearer {sup['access_token']}"}
    admin = _login_demo(client, "admin.demo@agroverse.example")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # Approve supplier company so products are publicly visible
    comps = client.get(
        "/api/v1/companies?page_size=100",
        headers=sup_headers,
    ).json()["items"]
    own_comp = next(c for c in comps if c["organization_id"] == sup["org"]["id"])
    mod = client.post(
        f"/api/v1/admin/moderation/companies/{own_comp['id']}",
        json={"status": "approved", "notes": "Approved for test"},
        headers=admin_headers,
    )
    assert mod.status_code == 200

    # Non-ag product blocked server-side with 422
    bad_prod = client.post(
        "/api/v1/products",
        json={
            "title": "Industrial CNC Machine",
            "category_slug": "machinery",
            "hs_code": "845710",
            "origin_country": "IN",
            "moq": "1",
            "unit": "mt",
        },
        headers=sup_headers,
    )
    assert bad_prod.status_code == 422

    # Valid agricultural product with formula-like variety_grade to test CSV neutralization
    good_prod = client.post(
        "/api/v1/products",
        json={
            "title": "Organic Turmeric Fingers Salem",
            "category_slug": "spices",
            "hs_code": "091030",
            "variety_grade": "=CMD|'/C calc'!A0",
            "origin_country": "IN",
            "destination_markets": ["DE", "US"],
            "moq": "5",
            "unit": "mt",
            "price_min_usd": "1950",
            "price_max_usd": "2200",
            "availability_status": "in_stock",
        },
        headers=sup_headers,
    )
    assert good_prod.status_code == 201, good_prod.text
    product_payload = good_prod.json()
    assert product_payload["disclosure"]["listing_type"] == "marketplace_listing"
    assert product_payload["disclosure"]["availability_basis"] == "supplier_declared"
    assert product_payload["disclosure"]["government_record_status"] == "not_automatically_verified"

    # Search with filters
    search = client.get(
        "/api/v1/products",
        params={
            "category": "spices",
            "origin_country": "IN",
            "destination_country": "DE",
            "hs_code": "0910",
            "min_moq": "1",
            "max_moq": "10",
            "unit": "mt",
            "availability": "in_stock",
            "include_demo": "false",
        },
    )
    assert search.status_code == 200
    assert search.json()["total"] >= 1

    by_company = client.get("/api/v1/products", params={"company_id": own_comp["id"]})
    assert by_company.status_code == 200
    assert {row["company_id"] for row in by_company.json()["items"]} == {own_comp["id"]}
    assert client.get("/api/v1/products", params={"company_id": str(uuid.uuid4())}).json()["total"] == 0

    # Safe CSV export neutralizes leading '='
    csv_resp = client.get("/api/v1/products/export", params={"category": "spices"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "'=CMD" in csv_resp.text

    # Public company projection must NOT expose private IEC/GSTIN/legal_name
    pub_comp = client.get(f"/api/v1/companies/{own_comp['id']}")
    assert pub_comp.status_code == 200
    assert "iec_number" not in pub_comp.json()
    assert "gstin_number" not in pub_comp.json()


def test_full_trade_workflow_and_cross_tenant_isolation(client: TestClient) -> None:
    buyer = _register_user(client, org_type="buyer", country="GB")
    supplier = _register_user(client, org_type="supplier", country="IN")
    outsider = _register_user(client, org_type="buyer", country="US")

    buyer_h = {"Authorization": f"Bearer {buyer['access_token']}"}
    sup_h = {"Authorization": f"Bearer {supplier['access_token']}"}
    out_h = {"Authorization": f"Bearer {outsider['access_token']}"}

    # Buyer creates RFQ (non-ag rejected, ag accepted)
    bad_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Need 500 Smartphones",
            "category_slug": "electronics",
            "quantity": "500",
            "unit": "kg",
            "destination_country": "GB",
        },
        headers=buyer_h,
    )
    assert bad_rfq.status_code == 422

    rfq_resp = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Need 40 MT 1121 Basmati Rice CIF Felixstowe",
            "category_slug": "rice",
            "hs_code": "100630",
            "quantity": "40",
            "unit": "mt",
            "target_price_usd": "1050",
            "origin_country_preference": "IN",
            "destination_country": "GB",
            "incoterm": "CIF",
        },
        headers=buyer_h,
    )
    assert rfq_resp.status_code == 201, rfq_resp.text
    rfq_id = rfq_resp.json()["id"]

    # Matching via @trade-ai hook
    matches = client.get(f"/api/v1/rfqs/{rfq_id}/matches", headers=buyer_h)
    assert matches.status_code == 200
    assert len(matches.json()["matches"]) >= 1

    # Supplier submits quote (buyer cannot submit quote -> 403)
    buyer_quote_denied = client.post(
        f"/api/v1/rfqs/{rfq_id}/quotes",
        json={"unit_price_usd": "1000", "quantity_offered": "40", "unit": "mt"},
        headers=buyer_h,
    )
    assert buyer_quote_denied.status_code == 403

    quote_resp = client.post(
        f"/api/v1/rfqs/{rfq_id}/quotes",
        json={
            "unit_price_usd": "1010",
            "quantity_offered": "40",
            "unit": "mt",
            "moq_offered": "20",
            "incoterm": "CIF",
            "lead_time_days": 21,
        },
        headers=sup_h,
    )
    assert quote_resp.status_code == 201, quote_resp.text
    quote_id = quote_resp.json()["id"]

    # Buyer accepts quote -> creates agreed order -> adds shipment milestone
    acc = client.patch(
        f"/api/v1/quotes/{quote_id}",
        json={"status": "accepted", "confirmed": True},
        headers=buyer_h,
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "accepted"

    execution_integrations = client.get("/api/v1/orders/integrations", headers=buyer_h)
    assert execution_integrations.status_code == 200
    integration_rows = execution_integrations.json()
    assert len(integration_rows) == 6
    assert all(row["enabled"] is False for row in integration_rows)
    assert all(row["status"] == "not_connected" for row in integration_rows)

    order_resp = client.post(
        "/api/v1/orders",
        json={"quote_id": quote_id},
        headers=buyer_h,
    )
    assert order_resp.status_code == 201, order_resp.text
    order_data = order_resp.json()
    assert order_data["is_live_payment_enabled"] is False
    assert "not active" in order_data["disclaimer"].lower()
    order_id = order_data["id"]

    # Outsider cannot view order (403 RBAC or 404 RLS hidden)
    assert client.get(f"/api/v1/orders/{order_id}", headers=out_h).status_code in {403, 404}

    # Supplier updates shipment milestone
    ship_resp = client.post(
        f"/api/v1/orders/{order_id}/shipments",
        json={
            "record_type": "document",
            "doc_or_milestone_name": "APEDA Phytosanitary Certificate",
            "status": "uploaded",
            "reference_note": "Manual reference PHY-2026-991",
        },
        headers=sup_h,
    )
    assert ship_resp.status_code == 201

    # Private inquiry thread & messages (outsider denied 403)
    inq_resp = client.post(
        "/api/v1/inquiries",
        json={
            "subject": "A" * 220,
            "supplier_org_id": supplier["org"]["id"],
            "rfq_id": rfq_id,
            "initial_message": "Please share fumigation schedule.",
        },
        headers=buyer_h,
    )
    assert inq_resp.status_code == 201
    thread_id = inq_resp.json()["id"]
    assert inq_resp.json()["subject"] == "A" * 220
    reply = client.post(
        f"/api/v1/inquiries/{thread_id}/messages",
        json={"body": "We can supply the requested quantity."},
        headers=sup_h,
    )
    assert reply.is_success
    for headers in (sup_h, buyer_h):
        notices = client.get("/api/v1/notifications", headers=headers).json()
        notice = next(n for n in notices if n["link_url"] == f"/inquiries?thread={thread_id}")
        assert len(notice["title"]) == 200
    assert client.get(f"/api/v1/inquiries/{thread_id}/messages", headers=out_h).status_code in {403, 404}


def test_verification_evidence_privacy_and_admin_rbac(client: TestClient) -> None:
    sup = _register_user(client, org_type="supplier", country="IN")
    other = _register_user(client, org_type="buyer", country="DE")
    admin = _login_demo(client, "admin.demo@agroverse.example")

    sup_h = {"Authorization": f"Bearer {sup['access_token']}"}
    other_h = {"Authorization": f"Bearer {other['access_token']}"}
    admin_h = {"Authorization": f"Bearer {admin['access_token']}"}

    # Non-admin denied on admin endpoints
    assert client.get("/api/v1/admin/moderation/queue", headers=sup_h).status_code == 403
    assert client.get("/api/v1/admin/audit-logs", headers=other_h).status_code == 403

    ver = client.post(
        "/api/v1/verifications",
        json={
            "verification_type": "APEDA_ERCMC",
            "identifier_value": "APEDA-TEST-88991",
            "source_name": "APEDA Manual Submission",
        },
        headers=sup_h,
    )
    assert ver.status_code == 201
    ver_id = ver.json()["id"]

    # Reject script payload disguised as PDF
    bad_upload = client.post(
        f"/api/v1/verifications/{ver_id}/evidence",
        data={"evidence_label": "Bad Payload"},
        files={"file": ("evil.pdf", b"<script>alert(1)</script>", "application/pdf")},
        headers=sup_h,
    )
    assert bad_upload.status_code == 422

    # Upload valid PDF
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    good_upload = client.post(
        f"/api/v1/verifications/{ver_id}/evidence",
        data={"evidence_label": "APEDA Certificate Copy"},
        files={"file": ("apeda_cert.pdf", pdf_bytes, "application/pdf")},
        headers=sup_h,
    )
    assert good_upload.status_code == 201, good_upload.text
    doc_id = good_upload.json()["id"]

    # Cross-tenant org cannot get download token (403 RBAC or 404 RLS hidden)
    assert (
        client.get(
            f"/api/v1/verifications/{ver_id}/evidence/{doc_id}/download-token",
            headers=other_h,
        ).status_code
        in {403, 404}
    )

    # Owner gets short-lived token and downloads bytes
    tok_resp = client.get(
        f"/api/v1/verifications/{ver_id}/evidence/{doc_id}/download-token",
        headers=sup_h,
    )
    assert tok_resp.status_code == 200
    dl_url = tok_resp.json()["download_url"]

    # Cross-tenant user CANNOT download even with leaked URL (403 RBAC or 404 RLS hidden)
    assert client.get(dl_url, headers=other_h).status_code in {403, 404}

    # Owner downloads cleanly
    dl_ok = client.get(dl_url, headers=sup_h)
    assert dl_ok.status_code == 200
    assert dl_ok.content == pdf_bytes

    # Admin reviews verification
    rev = client.post(
        f"/api/v1/admin/moderation/verifications/{ver_id}",
        json={"status": "verified", "review_notes": "Manual evidence reviewed and confirmed."},
        headers=admin_h,
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "verified"


def test_postgresql_rls_enforcement_at_db_layer(client: TestClient) -> None:
    u1 = _register_user(client, org_type="buyer", country="AE")
    u2 = _register_user(client, org_type="buyer", country="US")
    h1 = {"Authorization": f"Bearer {u1['access_token']}"}

    lead_resp = client.post(
        "/api/v1/leads",
        json={"target_type": "company", "target_id": str(uuid.uuid4()), "notes": "Private lead"},
        headers=h1,
    )
    assert lead_resp.status_code == 201

    # Query saved_leads directly via PostgreSQL runtime role (NOBYPASSRLS) under u2's RLS context
    db = SessionLocal()
    try:
        set_rls_context(db, user_id=u2["user"]["id"], org_id=u2["org"]["id"], role="buyer", bypass=False)
        rows = db.query(SavedLead).all()
        assert rows == []

        set_rls_context(db, user_id=u1["user"]["id"], org_id=u1["org"]["id"], role="buyer", bypass=False)
        rows_u1 = db.query(SavedLead).all()
        assert len(rows_u1) == 1
    finally:
        db.close()


def test_analytics_consent_and_privacy_deletion(client: TestClient) -> None:
    # Consent false does not store event
    no_consent = client.post(
        "/api/v1/analytics/events",
        json={"event_name": "search_executed", "consent_granted": False},
    )
    assert no_consent.status_code == 202
    assert no_consent.json()["stored"] is False

    # Consent true stores event and strips PII
    with_consent = client.post(
        "/api/v1/analytics/events",
        json={
            "event_name": "search_executed",
            "category_slug": "rice",
            "country_code": "IN",
            "consent_granted": True,
            "properties_json": {"email": "leak@example.com", "filter_count": 3},
        },
    )
    assert with_consent.status_code == 202
    assert with_consent.json()["stored"] is True

    user = _register_user(client, org_type="buyer", country="SG")
    uh = {"Authorization": f"Bearer {user['access_token']}"}

    exp = client.get("/api/v1/privacy/export", headers=uh)
    assert exp.status_code == 200
    assert "retention_notice" in exp.json()

    del_req = client.post(
        "/api/v1/privacy/requests",
        json={"request_type": "deletion", "reason": "Test account closure", "password": "StrongPassword#2026"},
        headers=uh,
    )
    assert del_req.status_code == 201
    assert del_req.json()["status"] == "completed"

    # Deleted account can no longer access /auth/me
    assert client.get("/api/v1/auth/me", headers=uh).status_code == 401
