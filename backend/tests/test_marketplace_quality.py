"""Synthetic marketplace evidence and moderation acceptance tests."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal, set_rls_context
from app.main import app
from app.models import DatasetDefinition, DatasetRow, Membership, User, VerificationRecord
from app.services.marketplace_quality import (
    evidence_freshness,
    has_dated_source,
    normalize_country,
    normalize_unit,
    quality_warnings,
)


@pytest.fixture
def client():
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def register(client, name, kind="supplier"):
    response = client.post("/api/v1/auth/register", json={
        "email": f"quality-{uuid4().hex}@agrotest.example", "password": "StrongPassword#2026",
        "full_name": "Synthetic Reviewer Fixture", "org_name": name,
        "org_type": kind, "country_code": "IN",
    })
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}, response.json()


def admin(client):
    import os
    response = client.post("/api/v1/auth/login", json={
        "email": "admin.demo@agroverse.example", "password": os.environ["DEMO_SEED_PASSWORD"],
    })
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_normalization_and_provenance():
    now = datetime.now(timezone.utc)
    assert normalize_country("United Arab Emirates") == "AE"
    assert normalize_country("India") == "IN"
    assert normalize_unit("metric tonne") == "mt"
    with pytest.raises(ValueError):
        normalize_country("Atlantis")
    assert quality_warnings("Basmati rice", "100699", "mt")
    assert not quality_warnings("Basmati rice", "100630", "mt")
    assert evidence_freshness(now - timedelta(days=181)) == "stale"
    assert evidence_freshness(now + timedelta(days=1)) == "unknown"
    assert evidence_freshness(now, True) == "conflicting"
    assert not has_dated_source({"source_url": "https://example.org", "retrieved_at": "bad"})
    assert not has_dated_source({"source_url": "https://[", "retrieved_at": now.isoformat()})
    assert has_dated_source({"source_url": "https://example.org", "retrieved_at": now.isoformat()})


def test_basmati_review_privacy_expiry_and_duplicates(client, monkeypatch):
    from app.api.v1 import verification

    name = "Synthetic Basmati " + uuid4().hex
    owner, account = register(client, name)
    outsider, _ = register(client, "Other " + uuid4().hex, "buyer")
    reviewer = admin(client)
    company_id = account["company"]["id"]
    assert client.post(f"/api/v1/admin/moderation/companies/{company_id}", headers=reviewer,
                       json={"status": "approved"}).status_code == 200
    response = client.post("/api/v1/verifications", headers=owner, json={
        "verification_type": "APEDA_ERCMC", "identifier_value": "SYNTHETIC-1234",
        "source_name": "Synthetic certificate", "verification_scope": "APEDA registration",
    })
    assert response.status_code == 201
    vid = response.json()["id"]
    decision = f"/api/v1/admin/moderation/verifications/{vid}"
    assert client.post(decision, headers=owner, json={"status": "verified", "review_notes": "Reviewed"}).status_code == 403
    assert client.post(decision, headers=reviewer, json={"status": "verified", "review_notes": "Reviewed"}).status_code == 409

    monkeypatch.setattr(verification, "get_registry_connector", lambda _: SimpleNamespace(
        is_configured=lambda: True,
        lookup=lambda **_: SimpleNamespace(status="verified", checked_at=datetime.now(timezone.utc),
                                             official_portal_url="https://example.org", message="Synthetic lookup",
                                             raw_summary=None, connector_configured=True),
    ))
    check = client.post(f"/api/v1/verifications/{vid}/check", headers=owner)
    assert check.status_code == 200
    assert check.json()["verification"]["status"] == "pending"
    public = client.get(f"/api/v1/companies/{company_id}").json()
    assert public["verification_status"] != "verified"
    upload = client.post(f"/api/v1/verifications/{vid}/evidence", headers=owner,
                         data={"evidence_label": "Synthetic APEDA certificate"},
                         files={"file": ("certificate.pdf", b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n", "application/pdf")})
    assert upload.status_code == 201
    doc_id = upload.json()["id"]
    assert client.get(f"/api/v1/verifications/{vid}/evidence/{doc_id}/download-token", headers=outsider).status_code in {403, 404}
    clarification = client.post(decision, headers=reviewer, json={"status": "needs_clarification", "review_notes": "Confirm scope"})
    assert clarification.status_code == 200
    reviewed = client.post(decision, headers=reviewer, json={
        "status": "verified", "review_notes": "Synthetic certificate and identity checked",
        "public_source_url": "https://example.org/registry",
    })
    assert reviewed.status_code == 200, reviewed.text
    public = client.get(f"/api/v1/companies/{company_id}").json()
    assert public["verification_status"] == "verified"
    assert public["verification_claims"][0]["scope"] == "APEDA registration"
    assert "SYNTHETIC-1234" not in str(public)
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        record = db.get(VerificationRecord, vid)
        record.expires_at = datetime.now(timezone.utc).date() - timedelta(days=1)
        db.commit()
    public = client.get(f"/api/v1/companies/{company_id}").json()
    assert public["verification_status"] == "expired"
    assert public["verified_badges"] == []
    assert public["verification_claims"][0]["status"] == "expired"

    listing = {"title": "1121 Basmati Rice", "category_slug": "rice", "hs_code": "100630",
               "origin_country": "India", "destination_markets": ["UAE"], "moq": "100", "unit": "metric tonne"}
    first = client.post("/api/v1/products", headers=owner, json=listing)
    assert first.status_code == 201, first.text
    assert first.json()["origin_country"] == "IN" and first.json()["unit"] == "mt"
    second = client.post("/api/v1/products", headers=owner, json=listing)
    assert second.status_code == 201 and second.json()["moderation_status"] == "pending"
    invalid = client.post("/api/v1/products", headers=owner, json={**listing, "hs_code": "100699"})
    assert invalid.status_code == 422
    queue = client.get("/api/v1/admin/moderation/queue", headers=reviewer).json()
    case = next(r for r in queue["quality_reviews"] if r["target_id"] == second.json()["id"])
    endpoint = f"/api/v1/admin/moderation/quality/{case['id']}"
    assert client.post(endpoint, headers=owner, json={"status": "approved", "notes": "Checked"}).status_code == 403
    assert client.post(endpoint, headers=reviewer, json={"status": "approved"}).status_code == 422
    assert client.post(endpoint, headers=reviewer, json={"status": "approved", "notes": "Reviewed synthetic duplicate"}).status_code == 200
    report = client.post("/api/v1/marketplace/quality-reports", headers=outsider, json={
        "target_type": "company", "target_id": company_id, "reason": "outdated_information",
    })
    assert report.status_code == 201


def test_ai_dataset_requires_scoped_review_and_dated_source(client):
    reviewer = admin(client)
    owner, _ = register(client, "Synthetic buyer " + uuid4().hex, "buyer")
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        user = db.query(User).filter(User.email == "admin.demo@agroverse.example").one()
        membership = db.query(Membership).filter(Membership.user_id == user.id).first()
        dataset = DatasetDefinition(organization_id=membership.organization_id, user_id=user.id,
                                    name="Synthetic rice research", prompt="Review rice source")
        db.add(dataset)
        db.flush()
        row = DatasetRow(dataset_id=dataset.id, organization_id=membership.organization_id,
                         row_data_json={"legal_name": "Synthetic supplier"},
                         cell_provenance_json={}, dedupe_key="synthetic")
        db.add(row)
        db.flush()
        dataset_id, row_id = dataset.id, row.id
        db.commit()
    base = f"/api/ask/datasets/{dataset_id}/rows/{row_id}"
    assert client.post(base + "/approve", headers=reviewer).json()["status"] == "pending_review"
    decision = {"decision": "approved", "notes": "Synthetic source checked"}
    assert client.post(base + "/review", headers=owner, json=decision).status_code == 403
    assert client.post(base + "/review", headers=reviewer, json=decision).status_code == 409
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        row = db.get(DatasetRow, row_id)
        row.cell_provenance_json = {"legal_name": {"source_url": "https://example.org/rice",
                                                   "retrieved_at": datetime.now(timezone.utc).isoformat()}}
        db.commit()
    assert client.post(base + "/review", headers=reviewer, json=decision).status_code == 200


def test_buyer_public_rfq_association_requires_consent(client):
    buyer, account = register(client, "Synthetic buyer " + uuid4().hex, "buyer")
    outsider, _ = register(client, "Other buyer " + uuid4().hex, "buyer")
    reviewer = admin(client)
    company_id = account["company"]["id"]
    assert client.post(f"/api/v1/admin/moderation/companies/{company_id}", headers=reviewer,
                       json={"status": "approved"}).status_code == 200
    base = {"confirmed": True, "title": "Synthetic basmati purchase", "category_slug": "rice",
            "hs_code": "100630", "quantity": 100, "unit": "mt", "destination_country": "AE"}
    public = client.post("/api/v1/rfqs", headers=buyer, json={**base, "is_public_to_suppliers": True})
    private = client.post("/api/v1/rfqs", headers=buyer, json={**base, "is_public_to_suppliers": False})
    assert public.status_code == private.status_code == 201
    endpoint = f"/api/v1/companies/{company_id}/public-rfqs"
    assert client.get(endpoint).status_code == 404
    assert client.patch(f"/api/v1/companies/{company_id}", headers=outsider,
                        json={"show_public_rfqs": True}).status_code in {403, 404}
    assert client.patch(f"/api/v1/companies/{company_id}", headers=buyer,
                        json={"show_public_rfqs": True}).status_code == 200
    result = client.get(endpoint)
    assert result.status_code == 200
    assert [item["id"] for item in result.json()["items"]] == [public.json()["id"]]
    assert "buyer_org_id" not in result.text
    assert client.patch(f"/api/v1/companies/{company_id}", headers=buyer,
                        json={"show_public_rfqs": False}).status_code == 200
    assert client.get(endpoint).status_code == 404


def test_phytosanitary_review_does_not_verify_company_identity(client):
    owner, account = register(client, "Synthetic certificate " + uuid4().hex)
    reviewer = admin(client)
    company_id = account["company"]["id"]
    assert client.post(f"/api/v1/admin/moderation/companies/{company_id}", headers=reviewer,
                       json={"status": "approved"}).status_code == 200
    record = client.post("/api/v1/verifications", headers=owner, json={
        "verification_type": "PHYTOSANITARY", "identifier_value": "SYNTHETIC-01",
        "source_name": "Synthetic certificate", "verification_scope": "Consignment certificate",
    })
    assert record.status_code == 201
    vid = record.json()["id"]
    upload = client.post(f"/api/v1/verifications/{vid}/evidence", headers=owner,
                         data={"evidence_label": "Synthetic certificate"},
                         files={"file": ("certificate.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")})
    assert upload.status_code == 201
    assert client.post(f"/api/v1/admin/moderation/verifications/{vid}", headers=reviewer,
                       json={"status": "verified", "review_notes": "Certificate reviewed"}).status_code == 200
    public = client.get(f"/api/v1/companies/{company_id}").json()
    assert public["verification_status"] != "verified"
    assert public["verification_claims"][0]["type"] == "PHYTOSANITARY"


def test_pending_company_duplicates_are_flagged_for_review(client):
    name = "Synthetic duplicate " + uuid4().hex
    _, first = register(client, name)
    _, second = register(client, name)
    queue = client.get("/api/v1/admin/moderation/queue", headers=admin(client)).json()
    cases = [r for r in queue["quality_reviews"] if r["target_id"] == second["company"]["id"]]
    assert any("duplicate" in r["reason"].lower() for r in cases)
    assert first["company"]["id"] != second["company"]["id"]
