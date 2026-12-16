"""Integration tests for marketplace upgrades: catalog, public buying leads, both-role, inquiries, and email verification."""

from __future__ import annotations

import os
import re
import secrets
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.main import app
from app.models import TradeObservation
from app.services.email import LocalInboxEmailAdapter


@pytest.fixture(scope="module")
def client() -> TestClient:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def reset_test_request_limits():
    # Tests share one TestClient identity. Keep each case independent.
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()
    yield
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()


def _register(client: TestClient, *, org_type: str, country: str = "IN") -> dict:
    tag = secrets.token_hex(4)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{org_type}_{tag}@agrotest.example",
            "password": "StrongPassword#2026",
            "full_name": f"Tester {tag}",
            "org_name": f"Agro {org_type.title()} {tag}",
            "org_type": org_type,
            "country_code": country,
            "state_region": "Maharashtra",
            "city": "Pune",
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


def _auth_h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_companies_me_category_sort_badges_and_product_filters_export(client: TestClient) -> None:
    sup = _register(client, org_type="supplier", country="IN")
    sup_h = _auth_h(sup["access_token"])
    admin = _login_demo(client, "admin.demo@agroverse.example")
    admin_h = _auth_h(admin["access_token"])

    # Unauthenticated /companies/me -> 401
    assert client.get("/api/v1/companies/me").status_code == 401

    me_comp = client.get("/api/v1/companies/me", headers=sup_h)
    assert me_comp.status_code == 200, me_comp.text
    comp_data = me_comp.json()
    comp_id = comp_data["id"]
    assert comp_data["moderation_status"] == "pending"
    assert comp_data["verification_status"] == "unverified"
    assert comp_data["product_count"] == 0
    assert comp_data["verified_badges"] == []

    # Update company profile with sensitive IDs, categories, and hidden contact
    patch_comp = client.patch(
        f"/api/v1/companies/{comp_id}",
        json={
            "primary_categories": ["spices", "oilseeds"],
            "export_markets": ["DE", "AE"],
            "public_contact_email": "hidden@agrotest.example",
            "public_contact_phone": "+91-9999999999",
            "show_contact_publicly": False,
            "iec_number": "IEC-SECRET-1234",
            "gstin_number": "27AABCU9603R1ZM",
        },
        headers=sup_h,
    )
    assert patch_comp.status_code == 200, patch_comp.text
    assert patch_comp.json()["public_contact_email"] == "hidden@agrotest.example"

    # /companies/me sees unmasked private contact + IDs
    me_after = client.get("/api/v1/companies/me", headers=sup_h).json()
    assert me_after["public_contact_email"] == "hidden@agrotest.example"
    assert me_after["iec_number"] == "IEC-SECRET-1234"
    assert me_after["verified_badges"] == []

    tag = secrets.token_hex(4)
    pending_title = f"Pending Jeera Cumin {tag}"
    cheap_title = f"Bulk Sesame Hulled {tag}"

    # Supplier creates a pending product BEFORE company is approved
    pending_prod = client.post(
        "/api/v1/products",
        json={
            "title": pending_title,
            "category_slug": "spices",
            "hs_code": "090931",
            "origin_country": "IN",
            "destination_markets": ["DE"],
            "moq": "10",
            "unit": "mt",
            "price_min_usd": "2400",
            "price_max_usd": "2600",
            "certifications": ["APEDA", "ISO-22000"],
        },
        headers=sup_h,
    )
    assert pending_prod.status_code == 201, pending_prod.text
    pending_id = pending_prod.json()["id"]
    assert pending_prod.json()["moderation_status"] == "pending"
    assert pending_prod.json()["company_name"] == comp_data["display_name"]
    assert pending_prod.json()["company_country"] == "IN"
    assert pending_prod.json()["company_type"] == "supplier"

    # CSV export unauthenticated omits pending listing; authenticated supplier includes own pending listing
    anon_csv = client.get("/api/v1/products/export", params={"q": pending_title})
    assert anon_csv.status_code == 200
    assert pending_title not in anon_csv.text

    auth_csv = client.get(
        "/api/v1/products/export",
        params={"q": pending_title},
        headers=sup_h,
    )
    assert auth_csv.status_code == 200
    assert pending_title in auth_csv.text

    # Approve company + product + verify IEC record
    assert (
        client.post(
            f"/api/v1/admin/moderation/companies/{comp_id}",
            json={"status": "approved"},
            headers=admin_h,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/moderation/products/{pending_id}",
            json={"status": "approved"},
            headers=admin_h,
        ).status_code
        == 200
    )
    ver = client.post(
        "/api/v1/verifications",
        json={
            "verification_type": "IEC_DGFT",
            "identifier_value": "IEC-SECRET-1234",
            "source_name": "DGFT",
        },
        headers=sup_h,
    ).json()
    evidence = client.post(
        f"/api/v1/verifications/{ver['id']}/evidence",
        data={"evidence_label": "Synthetic IEC evidence"},
        files={"file": ("synthetic.pdf", b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n", "application/pdf")},
        headers=sup_h,
    )
    assert evidence.status_code == 201, evidence.text
    assert (
        client.post(
            f"/api/v1/admin/moderation/verifications/{ver['id']}",
            json={"status": "verified", "review_notes": "Verified IEC registration"},
            headers=admin_h,
        ).status_code
        == 200
    )

    # Public /companies filters by category in SQL, sorts, returns product_count & verified_badges without raw IDs
    comp_list = client.get(
        "/api/v1/companies",
        params={"category": "spices", "sort": "newest", "include_demo": "false"},
    )
    assert comp_list.status_code == 200, comp_list.text
    found = next(c for c in comp_list.json()["items"] if c["id"] == comp_id)
    assert found["product_count"] == 1
    assert "IEC" in found["verified_badges"]
    assert "GSTIN" not in found["verified_badges"]  # A supplied identifier has no reviewed evidence.
    assert "iec_number" not in found
    assert "gstin_number" not in found
    assert found["public_contact_email"] is None

    # /products price filters, certification filter, and price_asc / price_desc / verified sorting
    cheap_prod = client.post(
        "/api/v1/products",
        json={
            "title": cheap_title,
            "category_slug": "oilseeds",
            "hs_code": "120740",
            "origin_country": "IN",
            "moq": "20",
            "unit": "mt",
            "price_min_usd": "1200",
            "price_max_usd": "1350",
            "certifications": ["FSSAI"],
        },
        headers=sup_h,
    )
    assert cheap_prod.status_code == 201

    cert_search = client.get(
        "/api/v1/products",
        params={
            "company_id": comp_id,
            "certification": "iso-22000",
            "min_price_usd": "2000",
            "max_price_usd": "3000",
            "sort": "price_asc",
        },
    )
    assert cert_search.status_code == 200
    assert cert_search.json()["total"] == 1
    item = cert_search.json()["items"][0]
    assert item["id"] == pending_id
    assert item["company_verification_status"] == "verified"

    price_desc = client.get(
        "/api/v1/products",
        params={"company_id": comp_id, "sort": "price_desc"},
    )
    assert price_desc.status_code == 200
    titles = [p["title"] for p in price_desc.json()["items"]]
    assert titles.index(pending_title) < titles.index(cheap_title)


def test_public_buying_leads_rfq_enrichment_and_quote_enrichment(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="GB")
    sup = _register(client, org_type="supplier", country="IN")
    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])

    public_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Need 60 MT Basmati Rice 1121 Steam",
            "category_slug": "rice",
            "hs_code": "100630",
            "description": "Export quality aged 1121 steam basmati rice in 25kg bags.",
            "quantity": "60",
            "unit": "mt",
            "target_price_usd": "1100",
            "origin_country_preference": "IN",
            "destination_country": "GB",
            "incoterm": "CIF",
            "delivery_timeline": "30 days",
            "is_public_to_suppliers": True,
        },
        headers=buyer_h,
    )
    assert public_rfq.status_code == 201, public_rfq.text
    pub_id = public_rfq.json()["id"]
    assert public_rfq.json()["quality_score"] == 100
    assert public_rfq.json()["buyer_country"] == "GB"

    private_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Confidential Private Wheat Tender",
            "category_slug": "grains",
            "hs_code": "100199",
            "quantity": "100",
            "unit": "mt",
            "destination_country": "GB",
            "is_public_to_suppliers": False,
        },
        headers=buyer_h,
    )
    assert private_rfq.status_code == 201
    priv_id = private_rfq.json()["id"]

    # Unauthenticated GET /rfqs/public returns public open RFQ with buyer identity redacted
    pub_list = client.get(
        "/api/v1/rfqs/public",
        params={"q": "Basmati", "category": "rice", "destination_country": "GB", "sort": "quality_desc"},
    )
    assert pub_list.status_code == 200, pub_list.text
    items = pub_list.json()["items"]
    lead = next(r for r in items if r["id"] == pub_id)
    assert "buyer_org_id" not in lead
    assert "buyer_user_id" not in lead
    assert lead["buyer_country"] == "GB"
    assert lead["quality_score"] == 100
    assert lead["quote_count"] == 0
    assert lead["specifications"] == "Export quality aged 1121 steam basmati rice in 25kg bags."
    assert all(r["id"] != priv_id for r in items)

    # Supplier submits quote linked to a product -> QuoteOut enriched + quote_count increments
    prod = client.post(
        "/api/v1/products",
        json={
            "title": "Steam 1121 Basmati Export Pack",
            "category_slug": "rice",
            "hs_code": "100630",
            "origin_country": "IN",
            "moq": "20",
            "unit": "mt",
        },
        headers=sup_h,
    ).json()

    quote_resp = client.post(
        f"/api/v1/rfqs/{pub_id}/quotes",
        json={
            "product_id": prod["id"],
            "unit_price_usd": "1080",
            "quantity_offered": "60",
            "unit": "mt",
            "moq_offered": "20",
            "incoterm": "CIF",
            "lead_time_days": 21,
        },
        headers=sup_h,
    )
    assert quote_resp.status_code == 201, quote_resp.text
    q_data = quote_resp.json()
    assert q_data["supplier_company_name"] == sup["org"]["name"]
    assert q_data["supplier_country"] == "IN"
    assert q_data["product_title"] == "Steam 1121 Basmati Export Pack"

    # Authenticated GET /rfqs supports q search & enriched fields
    rfq_search = client.get("/api/v1/rfqs", params={"q": "Basmati", "sort": "quantity_desc"}, headers=buyer_h)
    assert rfq_search.status_code == 200
    matched_rfq = next(r for r in rfq_search.json()["items"] if r["id"] == pub_id)
    assert matched_rfq["quote_count"] == 1
    assert matched_rfq["buyer_country"] == "GB"

    # Buyer closes private RFQ -> excluded from /rfqs/public and cannot be reopened
    closed = client.patch(f"/api/v1/rfqs/{priv_id}", json={"status": "closed"}, headers=buyer_h)
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    reopen = client.patch(f"/api/v1/rfqs/{priv_id}", json={"status": "open"}, headers=buyer_h)
    assert reopen.status_code == 409


