"""Synthetic two-party shipment workflow and isolation checks on a disposable database."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from test_enterprise_workspace import register

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models import Notification, OrderRecord, Shipment, ShipmentIssue, TradeDocument
from app.services.trade_operations import authorized_ask_summary
from app.services.trade_operations_scheduler import run_trade_overdue_tick

BASE = "/api/v1/trade-operations"


def test_trade_operations_acceptance():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        buyer, b, _ = register(client)
        supplier, s, _ = register(client)
        outsider, o, _ = register(client)
        db = get_admin_session()
        order = OrderRecord(
            order_number="TEST-" + uuid4().hex[:16],
            buyer_org_id=UUID(b["org"]["id"]),
            supplier_org_id=UUID(s["org"]["id"]),
            product_title="Synthetic basmati rice",
            category_slug="rice",
            quantity=Decimal("100"),
            unit="MT",
            agreed_unit_price=Decimal("10"),
            agreed_total=Decimal("1000"),
            currency="USD",
            incoterm="FOB",
            status="agreed",
            is_demo=True,
        )
        db.add(order)
        db.commit()
        oid = str(order.id)
        db.close()

        def req(method, path, headers, **kwargs):
            return client.request(
                method, BASE + path, headers={**headers, "Idempotency-Key": str(uuid4())}, **kwargs
            )

        payload = {
            "order_id": oid,
            "quantity": "40",
            "origin": "India",
            "destination": "UAE",
            "transport_mode": "sea",
            "estimated_departure": "2020-01-01",
            "estimated_arrival": "2020-02-01",
            "incoterms_edition": "2020",
            "named_place": "Mumbai",
        }
        assert req("POST", "/shipments", outsider, json=payload).status_code == 404
        created = req("POST", "/shipments", buyer, json=payload)
        assert created.status_code == 201, created.text
        sid = created.json()["id"]
        p = "/shipments/" + sid
        assert created.json()["origin"] == "IN" and created.json()["destination"] == "AE"
        assert req("POST", "/shipments", supplier, json={**payload, "quantity": "61"}).status_code == 409
        second = req("POST", "/shipments", supplier, json={**payload, "quantity": "60"})
        assert second.status_code == 201
        assert req("GET", p, outsider).status_code == 404
        assert req("GET", "/shipments", outsider).json()["total"] == 0
        assert req("GET", "/overview", buyer).json()["active"] == 2
        assert req("POST", p + "/events", buyer, json={"status": "delivered"}).status_code == 409
        ev = {"status": "documents_prepared", "external_id": "fixture-1"}
        assert req("POST", p + "/simulated-events", buyer, json=ev).status_code == 200
        assert req("POST", p + "/simulated-events", supplier, json=ev).status_code == 200
        assert (
            req("POST", p + "/simulated-events", buyer, json={**ev, "status": "dispatched"}).status_code
            == 409
        )
        assert req("POST", p + "/events", buyer, json={"status": "dispatched"}).status_code == 200
        assert (
            req(
                "POST",
                p + "/events",
                buyer,
                json={
                    "status": "in_transit",
                    "occurred_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
                },
            ).status_code
            == 422
        )

        checklist = [
            {
                "kind": "commercial_invoice",
                "requirement": "required",
                "source_url": "https://www.dgft.gov.in/",
                "reviewed_at": date.today().isoformat(),
            }
        ]
        assert req("PUT", p + "/checklist", buyer, json=checklist).status_code == 200
        assert req("PUT", p + "/checklist-template", buyer).status_code == 200
        assert req("PUT", p + "/checklist-template", outsider).status_code == 404
        assert (
            req(
                "POST",
                "/shipments/" + second.json()["id"] + "/events",
                supplier,
                json={"status": "cancelled"},
            ).status_code
            == 200
        )
        third = req("POST", "/shipments", buyer, json={**payload, "quantity": "60"})
        assert third.status_code == 201, third.text
        assert third.json()["checklist"][0]["requirement"] == "required"
        assert (
            req(
                "PUT", p + "/checklist", buyer, json=[{**checklist[0], "source_url": "https://example.org"}]
            ).status_code
            == 422
        )
        upload = req(
            "POST",
            p + "/documents",
            buyer,
            data={"kind": "commercial_invoice"},
            files={"file": ("invoice.pdf", b"%PDF-1.4\nSynthetic invoice\n%%EOF", "application/pdf")},
        )
        assert upload.status_code == 201, upload.text
        doc = upload.json()["id"]
        assert req("GET", p + "/documents/" + doc + "/download", buyer).status_code == 200
        assert req("GET", p + "/documents/" + doc + "/download", supplier).status_code == 404
        assert req("GET", p + "/documents/" + doc + "/download", outsider).status_code == 404
        assert (
            req("POST", p + "/documents/" + doc + "/share", buyer, json={"confirmed": True}).status_code
            == 200
        )
        assert req("GET", p + "/documents/" + doc + "/download", supplier).status_code == 200
        assert (
            req(
                "POST",
                p + "/documents/" + doc + "/review",
                buyer,
                json={"status": "reviewed", "note": "Self review"},
            ).status_code
            == 404
        )
        assert (
            req(
                "POST",
                p + "/documents/" + doc + "/review",
                supplier,
                json={"status": "reviewed", "note": "Synthetic review"},
            ).status_code
            == 200
        )
        assert req(
            "POST",
            p + "/documents",
            buyer,
            data={"kind": "packing_list"},
            files={"file": ("bad.exe", b"bad", "application/octet-stream")},
        ).status_code in (400, 415, 422)
        assert (
            req(
                "POST",
                p + "/costs",
                buyer,
                json={"kind": "freight", "amount": "25", "currency": "USD", "basis": "estimated"},
            ).status_code
            == 201
        )
        issue = req(
            "POST",
            p + "/issues",
            buyer,
            json={
                "kind": "delay",
                "description": "Private delay",
                "due_date": "2020-01-01",
                "assignee_id": b["user"]["id"],
            },
        )
        assert issue.status_code == 201, issue.text
        iid = issue.json()["id"]
        assert (
            req(
                "POST",
                p + "/issues",
                buyer,
                json={"kind": "delay", "description": "Invalid assignment", "assignee_id": s["user"]["id"]},
            ).status_code
            == 422
        )
        theirs = req("GET", p, supplier).json()
        assert theirs["issues"] == [] and theirs["costs"] == []
        assert (
            req(
                "PATCH", p + "/issues/" + iid, supplier, json={"status": "resolved", "resolution": "No"}
            ).status_code
            == 404
        )
        assert req("PATCH", p + "/issues/" + iid, buyer, json={"status": "resolved"}).status_code == 422
        assert (
            req(
                "PATCH",
                p + "/issues/" + iid,
                buyer,
                json={"status": "resolved", "resolution": "Resolved locally"},
            ).status_code
            == 200
        )
        assert req("GET", p + "/assistant", outsider).status_code == 404
        assert req("GET", p + "/assistant", buyer).json()["citations"]
        from app.services.ask_dispatch import run_next_job

        conversation = client.post(
            "/api/ask/conversations",
            headers=buyer,
            json={"title": "Synthetic shipment summary", "default_depth": "quick"},
        )
        assert conversation.status_code == 201, conversation.text
        cid = conversation.json()["id"]
        question = client.post(
            f"/api/ask/conversations/{cid}/messages",
            headers={**buyer, "Idempotency-Key": str(uuid4())},
            json={
                "content": "Summarize this recorded shipment",
                "depth": "quick",
                "mode": "auto",
                "extra_params": {"trade_shipment_id": sid, "policy_mode": "local_only"},
                "budget": {"max_time_seconds": 5, "max_llm_tokens": 0, "max_fetch_urls": 0},
            },
        )
        assert question.status_code == 201, question.text
        assert run_next_job(UUID(question.json()["job"]["id"]))
        messages = client.get(f"/api/ask/conversations/{cid}/messages", headers=buyer).json()
        answer = next(m for m in messages if m["role"] == "assistant")
        assert "Recorded shipment operations" in answer["content"]
        assert any(c["source_type"] == "trade_shipment" for c in answer["citations_json"])
        assert client.get(f"/api/ask/conversations/{cid}/messages", headers=outsider).status_code == 404
        csv = req("GET", "/report", buyer)
        assert (
            csv.status_code == 200
            and "Synthetic basmati rice" in csv.text
            and "estimated freight" in csv.text
        )
        assert req("GET", "/report", outsider).text.count("\n") == 1
        assert req("GET", "/report?start=2025-01-01&end=2020-01-01", buyer).status_code == 422
        assert req("PUT", "/notification-preference", buyer, json={"enabled": False}).status_code == 200
        run_trade_overdue_tick()
        run_trade_overdue_tick()
        db = get_admin_session()
        count = (
            db.query(Notification)
            .filter_by(organization_id=UUID(s["org"]["id"]), kind="shipment_overdue")
            .count()
        )
        assert count == 2
        assert (
            db.query(Notification)
            .filter_by(organization_id=UUID(b["org"]["id"]), kind="shipment_overdue")
            .count()
            == 0
        )
        db.close()
        db = SessionLocal()
        set_rls_context(db, user_id=o["user"]["id"], org_id=o["org"]["id"], role="buyer")
        assert db.query(Shipment).filter_by(id=UUID(sid)).first() is None
        assert db.query(TradeDocument).filter_by(id=UUID(doc)).first() is None
        assert db.query(ShipmentIssue).filter_by(id=UUID(iid)).first() is None
        assert authorized_ask_summary(db, UUID(o["org"]["id"]), UUID(o["user"]["id"]), sid) is None
        db.close()
