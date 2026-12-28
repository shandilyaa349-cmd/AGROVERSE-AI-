"""Multi-user + admin Broken Authorization & IDOR regression suite (synthetic data only)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "test")

from app.core.database import AdminSessionLocal, set_rls_context
from app.main import app
from app.models import (
    RFQ,
    BillingInvoice,
    Company,
    InquiryThread,
    Membership,
    Message,
    OrderRecord,
    Product,
    ProductMedia,
    Quote,
    ShipmentDocumentStatus,
    StoredFile,
)
from app.security.authorization import (
    assert_org_in,
    assert_stored_file_allowed_for_parties,
    assert_stored_file_attachable,
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _reset_runtime_limits() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


def _register(client: TestClient, *, org_type: str, prefix: str) -> dict:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@idor-test.example",
            "password": "StrongIdorPassword#2026!",
            "full_name": f"IDOR {prefix.title()} {suffix}",
            "org_name": f"IDOR Org {prefix.title()} {suffix}",
            "org_type": org_type,
            "country_code": "IN" if org_type == "supplier" else "AE",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _fake_file(org_id: uuid.UUID, purpose: str, quarantine_status: str = "clean") -> StoredFile:
    return StoredFile(
        id=uuid.uuid4(),
        organization_id=org_id,
        purpose=purpose,
        original_filename=f"secret-{uuid.uuid4().hex[:6]}.pdf",
        content_type="application/pdf",
        size_bytes=128,
        sha256_hex="a" * 64,
        storage_key=f"private/{org_id}/{purpose}/{uuid.uuid4().hex}.pdf",
        quarantine_status=quarantine_status,
        is_private=True,
    )


def test_authorization_helper_unit_rules() -> None:
    org_a, org_b, org_c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    file_a = _fake_file(org_a, "trade_document")
    file_c = _fake_file(org_c, "trade_document")
    file_q = _fake_file(org_a, "trade_document", quarantine_status="quarantined")

    assert_org_in(org_a, (org_a, org_b))
    with pytest.raises(HTTPException) as exc_org:
        assert_org_in(org_c, (org_a, org_b))
    assert exc_org.value.status_code == 404

    assert assert_stored_file_allowed_for_parties(
        file_a, allowed_org_ids=(org_a, org_b), expected_purpose="trade_document"
    ) is file_a

    with pytest.raises(HTTPException) as exc_missing:
        assert_stored_file_allowed_for_parties(None, allowed_org_ids=(org_a, org_b))
    assert exc_missing.value.status_code == 404

    with pytest.raises(HTTPException) as exc_party:
        assert_stored_file_allowed_for_parties(file_c, allowed_org_ids=(org_a, org_b))
    assert exc_party.value.status_code == 404

    with pytest.raises(HTTPException) as exc_quarantine:
        assert_stored_file_allowed_for_parties(file_q, allowed_org_ids=(org_a, org_b), require_clean=True)
    assert exc_quarantine.value.status_code == 403

    # Admin may attach participant org A's file, but NEVER third-party org C's file
    assert assert_stored_file_attachable(
        file_a, actor_org_id=org_b, participant_org_ids=(org_a, org_b), actor_role="admin", expected_purpose="trade_document"
    ) is file_a
    with pytest.raises(HTTPException) as exc_admin_c:
        assert_stored_file_attachable(
            file_c, actor_org_id=org_a, participant_org_ids=(org_a, org_b), actor_role="admin", expected_purpose="trade_document"
        )
    assert exc_admin_c.value.status_code == 404

    # Non-admin B cannot attach A's file even though A is a participant
    with pytest.raises(HTTPException) as exc_nonadmin:
        assert_stored_file_attachable(
            file_a, actor_org_id=org_b, participant_org_ids=(org_a, org_b), actor_role="supplier", expected_purpose="trade_document"
        )
    assert exc_nonadmin.value.status_code == 404


def test_order_and_inquiry_file_binding_idor_and_admin_boundaries(client: TestClient) -> None:
    buyer_a = _register(client, org_type="buyer", prefix="idora")
    supplier_b = _register(client, org_type="supplier", prefix="idorb")
    outsider_c = _register(client, org_type="buyer", prefix="idorc")
    admin_seed = _register(client, org_type="buyer", prefix="idoradm")

    oid_a = uuid.UUID(buyer_a["org"]["id"])
    oid_b = uuid.UUID(supplier_b["org"]["id"])
    oid_c = uuid.UUID(outsider_c["org"]["id"])
    uid_a = uuid.UUID(buyer_a["user"]["id"])
    uid_b = uuid.UUID(supplier_b["user"]["id"])
    uid_c = uuid.UUID(outsider_c["user"]["id"])
    uid_adm = uuid.UUID(admin_seed["user"]["id"])
    oid_adm = uuid.UUID(admin_seed["org"]["id"])

    # Upload real private file for Org A via inquiry upload, plus seed synthetic Order, Thread, Foreign Files, Invoice & Media
    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        # Promote admin_seed membership to platform admin
        adm_m = admin_db.query(Membership).filter_by(user_id=uid_adm, organization_id=oid_adm).one()
        adm_m.role = "admin"

        comp_a = admin_db.query(Company).filter_by(organization_id=oid_a).one()
        comp_b = admin_db.query(Company).filter_by(organization_id=oid_b).one()
        comp_a.moderation_status = "approved"
        comp_b.moderation_status = "approved"

        rfq = RFQ(
            buyer_org_id=oid_a,
            buyer_user_id=uid_a,
            title="IDOR Test Basmati Lot",
            category_slug="rice",
            hs_code="100630",
            quantity=Decimal("10"),
            unit="mt",
            destination_country="AE",
            status="awarded",
            is_public_to_suppliers=True,
        )
        admin_db.add(rfq)
        admin_db.flush()

        quote = Quote(
            rfq_id=rfq.id,
            supplier_org_id=oid_b,
            supplier_company_id=comp_b.id,
            supplier_user_id=uid_b,
            unit_price=Decimal("1000"),
            unit_price_usd=Decimal("1000"),
            currency="USD",
            quantity_offered=Decimal("10"),
            unit="mt",
            moq_offered=Decimal("1"),
            incoterm="FOB",
            lead_time_days=14,
            status="accepted",
        )
        admin_db.add(quote)
        admin_db.flush()

        order = OrderRecord(
            order_number=f"IDOR-{uuid.uuid4().hex[:8]}",
            rfq_id=rfq.id,
            quote_id=quote.id,
            buyer_org_id=oid_a,
            supplier_org_id=oid_b,
            product_title="IDOR Rice",
            category_slug="rice",
            quantity=Decimal("10"),
            unit="mt",
            agreed_unit_price=Decimal("1000"),
            agreed_total=Decimal("10000"),
            agreed_unit_price_usd=Decimal("1000"),
            agreed_total_usd=Decimal("10000"),
            currency="USD",
            incoterm="FOB",
            status="agreed",
            is_live_payment_enabled=False,
        )
        thread = InquiryThread(
            subject="IDOR Buyer-Supplier Thread",
            buyer_org_id=oid_a,
            supplier_org_id=oid_b,
            rfq_id=rfq.id,
            status="open",
        )
        # Foreign files owned by Org C
        secret_doc_c = StoredFile(
            organization_id=oid_c,
            uploaded_by_user_id=uid_c,
            purpose="trade_document",
            original_filename="TOP-SECRET-ORG-C.pdf",
            content_type="application/pdf",
            size_bytes=64,
            sha256_hex="c" * 64,
            storage_key=f"private/{oid_c}/trade_document/{uuid.uuid4().hex}.pdf",
            quarantine_status="clean",
            is_private=True,
        )
        secret_msg_c = StoredFile(
            organization_id=oid_c,
            uploaded_by_user_id=uid_c,
            purpose="message_attachment",
            original_filename="ORG-C-PRIVATE-MSG.pdf",
            content_type="application/pdf",
            size_bytes=64,
            sha256_hex="d" * 64,
            storage_key=f"private/{oid_c}/message_attachment/{uuid.uuid4().hex}.pdf",
            quarantine_status="clean",
            is_private=True,
        )
        # Product owned by Org B with mismatched Org C StoredFile & quarantined StoredFile
        prod_b = Product(
            company_id=comp_b.id,
            organization_id=oid_b,
            title="IDOR Supplier Product",
            slug=f"idor-supplier-product-{uuid.uuid4().hex[:8]}",
            category_slug="rice",
            hs_code="100630",
            origin_country="IN",
            moq=Decimal("1"),
            unit="mt",
            moderation_status="approved",
        )
        inv_a = BillingInvoice(
            organization_id=oid_a,
            number=f"INV-{uuid.uuid4().hex[:8]}",
            currency="USD",
            amount_minor=4900,
            status="paid",
            simulated=True,
            line_items=[],
            created_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        admin_db.add_all([order, thread, secret_doc_c, secret_msg_c, prod_b, inv_a])
        admin_db.flush()

        # Simulate a corrupted/pre-existing DB link pointing to Org C's private files
        linked_milestone = ShipmentDocumentStatus(
            order_id=order.id,
            record_type="document",
            doc_or_milestone_name="Corrupted Cross-Tenant Link",
            status="pending",
            file_id=secret_doc_c.id,
            updated_by_user_id=uid_a,
        )
        linked_msg = Message(
            thread_id=thread.id,
            sender_user_id=uid_a,
            sender_org_id=oid_a,
            body="Corrupted link test",
            attachment_file_id=secret_msg_c.id,
        )
        mismatched_media = ProductMedia(
            product_id=prod_b.id,
            organization_id=oid_b,
            file_id=secret_doc_c.id,
            media_type="image",
        )
        admin_db.add_all([linked_milestone, linked_msg, mismatched_media])
        admin_db.commit()

        order_id = order.id
        thread_id = thread.id
        secret_doc_c_id = secret_doc_c.id
        secret_msg_c_id = secret_msg_c.id
        prod_b_id = prod_b.id
        inv_a_id = inv_a.id
        mismatched_media_id = mismatched_media.id
    finally:
        admin_db.close()

    # Re-login admin so JWT reflects role=admin
    admin_tok = _login(client, admin_seed["user"]["email"], "StrongIdorPassword#2026!")["access_token"]
    hdr_a = _hdr(buyer_a["access_token"])
    hdr_b = _hdr(supplier_b["access_token"])
    hdr_c = _hdr(outsider_c["access_token"])
    hdr_adm = _hdr(admin_tok)

    # 1. Outsider Org C denied on A<->B order & inquiry
    assert client.get(f"/api/v1/orders/{order_id}", headers=hdr_c).status_code in {403, 404}
    assert client.get(f"/api/v1/orders/{order_id}/documents/{secret_doc_c_id}", headers=hdr_c).status_code in {403, 404}
    assert client.get(f"/api/v1/inquiries/{thread_id}/messages", headers=hdr_c).status_code in {403, 404}
    assert client.get(f"/api/v1/inquiries/{thread_id}/attachments/{secret_msg_c_id}", headers=hdr_c).status_code in {403, 404}

    # 2. Neither Buyer A nor Admin can attach Org C's foreign file to A<->B order or thread
    for hdr in (hdr_a, hdr_adm):
        r_order_attach = client.post(
            f"/api/v1/orders/{order_id}/shipments",
            headers=hdr,
            json={"record_type": "document", "doc_or_milestone_name": "Injected Doc", "status": "pending", "file_id": str(secret_doc_c_id)},
        )
        assert r_order_attach.status_code == 404, r_order_attach.text

        r_msg_attach = client.post(
            f"/api/v1/inquiries/{thread_id}/messages",
            headers=hdr,
            json={"body": "Attempt foreign attach", "attachment_file_id": str(secret_msg_c_id)},
        )
        assert r_msg_attach.status_code == 404, r_msg_attach.text

    # 3. Even with a pre-existing corrupted DB link, downloads return 404 AND order JSON omits Org C's filename
    for hdr in (hdr_a, hdr_b, hdr_adm):
        assert client.get(f"/api/v1/orders/{order_id}/documents/{secret_doc_c_id}", headers=hdr).status_code == 404
        assert client.get(f"/api/v1/inquiries/{thread_id}/attachments/{secret_msg_c_id}", headers=hdr).status_code == 404

    order_view_a = client.get(f"/api/v1/orders/{order_id}", headers=hdr_a)
    assert order_view_a.status_code == 200
    assert "TOP-SECRET-ORG-C.pdf" not in order_view_a.text

    # 4. Legitimate participants retain access to their order and thread
    assert client.get(f"/api/v1/orders/{order_id}", headers=hdr_b).status_code == 200
    assert client.get(f"/api/v1/inquiries/{thread_id}/messages", headers=hdr_b).status_code == 200

    # 5. Invoice & product ownership IDOR checks
    assert client.get(f"/api/v1/billing/invoices/{inv_a_id}/download", headers=hdr_c).status_code == 404
    assert client.get(f"/api/v1/billing/invoices/{inv_a_id}/download", headers=hdr_a).status_code == 200
    assert client.delete(f"/api/v1/products/{prod_b_id}", headers=hdr_c).status_code in {403, 404}

    # 6. Product media with mismatched Org C StoredFile returns 404 and delete never removes Org C's StoredFile
    assert client.get(f"/api/v1/products/{prod_b_id}/media/{mismatched_media_id}/content", headers=hdr_b).status_code == 404
    assert client.delete(f"/api/v1/products/{prod_b_id}/media/{mismatched_media_id}", headers=hdr_b).status_code == 204
    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        assert admin_db.get(StoredFile, secret_doc_c_id) is not None
    finally:
        admin_db.close()