def test_both_role_organization_capabilities_and_auth_session_metadata(client: TestClient) -> None:
    both = _register(client, org_type="both", country="SG")
    pure_buyer = _register(client, org_type="buyer", country="DE")
    pure_sup = _register(client, org_type="supplier", country="IN")

    both_h = _auth_h(both["access_token"])
    buyer_h = _auth_h(pure_buyer["access_token"])
    sup_h = _auth_h(pure_sup["access_token"])

    # Auth responses expose org_type, company_type, moderation_status
    assert both["org_type"] == "both"
    assert both["company_type"] == "both"
    assert both["moderation_status"] == "pending"
    assert both["company"]["company_type"] == "both"

    me = client.get("/api/v1/auth/me", headers=both_h)
    assert me.status_code == 200
    assert me.json()["org_type"] == "both"
    assert me.json()["company_type"] == "both"
    assert me.json()["moderation_status"] == "pending"

    # Pure roles still strictly blocked
    assert (
        client.post(
            "/api/v1/products",
            json={
                "title": "Blocked Buyer Product",
                "category_slug": "rice",
                "hs_code": "100630",
                "origin_country": "DE",
                "moq": "5",
                "unit": "mt",
            },
            headers=buyer_h,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/rfqs",
            json={
                "confirmed": True,
                "title": "Blocked Supplier RFQ",
                "category_slug": "rice",
                "hs_code": "100630",
                "quantity": "10",
                "unit": "mt",
                "destination_country": "IN",
            },
            headers=sup_h,
        ).status_code
        == 403
    )

    # 'both' org can create product AND create RFQ
    both_prod = client.post(
        "/api/v1/products",
        json={
            "title": "Singapore Dual-Role Peppercorns",
            "category_slug": "spices",
            "hs_code": "090411",
            "origin_country": "SG",
            "moq": "2",
            "unit": "mt",
        },
        headers=both_h,
    )
    assert both_prod.status_code == 201, both_prod.text

    both_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Dual-Role Buying 15 MT Cashews",
            "category_slug": "nuts",
            "hs_code": "080132",
            "quantity": "15",
            "unit": "mt",
            "destination_country": "SG",
        },
        headers=both_h,
    )
    assert both_rfq.status_code == 201, both_rfq.text
    both_rfq_id = both_rfq.json()["id"]

    # 'both' org CANNOT quote its own RFQ (400), CAN quote another buyer's RFQ (201)
    assert (
        client.post(
            f"/api/v1/rfqs/{both_rfq_id}/quotes",
            json={"unit_price_usd": "5000", "quantity_offered": "15", "unit": "mt"},
            headers=both_h,
        ).status_code
        == 400
    )

    other_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "German Buyer Turmeric Requirement",
            "category_slug": "spices",
            "hs_code": "091030",
            "quantity": "10",
            "unit": "mt",
            "destination_country": "DE",
        },
        headers=buyer_h,
    ).json()
    both_rfq_list = client.get("/api/v1/rfqs", params={"q": "Turmeric"}, headers=both_h)
    assert both_rfq_list.status_code == 200
    assert any(r["id"] == other_rfq["id"] for r in both_rfq_list.json()["items"])

    quote_other = client.post(
        f"/api/v1/rfqs/{other_rfq['id']}/quotes",
        json={"unit_price_usd": "2100", "quantity_offered": "10", "unit": "mt"},
        headers=both_h,
    )
    assert quote_other.status_code == 201, quote_other.text

    # 'both' org can withdraw its own quote AND accept quotes from other suppliers on its own RFQ
    assert (
        client.patch(
            f"/api/v1/quotes/{quote_other.json()['id']}",
            json={"status": "withdrawn"},
            headers=both_h,
        ).status_code
        == 200
    )
    sup_quote = client.post(
        f"/api/v1/rfqs/{both_rfq_id}/quotes",
        json={"unit_price_usd": "4900", "quantity_offered": "15", "unit": "mt"},
        headers=sup_h,
    ).json()
    assert (
        client.patch(
            f"/api/v1/quotes/{sup_quote['id']}",
            json={"status": "accepted", "confirmed": True},
            headers=both_h,
        ).status_code
        == 200
    )

    # 'both' org can open inquiries to BOTH a supplier and a buyer
    inq_to_sup = client.post(
        "/api/v1/inquiries",
        json={
            "subject": "Inquiring as buyer",
            "supplier_org_id": pure_sup["org"]["id"],
            "initial_message": "Hello supplier",
        },
        headers=both_h,
    )
    assert inq_to_sup.status_code == 201
    assert (
        client.post(
            "/api/v1/inquiries",
            json={
                "subject": "Inquiring as supplier",
                "buyer_org_id": pure_buyer["org"]["id"],
                "initial_message": "Hello buyer",
            },
            headers=both_h,
        ).status_code
        == 201
    )

    # Self-service role changes must not unlock supplier capabilities.
    upgraded_buyer = _register(client, org_type="buyer", country="US")
    up_h = _auth_h(upgraded_buyer["access_token"])
    up_comp_id = upgraded_buyer["company"]["id"]
    assert (
        client.patch(
            f"/api/v1/companies/{up_comp_id}",
            json={"company_type": "both"},
            headers=up_h,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/products",
            json={
                "title": "US Upgraded Dual-Role Almonds",
                "category_slug": "nuts",
                "hs_code": "080212",
                "origin_country": "US",
                "moq": "5",
                "unit": "mt",
            },
            headers=up_h,
        ).status_code
        == 403
    )


