"""Account workspace integration tests. Run with the disposable local PostgreSQL runner."""

import secrets
import uuid

from fastapi.testclient import TestClient

from app.core.database import get_admin_session
from app.main import app
from app.models import Company, Membership, VerificationRecord


def test_onboarding_profile_and_membership_boundaries():
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()
    with TestClient(app) as client:
        def register(role):
            tag = secrets.token_hex(6)
            response = client.post("/api/v1/auth/register", json={
                "email": f"account-{tag}@example.com", "password": "FixturePassword#2026",
                "full_name": "Fixture User", "org_name": "Fixture " + tag,
                "org_type": role, "country_code": "IN",
            })
            assert response.status_code == 201, response.text
            data = response.json()
            return data, {"Authorization": "Bearer " + data["access_token"]}

        buyer, bh = register("buyer")
        supplier, sh = register("supplier")
        base = "/api/v1/account-workspace"
        assert client.get(base + "/organization").status_code == 401
        original = client.get(base + "/organization", headers=bh).json()
        assert original["can_edit"] and original["draft"] is None
        draft = {"step": 3, "focus": "buyer", "business_name": "Fixture Trading", "country": "IN",
                 "commodities": ["rice"], "markets": ["AE"]}
        assert client.put(base + "/onboarding", headers=bh, json=draft).status_code == 200
        assert client.get(base + "/organization", headers=bh).json()["draft"] == draft
        assert client.get(base + "/organization", headers=sh).json()["draft"] is None
        assert client.put(base + "/onboarding", headers=bh, json={**draft, "focus": "supplier"}).status_code == 403
        assert client.put(base + "/onboarding?complete=true", headers=bh, json={**draft, "commodities": []}).status_code == 422
        assert client.put(base + "/onboarding", headers=bh, json={**draft, "commodities": ["electronics"]}).status_code == 422
        complete = client.put(base + "/onboarding?complete=true", headers=bh, json=draft)
        assert complete.status_code == 200, complete.text
        assert complete.json()["completed_at"] and complete.json()["draft"] is None
        assert complete.json()["focus"] == "buyer"
        assert complete.json()["verification_documents"]
        assert complete.json()["commodities"] == ["rice"]
        assert client.get(base + "/organization", headers=sh).json()["business_name"] != "Fixture Trading"
        with get_admin_session() as db:
            company = db.query(Company).filter(Company.organization_id == uuid.UUID(buyer["org"]["id"])).one()
            evidence = VerificationRecord(company_id=company.id, organization_id=company.organization_id,
                verification_type="BUSINESS_REGISTRY", identifier_value="SYNTHETIC", source_name="Fixture",
                verification_scope="Synthetic test", status="verified")
            db.add(evidence)
            db.commit()
            evidence_id, company_id = evidence.id, company.id
        edit = {k: draft[k] for k in ("business_name", "country", "commodities", "markets")}
        changed = client.patch(base + "/organization", headers=bh, json={**edit, "business_name": "Updated Trading"})
        assert changed.status_code == 200 and changed.json()["verification_status"] == "unverified"
        with get_admin_session() as db:
            assert db.get(VerificationRecord, evidence_id).status == "expired"
        with get_admin_session() as db:
            other_company = db.query(Company).filter(Company.organization_id == uuid.UUID(supplier["org"]["id"])).one()
            other_id = str(other_company.id)
            membership = db.get(Membership, uuid.UUID(buyer["membership"]["id"]))
            membership.is_primary = False
            db.commit()
        assert client.patch("/api/v1/companies/" + other_id, headers=bh, json={"legal_name": "Denied"}).status_code in (403, 404)
        assert client.patch(base + "/organization", headers=bh, json=edit).status_code == 403
        assert client.patch("/api/v1/companies/" + str(company_id), headers=bh, json={"legal_name": "Denied"}).status_code == 403
        assert client.put(base + "/onboarding", headers=bh, json=draft).status_code == 403
        assert client.patch(base + "/profile", headers=bh, json={"full_name": "Updated User"}).status_code == 200
        assert client.get("/api/v1/auth/me", headers=bh).json()["user"]["full_name"] == "Updated User"
        own_id = supplier["company"]["id"]
        assert client.patch("/api/v1/companies/" + own_id, headers=sh, json={"company_type": "both"}).status_code == 403
        assert client.get(base + "/organization", headers={"Authorization": "Bearer expired"}).status_code == 401
