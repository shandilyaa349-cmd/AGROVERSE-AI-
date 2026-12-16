"""Finder API integration tests using synthetic organizations in the test database."""

import secrets
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_admin_session
from app.main import app
from app.models import Company, Product, StoredFile, User, VerificationEvidence, VerificationRecord


@pytest.fixture(scope="module")
def finder_data():
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()
    with TestClient(app) as client:
        def register(kind, country):
            tag = secrets.token_hex(5)
            response = client.post("/api/v1/auth/register", json={
                "email": f"finder-{tag}@example.com", "password": "StrongPassword#2026",
                "full_name": f"Finder {tag}", "org_name": f"Finder {kind} {tag}",
                "org_type": kind, "country_code": country, "state_region": "Test", "city": "Test",
            })
            assert response.status_code == 201, response.text
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        buyer = register("buyer", "AE")
        supplier = register("supplier", "IN")
        other = register("buyer", "IN")
        company_ids = []
        for headers in (buyer, supplier, other):
            response = client.get("/api/v1/companies/me", headers=headers)
            assert response.status_code == 200, response.text
            company_ids.append(uuid.UUID(response.json()["id"]))
        for headers in (buyer, supplier):
            response = client.patch(f"/api/v1/companies/{company_ids[0 if headers is buyer else 1]}", headers=headers,
                json={"primary_categories": ["rice"], "public_contact_email": "private@example.test",
                      "show_contact_publicly": False})
            assert response.status_code == 200, response.text
        product_ids = []
        for title, moq, price in (("Finder Basmati rice priced", 5, 800), ("Finder rice unpriced", 30, None)):
            response = client.post("/api/v1/products", headers=supplier, json={
                "title": title, "category_slug": "rice", "hs_code": "100630", "origin_country": "IN",
                "moq": moq, "unit": "mt", "price_min_usd": price,
            })
            assert response.status_code == 201, response.text
            product_ids.append(uuid.UUID(response.json()["id"]))
        response = client.post("/api/v1/rfqs", headers=buyer, json={
            "confirmed": True,
            "title": "Finder rice requirement", "category_slug": "rice", "hs_code": "100630",
            "quantity": 100, "unit": "mt", "destination_country": "IN", "target_price_usd": 900,
            "is_public_to_suppliers": True,
        })
        assert response.status_code == 201, response.text
        rfq_id = response.json()["id"]
        db = get_admin_session()
        try:
            for cid in company_ids:
                db.get(Company, cid).moderation_status = "approved"
            db.get(Company, company_ids[0]).verification_status = "verified"
            reviewer = db.query(User).filter(User.email == "admin.demo@agroverse.example").one()
            checked = datetime.now(timezone.utc)
            record = VerificationRecord(company_id=company_ids[0],
                organization_id=db.get(Company, company_ids[0]).organization_id,
                verification_type="BUSINESS_REGISTRY", identifier_value="TEST-ONLY",
                source_name="Synthetic registry", verification_scope="Synthetic test",
                status="verified", checked_at=checked, reviewed_at=checked, reviewer_user_id=reviewer.id, is_demo=False)
            file = StoredFile(organization_id=record.organization_id, uploaded_by_user_id=reviewer.id,
                              purpose="verification_evidence", original_filename="synthetic.pdf",
                              content_type="application/pdf", size_bytes=1, sha256_hex="0" * 64,
                              storage_key=f"synthetic/{uuid.uuid4()}", quarantine_status="clean", is_private=True)
            db.add_all([record, file])
            db.flush()
            db.add(VerificationEvidence(verification_record_id=record.id, organization_id=record.organization_id,
                                        file_id=file.id, evidence_label="Synthetic fixture", submitted_by_user_id=reviewer.id))
            for pid in product_ids:
                db.get(Product, pid).moderation_status = "approved"
            db.commit()
        finally:
            db.close()
        yield client, buyer, supplier, other, company_ids, product_ids, rfq_id