def test_inquiry_enrichment_close_reopen_and_attachments(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="AE")
    sup = _register(client, org_type="supplier", country="IN")
    outsider = _register(client, org_type="buyer", country="US")

    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])
    out_h = _auth_h(outsider["access_token"])

    prod = client.post(
        "/api/v1/products",
        json={
            "title": "Alphonso Mango Pulp",
            "category_slug": "fruits",
            "hs_code": "080450",
            "origin_country": "IN",
            "moq": "5",
            "unit": "mt",
        },
        headers=sup_h,
    ).json()

    inq = client.post(
        "/api/v1/inquiries",
        json={
            "subject": "Mango Pulp Container Pricing",
            "supplier_org_id": sup["org"]["id"],
            "product_id": prod["id"],
            "initial_message": "Please share FOB Mumbai pricing and Brix spec.",
        },
        headers=buyer_h,
    )
    assert inq.status_code == 201, inq.text
    inq_data = inq.json()
    thread_id = inq_data["id"]
    assert inq_data["counterparty_company_name"] == sup["org"]["name"]
    assert inq_data["product_title"] == "Alphonso Mango Pulp"
    assert inq_data["message_count"] == 1
    assert "FOB Mumbai" in (inq_data["last_message_preview"] or "")

    # Supplier lists inquiries -> sees buyer as counterparty
    sup_list = client.get("/api/v1/inquiries", headers=sup_h).json()
    sup_thread = next(t for t in sup_list if t["id"] == thread_id)
    assert sup_thread["counterparty_company_name"] == buyer["org"]["name"]

    # Upload attachment, attach to message, counterparty downloads, outsider denied
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    up = client.post(
        f"/api/v1/inquiries/{thread_id}/attachments",
        files={"file": ("brix_spec.pdf", pdf_bytes, "application/pdf")},
        headers=sup_h,
    )
    assert up.status_code == 201, up.text
    file_id = up.json()["file_id"]

    msg_with_att = client.post(
        f"/api/v1/inquiries/{thread_id}/messages",
        json={"body": "Attached is our Brix lab spec sheet.", "attachment_file_id": file_id},
        headers=sup_h,
    )
    assert msg_with_att.status_code == 201, msg_with_att.text
    assert msg_with_att.json()["attachment_file_id"] == file_id

    dl_buyer = client.get(f"/api/v1/inquiries/{thread_id}/attachments/{file_id}", headers=buyer_h)
    assert dl_buyer.status_code == 200
    assert dl_buyer.content == pdf_bytes
    assert client.get(f"/api/v1/inquiries/{thread_id}/attachments/{file_id}", headers=out_h).status_code in {403, 404}

    # Close thread -> sending message returns 409 -> reopen thread -> sending succeeds
    closed = client.patch(f"/api/v1/inquiries/{thread_id}", json={"status": "closed"}, headers=buyer_h)
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"

    blocked_msg = client.post(
        f"/api/v1/inquiries/{thread_id}/messages",
        json={"body": "Should fail while closed"},
        headers=sup_h,
    )
    assert blocked_msg.status_code == 409

    reopened = client.patch(f"/api/v1/inquiries/{thread_id}", json={"status": "open"}, headers=sup_h)
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"

    ok_msg = client.post(
        f"/api/v1/inquiries/{thread_id}/messages",
        json={"body": "Thread reopened and confirmed."},
        headers=buyer_h,
    )
    assert ok_msg.status_code == 201


