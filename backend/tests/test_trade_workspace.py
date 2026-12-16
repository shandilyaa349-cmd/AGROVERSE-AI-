"""Isolated synthetic RFQ-to-order workflow and authorization tests."""

import secrets
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.main import app


def test_trade_workspace_lifecycle(monkeypatch):
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()
    with TestClient(app) as client:
        def register(kind):
            tag = secrets.token_hex(5)
            response = client.post("/api/v1/auth/register", json={
                "email": f"trade-{tag}@example.com", "password": "StrongPassword#2026",
                "full_name": f"Trade {tag}", "org_name": f"Trade {kind} {tag}",
                "org_type": kind, "country_code": "IN", "state_region": "Test", "city": "Test",
            })
            assert response.status_code == 201, response.text
            token = response.json()["access_token"]
            me = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + token})
            assert me.status_code == 200, me.text
            return {"Authorization": "Bearer " + token}, me.json()["org"]

        buyer, buyer_me = register("buyer")
        supplier, supplier_me = register("supplier")
        outsider, _ = register("buyer")
        second_supplier, _ = register("supplier")

        def call(method, path, headers, data=None, expected=200):
            response = client.request(method, "/api/v1" + path, headers=headers, json=data)
            assert response.status_code == expected, (path, response.status_code, response.text)
            return response.json() if response.content else None

        suggestion = call("POST", "/rfq-assistance/description", buyer, {"title": "Milling wheat"})
        assert suggestion["provider"] == "template" and "Milling wheat" in suggestion["description"]
        with monkeypatch.context() as patch:
            patch.setattr("app.api.v1.rfqs.get_settings", lambda: SimpleNamespace(
                AI_PROVIDER="ollama", OLLAMA_BASE_URL="http://127.0.0.1:11434", OLLAMA_MODEL="test"))
            patch.setattr("app.api.v1.rfqs.OllamaAIAdapter.complete", lambda *a, **kw: "Review this wheat request.")
            assert call("POST", "/rfq-assistance/description", buyer, {"title": "Wheat"})["provider"] == "local_ollama"
            def unavailable(*args, **kwargs):
                raise httpx.ConnectError("offline")
            patch.setattr("app.api.v1.rfqs.OllamaAIAdapter.complete", unavailable)
            assert call("POST", "/rfq-assistance/description", buyer, {"title": "Wheat"})["provider"] == "template"

        draft = call("POST", "/rfq-drafts", buyer, {"title": "Wheat request"}, 201)
        did = draft["id"]
        assert call("GET", "/rfq-drafts", outsider) == []
        call("PATCH", f"/rfq-drafts/{did}", outsider, {"title": "Other"}, 404)
        call("POST", f"/rfq-drafts/{did}/publish", buyer, {"confirmed": True}, 422)
        fields = {
            "title": "Bulk wheat requirement", "category_slug": "grains", "hs_code": "1001",
            "description": "Milling wheat, bagged", "quantity": 100, "unit": "mt",
            "destination_country": "AE", "origin_country_preference": "IN", "incoterm": "FOB",
            "delivery_date": (date.today() + timedelta(days=30)).isoformat(), "is_public_to_suppliers": True,
        }
        call("POST", "/rfqs", buyer, fields, 422)
        call("PATCH", f"/rfq-drafts/{did}", buyer, fields)
        call("POST", f"/rfq-drafts/{did}/publish", buyer, {}, 422)
        rfq = call("POST", f"/rfq-drafts/{did}/publish", buyer, {"confirmed": True})
        rid = rfq["id"]
        assert rfq["delivery_date"] == fields["delivery_date"]
        assert call("POST", f"/rfq-drafts/{did}/publish", buyer, {"confirmed": True})["id"] == rid
        assert call("GET", "/rfq-drafts", buyer) == []
        call("PATCH", f"/rfq-drafts/{did}", buyer, fields, 409)
        assert call("GET", "/rfqs?scope=owned", buyer)["total"] == 1

        quote_fields = {"unit_price": 240, "currency": "EUR", "quantity_offered": 100,
                        "unit": "mt", "moq_offered": 20, "incoterm": "FOB",
                        "lead_time_days": 14, "valid_until": (date.today() + timedelta(days=10)).isoformat(),
                        "specifications": "Milling grade"}
        call("POST", f"/rfqs/{rid}/quotes", supplier, {**quote_fields, "unit": "kg"}, 422)
        quote = call("POST", f"/rfqs/{rid}/quotes", supplier, quote_fields, 201)
        qid = quote["id"]
        assert quote["currency"] == "EUR" and quote["unit_price_usd"] is None
        call("POST", f"/rfqs/{rid}/quotes", supplier, quote_fields, 409)
        revised = call("PATCH", f"/quotes/{qid}/revision", supplier,
                       {**quote_fields, "unit_price": 235, "expected_revision": 1})
        assert revised["revision"] == 2
        assert {"quote_received", "quote_revised"} <= {n["kind"] for n in call("GET", "/notifications", buyer)}
        call("PATCH", f"/quotes/{qid}/revision", supplier, {**quote_fields, "expected_revision": 1}, 409)
        alternative = call("POST", f"/rfqs/{rid}/quotes", second_supplier,
                           {**quote_fields, "unit_price": 250}, 201)
        denied = client.patch(f"/api/v1/quotes/{qid}", headers=outsider, json={"status": "accepted"})
        assert denied.status_code in (403, 404), denied.text
        call("PATCH", f"/quotes/{qid}", buyer, {"status": "accepted"}, 422)
        accepted = call("PATCH", f"/quotes/{qid}", buyer, {"status": "accepted", "confirmed": True})
        assert accepted["status"] == "accepted"
        alternatives = call("GET", f"/rfqs/{rid}/quotes", buyer)
        assert next(q for q in alternatives if q["id"] == alternative["id"])["status"] == "rejected"
        call("PATCH", f"/quotes/{alternative['id']}", buyer, {"status": "accepted", "confirmed": True}, 409)
        order = call("POST", "/orders", buyer, {"quote_id": qid}, 201)
        oid = order["id"]
        assert order["currency"] == "EUR" and float(order["agreed_total"]) == 23500
        call("POST", "/orders", buyer, {"quote_id": qid}, 409)
        call("GET", f"/orders/{oid}", outsider, expected=404)
        call("PATCH", f"/orders/{oid}/status", outsider, {"status": "docs_pending"}, 404)
        call("PATCH", f"/orders/{oid}/status", buyer, {"status": "delivered"}, 409)
        call("PATCH", f"/orders/{oid}/status", buyer, {"status": "docs_pending"})
        milestone = call("POST", f"/orders/{oid}/shipments", supplier, {
            "record_type": "document", "doc_or_milestone_name": "Packing list",
            "status": "uploaded", "reference_note": "Manually recorded test reference",
        }, 201)
        assert milestone["status"] == "uploaded"
        updated = call("GET", f"/orders/{oid}", supplier)
        assert updated["status_history"] and updated["shipment_statuses"]
        assert updated["is_live_payment_enabled"] is False
        assert {"quote_accepted", "order_agreed", "order_updated"} <= {
            n["kind"] for n in call("GET", "/notifications", supplier)
        }
        assert "order_milestone" in {n["kind"] for n in call("GET", "/notifications", buyer)}
        # The order link resolves participants server-side and rejects an unrelated organization.
        thread = call("POST", "/inquiries", buyer, {
            "subject": "Order documents", "supplier_org_id": supplier_me["id"],
            "order_id": oid, "initial_message": "Please confirm the packing list.",
        }, 201)
        assert thread["order_id"] == oid and thread["rfq_id"] == rid
        call("POST", "/inquiries", outsider, {
            "subject": "Unauthorized", "supplier_org_id": supplier_me["id"],
            "order_id": oid, "initial_message": "Test",
        }, 404)
        call("GET", f"/inquiries/{thread['id']}/messages", outsider, expected=404)