def test_profile_search_category_hs_country_and_privacy(finder_data):
    client, _, _, _, ids, _, _ = finder_data
    response = client.get("/api/v1/companies", params={
        "company_type": "buyer", "q": "Basmati rice", "hs_code": "100630",
        "country_code": "AE", "country_name": "United Arab Emirates", "include_demo": "false",
    })
    assert response.status_code == 200, response.text
    rows = response.json()["items"]
    assert [r["id"] for r in rows] == [str(ids[0])]
    assert rows[0]["verification_checked_at"] is not None
    assert rows[0].get("public_contact_email") is None
    assert "iec_number" not in rows[0]
    assert client.get("/api/v1/companies", params={"company_type": "buyer", "hs_code": "1001",
        "q": "Basmati rice", "country_code": "AE"}).json()["total"] == 0


def test_products_price_quantity_unit_country_and_pagination(finder_data):
    client, _, _, _, _, ids, _ = finder_data
    base = {"q": "Finder", "category": "rice", "hs_code": "1006", "origin_country": "IN",
            "origin_country_name": "India", "include_demo": "false", "page_size": 1}
    response = client.get("/api/v1/products", params={**base, "has_price": "true", "max_moq": 10, "unit": "mt"})
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == str(ids[0])
    response = client.get("/api/v1/products", params={**base, "has_price": "false"})
    assert response.json()["items"][0]["id"] == str(ids[1])
    first = client.get("/api/v1/products", params={**base, "page": 1}).json()
    second = client.get("/api/v1/products", params={**base, "page": 2}).json()
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["id"] != second["items"][0]["id"]
    assert client.get("/api/v1/products", params={**base, "max_moq": 10, "unit": "kg"}).json()["total"] == 0
    ranked = client.get("/api/v1/products", params={**base, "sort": "relevance", "specification": "unlisted"})
    assert ranked.status_code == 200 and ranked.json()["total"] == 0
    ranked = client.get("/api/v1/products", params={**base, "sort": "relevance", "q": "Finder Basmati rice priced"})
    assert ranked.status_code == 200 and ranked.json()["items"][0]["id"] == str(ids[0])


def test_public_requirements_filters_and_identity_redaction(finder_data):
    client, _, _, _, _, _, rfq_id = finder_data
    response = client.get("/api/v1/rfqs/public", params={
        "q": "Finder rice requirement", "buyer_country": "AE", "buyer_country_name": "United Arab Emirates",
        "min_quantity": 100, "unit": "mt", "has_price": "true", "verification_status": "verified",
    })
    assert response.status_code == 200, response.text
    rows = response.json()["items"]
    assert len(rows) == 1 and rows[0]["id"] == rfq_id
    assert "buyer_org_id" not in rows[0] and "buyer_user_id" not in rows[0]
    assert client.get("/api/v1/rfqs/public", params={"q": "Finder rice requirement",
        "min_quantity": 101}).json()["total"] == 0


def test_shortlist_persists_and_is_tenant_scoped(finder_data):
    client, buyer, _, other, company_ids, product_ids, _ = finder_data
    for target_type, target_id in (("company", company_ids[1]), ("product", product_ids[0])):
        response = client.post("/api/v1/leads", headers=buyer,
            json={"target_type": target_type, "target_id": str(target_id), "tags": []})
        assert response.status_code == 201, response.text
    saved = client.get("/api/v1/leads", headers=buyer).json()
    assert len(saved) == 2 and all(not r["target_is_demo"] for r in saved)
    assert client.get("/api/v1/leads", headers=other).json() == []
    assert client.delete("/api/v1/leads/" + saved[0]["id"], headers=other).status_code in (403, 404)
    assert client.delete("/api/v1/leads/" + saved[0]["id"], headers=buyer).status_code == 204
    assert len(client.get("/api/v1/leads", headers=buyer).json()) == 1