def test_email_verification_flow_and_token_isolation(client: TestClient) -> None:
    user = _register(client, org_type="buyer", country="US")
    email = user["user"]["email"]
    user_h = _auth_h(user["access_token"])
    assert user["user"]["is_verified_email"] is False

    # Anti-enumeration on unauthenticated request
    r_real = client.post("/api/v1/auth/verify-email/request", json={"email": email})
    r_fake = client.post("/api/v1/auth/verify-email/request", json={"email": f"missing.{uuid.uuid4().hex}@example.com"})
    assert r_real.status_code == 202
    assert r_fake.status_code == 202
    assert r_real.json() == r_fake.json()

    # Authenticated empty request also succeeds
    assert client.post("/api/v1/auth/verify-email/request", json={}, headers=user_h).status_code == 202

    inbox = LocalInboxEmailAdapter(get_settings().LOCAL_EMAIL_INBOX_PATH)
    msgs = [
        m
        for m in inbox.list_messages(limit=30)
        if m.get("to") == email and "Email Verification" in m.get("subject", "")
    ]
    assert msgs, "Expected verification email in local test inbox"
    match = re.search(r"verify your email:\s*(\S+)", msgs[0]["text_body"])
    assert match is not None
    ver_token = match.group(1).strip()

    # Email verification token MUST NOT work on password recovery endpoint
    assert (
        client.post(
            "/api/v1/auth/recovery/confirm",
            json={"token": ver_token, "new_password": "ShouldNotWork#2026"},
        ).status_code
        in {400, 422}
    )

    # Invalid token rejected with 400
    assert (
        client.post(
            "/api/v1/auth/verify-email/confirm",
            json={"token": "invalid-verification-token-value"},
        ).status_code
        == 400
    )

    # Confirm succeeds and updates /auth/me
    conf = client.post("/api/v1/auth/verify-email/confirm", json={"token": ver_token})
    assert conf.status_code == 200, conf.text
    assert conf.json()["is_verified_email"] is True

    me = client.get("/api/v1/auth/me", headers=user_h)
    assert me.status_code == 200
    assert me.json()["user"]["is_verified_email"] is True

    # Replay of verification token is rejected with 400
    replay = client.post("/api/v1/auth/verify-email/confirm", json={"token": ver_token})
    assert replay.status_code == 400


