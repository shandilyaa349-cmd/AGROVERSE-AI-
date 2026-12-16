"""Synthetic ranking, permission and scheduled-search acceptance checks."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient
from test_enterprise_workspace import register

from app.core.database import get_admin_session
from app.main import app
from app.models import RFQ, Company, Notification, Product, SourcingSearch
from app.services.sourcing_recommendations import explain, public_evidence, ranking_key, run_sourcing_tick


def test_explain_known_unknown_conflicting_and_units():
    criteria = {"category": "rice", "hs_code": "100630", "origin": "IN", "destination": "AE",
                "quantity": "100", "unit": "mt", "specifications": "1121", "require_verified": True}
    facts = {"name": "Synthetic 1121 basmati", "category": "rice", "hs_code": "100630",
             "origin": "India", "destinations": ["AE"], "moq": 1000, "unit": "kg", "verified": True}
    match = explain(criteria, facts)
    assert match["eligible"] and match["score"] == 100 and match["coverage"] == 100
    unknown = explain(criteria, {**facts, "destinations": [], "verified": False})
    assert not unknown["eligible"]
    assert any(f["state"] == "unknown" for f in unknown["factors"])
    assert not explain(criteria, {**facts, "moq": 101000, "unit": "kg"})["eligible"]
    assert not explain(criteria, {**facts, "origin": "US"})["eligible"]
    incomparable = explain({"quantity": "10", "unit": "mt", "prefer_verified": False},
                           {"moq": 1, "unit": "bag"})
    assert incomparable["eligible"] and incomparable["score"] == 0
    price = explain({"currency": "EUR", "unit": "mt", "max_price": "10", "prefer_verified": False},
                    {"price": Decimal("5"), "unit": "mt"})
    assert price["factors"][0]["state"] == "unknown"


def test_public_evidence_excludes_private_credentials_and_nonidentity_claims():
    base = {"type": "IEC_DGFT", "scope": "Registration", "status": "verified", "checked_at": "2026-01-01"}
    claims = [{**base, "source_url": "https://example.org/registry"},
              {**base, "source_url": "https://user:password@example.org/"},
              {**base, "type": "OTHER", "source_url": "https://example.org/"}]
    result = public_evidence({"claims": claims})
    assert len(result) == 2
    assert result[0]["source_url"] == "https://example.org/registry"
    assert result[1]["source_url"] is None


def test_synthetic_precision_at_three():
    criteria = {"category": "rice", "origin": "IN", "quantity": "100", "unit": "mt"}
    base = {"category": "rice", "origin": "IN", "moq": 20, "unit": "mt", "verified": True}
    fixtures = [("a", base, True), ("b", {**base, "verified": False}, True),
                ("c", {**base, "moq": None}, False), ("d", {**base, "origin": "US"}, False),
                ("e", {**base, "category": "spices"}, False), ("f", {**base, "moq": 30}, True)]
    candidates = [{"id": key, "match": explain(criteria, facts), "updated_at": "", "relevant": relevant}
                  for key, facts, relevant in fixtures]
    ranked = sorted((r for r in candidates if r["match"]["eligible"]), key=ranking_key, reverse=True)
    assert sum(r["relevant"] for r in ranked[:3]) / 3 == 1


def test_private_search_feedback_and_scheduler():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        first, first_data, _ = register(client)
        second, second_data, _ = register(client)
        supplier, supplier_data, _ = register(client)
        db = get_admin_session()
        company = db.get(Company, UUID(supplier_data["company"]["id"]))
        company.company_type = "supplier"
        company.moderation_status = "approved"
        buyer = db.get(Company, UUID(second_data["company"]["id"]))
        buyer.company_type = "buyer"
        buyer.moderation_status = "approved"
        buyer.primary_categories = ["rice"]
        product = Product(company_id=company.id, organization_id=company.organization_id,
            title="Synthetic 1121 Basmati Rice", slug="synthetic-" + company.id.hex,
            category_slug="rice", hs_code="100630", origin_country="IN", destination_markets=["AE"],
            moq=Decimal("25"), unit="mt", moderation_status="approved", is_demo=False)
        db.add(product)
        db.commit()
        product_id = str(product.id)
        db.close()
        criteria = {"category": "rice", "origin": "IN", "destination": "AE", "quantity": "100", "unit": "mt"}
        root = "/api/v1/sourcing"
        parsed = client.post(root + "/parse", headers=first,
                             json={"question": "Find basmati rice suppliers in India for UAE, 100 mt"})
        assert parsed.status_code == 200, parsed.text
        assert parsed.json()["criteria"]["origin"] == "IN"
        assert parsed.json()["criteria"]["destination"] == "AE"
        assert parsed.json()["criteria"]["quantity"] in {"100.0", "100"}
        result = client.post(root + "/recommendations/suppliers", headers=first, json=criteria)
        assert result.status_code == 200, result.text
        assert any(r["product_id"] == product_id for r in result.json()["items"])
        assert any(r["product_id"] == product_id for r in
                   client.post(root + "/recommendations/suppliers", headers=first, json=criteria).json()["items"])
        buyers = client.post(root + "/recommendations/buyers", headers=first, json={"category": "rice"})
        assert buyers.status_code == 200, buyers.text
        assert any(r["id"] == second_data["company"]["id"] for r in buyers.json()["items"])
        assert client.post(root + "/recommendations/suppliers", json=criteria).status_code == 401
        assert client.put(root + "/feedback", headers=first, json={"kind": "products", "target_id": product_id,
            "decision": "hidden"}).status_code == 204
        hidden = client.post(root + "/recommendations/products", headers=first, json=criteria).json()
        other = client.post(root + "/recommendations/products", headers=second, json=criteria).json()
        assert not any(r["id"] == product_id for r in hidden["items"])
        assert any(r["id"] == product_id for r in other["items"])
        assert client.delete(root + "/feedback", headers=first).status_code == 204
        assert client.put(root + "/preferences", headers=first, json={"criteria": criteria, "feedback_enabled": False}).status_code == 200
        assert client.get(root + "/preferences", headers=second).json()["source"] != "personal"
        assert client.put(root + "/feedback", headers=first, json={"kind": "products", "target_id": product_id,
            "decision": "useful"}).status_code == 409
        assert client.delete(root + "/preferences", headers=first).status_code == 204
        assert client.get(root + "/preferences", headers=first).json()["source"] != "personal"
        assert client.get(root + "/preferences", headers=first).json()["feedback_enabled"] is False
        payload = {"name": "India UAE rice", "kind": "products", "criteria": criteria}
        saved = client.post(root + "/searches", headers=first, json=payload)
        assert saved.status_code == 201, saved.text
        sid = saved.json()["id"]
        assert client.post(root + "/searches", headers=first, json=payload).status_code == 409
        assert client.patch(root + "/searches/" + sid, headers=second, params={"paused": True}).status_code == 404
        assert client.get(root + "/searches", headers=second).json()["items"] == []
        db = get_admin_session()
        search = db.get(SourcingSearch, UUID(sid))
        search.next_run_at = datetime.now(UTC) - timedelta(minutes=1)
        rfq = RFQ(buyer_org_id=UUID(second_data["org"]["id"]), buyer_user_id=UUID(second_data["user"]["id"]),
                  title="Synthetic private rice", category_slug="rice", hs_code="100630", quantity=10,
                  unit="mt", destination_country="AE", is_public_to_suppliers=False, status="open")
        db.add(rfq)
        public_rfq = RFQ(buyer_org_id=UUID(second_data["org"]["id"]), buyer_user_id=UUID(second_data["user"]["id"]),
                  title="Synthetic public rice", category_slug="rice", hs_code="100630", quantity=10,
                  unit="mt", destination_country="AE", is_public_to_suppliers=True, status="open", is_demo=False)
        db.add(public_rfq)
        db.add(Product(company_id=UUID(supplier_data["company"]["id"]),
            organization_id=UUID(supplier_data["org"]["id"]), title="Synthetic new basmati rice",
            slug="synthetic-new-" + UUID(supplier_data["company"]["id"]).hex, category_slug="rice",
            hs_code="100630", origin_country="IN", destination_markets=["AE"], moq=10, unit="mt",
            moderation_status="approved", is_demo=False))
        db.commit()
        db.close()
        assert client.post(root + "/recommendations/rfqs", headers=first, json=criteria).status_code == 200
        assert not any(r["title"] == "Synthetic private rice" for r in
                       client.post(root + "/recommendations/rfqs", headers=first, json=criteria).json()["items"])
        assert any(r["href"].endswith("?public=1") for r in
                   client.post(root + "/recommendations/rfqs", headers=first, json=criteria).json()["items"])
        assert run_sourcing_tick() >= 1
        assert run_sourcing_tick() == 0
        db = get_admin_session()
        assert db.get(SourcingSearch, UUID(sid)).new_count == 1
        assert len(db.get(SourcingSearch, UUID(sid)).new_ids) == 1
        assert db.query(Notification).filter(Notification.user_id == UUID(first_data["user"]["id"]),
                                              Notification.kind == "sourcing").count() == 1
        db.get(SourcingSearch, UUID(sid)).next_run_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
        db.close()
        assert run_sourcing_tick() == 1
        db = get_admin_session()
        assert db.query(Notification).filter(Notification.user_id == UUID(first_data["user"]["id"]),
                                              Notification.kind == "sourcing").count() == 1
        db.close()
        new_matches = client.post(root + "/recommendations/products", params={"search_id": sid},
                                  headers=first, json={})
        assert new_matches.status_code == 200, new_matches.text
        assert new_matches.json()["total"] == 1
        assert client.post(root + "/recommendations/products", params={"search_id": sid},
                           headers=second, json={}).status_code == 404
        assert client.patch(root + "/searches/" + sid, headers=first, params={"mark_read": True}).status_code == 200
        assert client.post(root + "/recommendations/products", params={"search_id": sid},
                           headers=first, json={}).json()["total"] == 0
        assert client.patch(root + "/searches/" + sid, headers=first, params={"paused": True}).status_code == 200
        assert client.delete(root + "/searches/" + sid, headers=first).status_code == 204