def test_trade_observations_db_persistence_and_include_demo_filter(client: TestClient) -> None:
    admin = _login_demo(client, "admin.demo@agroverse.example")
    admin_h = _auth_h(admin["access_token"])
    tag = secrets.token_hex(4)

    # Seeded demo observations exist in PostgreSQL when include_demo=true
    demo_obs = client.get("/api/v1/trade-ai/observations", params={"include_demo": "true"})
    assert demo_obs.status_code == 200
    assert any(row["provenance"]["is_demo"] is True for row in demo_obs.json())

    # Import a live (is_demo=False) aggregate observation -> persisted to PostgreSQL and returned with include_demo=false
    imp = client.post(
        "/api/v1/trade-ai/observations/import",
        json={
            "source_id": "dgft",
            "dataset_id": f"live-dgft-{tag}",
            "is_demo": False,
            "records": [
                {
                    "commodity_name": f"Indian Turmeric Fingers {tag}",
                    "hs_code": "091030",
                    "category": "spices",
                    "reporter_country": "IN",
                    "partner_country": "DE",
                    "trade_flow": "export",
                    "period_year": 2025,
                    "quantity": 12500.0,
                    "quantity_unit": "MT",
                    "value_usd": 24500000.0,
                }
            ],
        },
        headers=admin_h,
    )
    assert imp.status_code == 200, imp.text
    assert imp.json()["persisted_count"] == 1

    live_obs = client.get(
        "/api/v1/trade-ai/observations",
        params={"hs_code": "091030", "partner_country": "DE", "include_demo": "false"},
    )
    assert live_obs.status_code == 200
    items = live_obs.json()
    assert all(row["provenance"]["is_demo"] is False for row in items)
    assert any(f"Indian Turmeric Fingers {tag}" == row["commodity_name"] for row in items)


def test_public_rfq_detail_cross_rfq_quotes_and_supplier_revision(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="AE")
    sup = _register(client, org_type="supplier", country="IN")
    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])

    pub_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Public Detail 35 MT Cardamom",
            "category_slug": "spices",
            "hs_code": "090831",
            "description": "8mm bold green cardamom in 5kg vacuum packs.",
            "quantity": "35",
            "unit": "mt",
            "destination_country": "AE",
            "incoterm": "CIF",
            "is_public_to_suppliers": True,
        },
        headers=buyer_h,
    ).json()
    priv_rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Private Cardamom Tender",
            "category_slug": "spices",
            "hs_code": "090831",
            "quantity": "10",
            "unit": "mt",
            "destination_country": "AE",
            "is_public_to_suppliers": False,
        },
        headers=buyer_h,
    ).json()

    # Unauthenticated GET /rfqs/public/{rfq_id}
    detail = client.get(f"/api/v1/rfqs/public/{pub_rfq['id']}")
    assert detail.status_code == 200, detail.text
    d_json = detail.json()
    assert d_json["id"] == pub_rfq["id"]
    assert d_json["buyer_country"] == "AE"
    assert "buyer_org_id" not in d_json
    assert client.get(f"/api/v1/rfqs/public/{priv_rfq['id']}").status_code == 404

    quote = client.post(
        f"/api/v1/rfqs/{pub_rfq['id']}/quotes",
        json={
            "unit_price_usd": "14500",
            "quantity_offered": "35",
            "unit": "mt",
            "moq_offered": "5",
            "incoterm": "CIF",
            "lead_time_days": 15,
            "notes": "Initial offer",
        },
        headers=sup_h,
    ).json()

    # Cross-RFQ GET /quotes for supplier
    sup_quotes = client.get("/api/v1/quotes", params={"scope": "submitted"}, headers=sup_h)
    assert sup_quotes.status_code == 200, sup_quotes.text
    q_item = next(q for q in sup_quotes.json()["items"] if q["id"] == quote["id"])
    assert q_item["rfq_title"] == "Public Detail 35 MT Cardamom"
    assert q_item["rfq_status"] == "quoted"
    assert q_item["buyer_country"] == "AE"
    assert q_item["destination_country"] == "AE"

    # Buyer can list received quotes via GET /quotes?rfq_id=...
    buy_quotes = client.get("/api/v1/quotes", params={"rfq_id": pub_rfq["id"]}, headers=buyer_h)
    assert buy_quotes.status_code == 200
    assert any(q["id"] == quote["id"] for q in buy_quotes.json()["items"])

    # Supplier revises notes and valid_until without changing status; buyer cannot revise supplier notes
    new_valid = date(2027, 6, 30).isoformat()
    assert (
        client.patch(
            f"/api/v1/quotes/{quote['id']}",
            json={"notes": "Tampered"},
            headers=buyer_h,
        ).status_code
        == 403
    )
    rev = client.patch(
        f"/api/v1/quotes/{quote['id']}",
        json={"notes": "Revised offer with SGS inspection", "valid_until": new_valid},
        headers=sup_h,
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["notes"] == "Revised offer with SGS inspection"
    assert rev.json()["valid_until"] == new_valid

    # Supplier withdraws via POST /quotes/{id}/withdraw
    wd = client.post(f"/api/v1/quotes/{quote['id']}/withdraw", headers=sup_h)
    assert wd.status_code == 200, wd.text
    assert wd.json()["status"] == "withdrawn"


def test_saved_leads_shortlist_status_enrichment_and_patch(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="US")
    sup = _register(client, org_type="supplier", country="IN")
    outsider = _register(client, org_type="buyer", country="DE")
    admin = _login_demo(client, "admin.demo@agroverse.example")

    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])
    out_h = _auth_h(outsider["access_token"])
    admin_h = _auth_h(admin["access_token"])

    sup_comp_id = sup["company"]["id"]
    assert (
        client.post(
            f"/api/v1/admin/moderation/companies/{sup_comp_id}",
            json={"status": "approved"},
            headers=admin_h,
        ).status_code
        == 200
    )
    prod = client.post(
        "/api/v1/products",
        json={
            "title": "Shortlist Test Turmeric",
            "category_slug": "spices",
            "hs_code": "091030",
            "origin_country": "IN",
            "moq": "5",
            "unit": "mt",
        },
        headers=sup_h,
    ).json()
    assert (
        client.post(
            f"/api/v1/admin/moderation/products/{prod['id']}",
            json={"status": "approved"},
            headers=admin_h,
        ).status_code
        == 200
    )

    rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Shortlist Test RFQ Rice",
            "category_slug": "rice",
            "hs_code": "100630",
            "quantity": "20",
            "unit": "mt",
            "destination_country": "US",
        },
        headers=buyer_h,
    ).json()

    db = SessionLocal()
    try:
        obs = db.query(TradeObservation).first()
        obs_id = str(obs.id) if obs else str(uuid.uuid4())
    finally:
        db.close()

    l_comp = client.post(
        "/api/v1/leads",
        json={"target_type": "company", "target_id": sup_comp_id, "notes": "Top supplier"},
        headers=buyer_h,
    )
    l_prod = client.post(
        "/api/v1/leads",
        json={"target_type": "product", "target_id": prod["id"], "status": "evaluating"},
        headers=buyer_h,
    )
    l_rfq = client.post(
        "/api/v1/leads",
        json={"target_type": "rfq", "target_id": rfq["id"]},
        headers=sup_h,
    )
    l_obs = client.post(
        "/api/v1/leads",
        json={"target_type": "observation", "target_id": obs_id},
        headers=buyer_h,
    )
    assert l_comp.status_code == 201 and l_prod.status_code == 201 and l_rfq.status_code == 201 and l_obs.status_code == 201

    assert l_comp.json()["target_title"] == sup["company"]["display_name"]
    assert l_comp.json()["target_url"] == f"/companies/{sup_comp_id}"
    assert l_comp.json()["company_type"] == "supplier"
    assert l_prod.json()["target_title"] == "Shortlist Test Turmeric"
    assert l_prod.json()["status"] == "evaluating"
    assert l_rfq.json()["target_title"] == "Shortlist Test RFQ Rice"
    assert l_rfq.json()["target_url"] == f"/rfqs/{rfq['id']}"
    assert l_obs.json()["target_url"] == "/trade-intelligence"

    filtered = client.get(
        "/api/v1/leads",
        params={"target_type": "product", "status": "evaluating"},
        headers=buyer_h,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    patched = client.patch(
        f"/api/v1/leads/{l_comp.json()['id']}",
        json={"status": "contacted", "notes": "Reached out via inquiry"},
        headers=buyer_h,
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "contacted"
    assert patched.json()["notes"] == "Reached out via inquiry"

    assert (
        client.patch(
            f"/api/v1/leads/{l_comp.json()['id']}",
            json={"status": "archived"},
            headers=out_h,
        ).status_code
        in {403, 404}
    )


def test_orders_enrichment_milestone_patch_and_trade_documents(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="GB")
    sup = _register(client, org_type="supplier", country="IN")
    outsider = _register(client, org_type="buyer", country="US")

    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])
    out_h = _auth_h(outsider["access_token"])

    rfq = client.post(
        "/api/v1/rfqs",
        json={
            "confirmed": True,
            "title": "Order Docs Test 25 MT Basmati",
            "category_slug": "rice",
            "hs_code": "100630",
            "quantity": "25",
            "unit": "mt",
            "destination_country": "GB",
            "incoterm": "CIF",
        },
        headers=buyer_h,
    ).json()
    quote = client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        json={"unit_price_usd": "1050", "quantity_offered": "25", "unit": "mt", "incoterm": "CIF"},
        headers=sup_h,
    ).json()
    assert (
        client.patch(f"/api/v1/quotes/{quote['id']}", json={"status": "accepted", "confirmed": True}, headers=buyer_h).status_code
        == 200
    )

    order = client.post("/api/v1/orders", json={"quote_id": quote["id"]}, headers=buyer_h)
    assert order.status_code == 201, order.text
    order_data = order.json()
    order_id = order_data["id"]
    assert order_data["buyer_company_name"] == buyer["company"]["display_name"]
    assert order_data["supplier_company_name"] == sup["company"]["display_name"]
    assert order_data["rfq_title"] == "Order Docs Test 25 MT Basmati"
    assert order_data["hs_code"] == "100630"
    assert order_data["destination_country"] == "GB"
    assert order_data["incoterm"] == "CIF"

    # Upload private trade document
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    up = client.post(
        f"/api/v1/orders/{order_id}/documents",
        files={"file": ("phytosanitary_cert.pdf", pdf_bytes, "application/pdf")},
        headers=sup_h,
    )
    assert up.status_code == 201, up.text
    file_id = up.json()["file_id"]

    # Create milestone, then PATCH milestone status + file_id + note
    ms = client.post(
        f"/api/v1/orders/{order_id}/shipments",
        json={"record_type": "document", "doc_or_milestone_name": "Phytosanitary Certificate", "status": "pending"},
        headers=sup_h,
    )
    assert ms.status_code == 201
    ms_id = ms.json()["id"]

    patched_ms = client.patch(
        f"/api/v1/orders/{order_id}/shipments/{ms_id}",
        json={"status": "uploaded", "file_id": file_id, "notes": "Uploaded APEDA phyto copy"},
        headers=sup_h,
    )
    assert patched_ms.status_code == 200, patched_ms.text
    assert patched_ms.json()["status"] == "uploaded"
    assert patched_ms.json()["file_id"] == file_id
    assert patched_ms.json()["attachment_filename"] == "phytosanitary_cert.pdf"

    verified_ms = client.patch(
        f"/api/v1/orders/{order_id}/shipments/{ms_id}",
        json={"status": "verified"},
        headers=buyer_h,
    )
    assert verified_ms.status_code == 200
    assert verified_ms.json()["status"] == "verified"

    # Counterparty downloads trade document; outsider is denied
    dl = client.get(f"/api/v1/orders/{order_id}/documents/{file_id}", headers=buyer_h)
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert client.get(f"/api/v1/orders/{order_id}/documents/{file_id}", headers=out_h).status_code in {403, 404}


def test_inquiry_unread_tracking_mark_read_and_attachment_filename(client: TestClient) -> None:
    buyer = _register(client, org_type="buyer", country="AE")
    sup = _register(client, org_type="supplier", country="IN")
    buyer_h = _auth_h(buyer["access_token"])
    sup_h = _auth_h(sup["access_token"])

    inq = client.post(
        "/api/v1/inquiries",
        json={
            "subject": "Unread Count Verification",
            "supplier_org_id": sup["org"]["id"],
            "initial_message": "Initial buyer message",
        },
        headers=buyer_h,
    ).json()
    thread_id = inq["id"]
    assert inq["unread_count"] == 0

    sup_threads = client.get("/api/v1/inquiries", headers=sup_h).json()
    assert next(t for t in sup_threads if t["id"] == thread_id)["unread_count"] == 1

    # Supplier marks thread read -> unread_count becomes 0
    read_sup = client.post(f"/api/v1/inquiries/{thread_id}/read", headers=sup_h)
    assert read_sup.status_code == 200
    assert read_sup.json()["unread_count"] == 0

    # Supplier uploads attachment and sends message -> buyer gets unread_count == 1 + real filename
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    up = client.post(
        f"/api/v1/inquiries/{thread_id}/attachments",
        files={"file": ("coa_lab_report.pdf", pdf_bytes, "application/pdf")},
        headers=sup_h,
    ).json()
    sent = client.post(
        f"/api/v1/inquiries/{thread_id}/messages",
        json={"body": "COA attached.", "attachment_file_id": up["file_id"]},
        headers=sup_h,
    )
    assert sent.status_code == 201
    assert sent.json()["attachment_filename"] == "coa_lab_report.pdf"

    buyer_threads = client.get("/api/v1/inquiries", headers=buyer_h).json()
    assert next(t for t in buyer_threads if t["id"] == thread_id)["unread_count"] == 1

    msgs = client.get(f"/api/v1/inquiries/{thread_id}/messages", headers=buyer_h).json()
    assert any(m["attachment_filename"] == "coa_lab_report.pdf" for m in msgs)

    read_buyer = client.post(f"/api/v1/inquiries/{thread_id}/read", headers=buyer_h)
    assert read_buyer.status_code == 200
    assert read_buyer.json()["unread_count"] == 0
