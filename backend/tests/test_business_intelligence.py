"""Synthetic BI calculations, permissions, exports and durable schedule recovery."""
import io
import secrets
import statistics
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models.business_intelligence import BIArtifact
from app.models.intelligence import ResearchJob
from app.models.logistics import Shipment, ShipmentIssue
from app.models.marketplace import Company
from app.models.organization import Membership
from app.models.trade import RFQ, OrderRecord, Quote
from app.services.ask_dispatch import run_next_job
from app.services.bi_scheduler import run_bi_tick
from app.services.business_intelligence import Filters, dashboard


def register(client, role):
    tag = secrets.token_hex(8)
    res = client.post("/api/v1/auth/register", json={"email": f"bi_{tag}@agrotest.example",
        "password": "SyntheticTest#2026", "full_name": "Synthetic Tester", "org_name": "Synthetic " + tag,
        "org_type": role, "country_code": "IN" if role == "supplier" else "AE"})
    assert res.status_code == 201, res.text
    body = res.json()
    return ({"Authorization": "Bearer " + body["access_token"]}, uuid.UUID(body["org"]["id"]),
            uuid.UUID(body["user"]["id"]), uuid.UUID(body["company"]["id"]))


def test_external_trade_redistribution():
    from app.api.v1.business_intelligence import exportable_data, report_sources

    data = {"generated_at": "2026-01-01T00:00:00Z", "external_trade": [
        {"source": "Public fixture", "source_url": "https://example.invalid/public", "retrieved_at": "2026-01-01",
         "export_allowed": True},
        {"source": "Restricted fixture", "source_url": "https://example.invalid/restricted", "export_allowed": False},
        {"source": "Unknown permission"}]}
    filtered = exportable_data(data)
    assert len(filtered["external_trade"]) == 1
    assert filtered["restricted_trade_count"] == 2
    assert [s["title"] for s in report_sources(filtered)] == ["Authorized workspace metrics", "Public fixture"]


def test_bi_workflow():
    with TestClient(app) as client:
        buyer, org, user, _ = register(client, "buyer")
        supplier, supplier_org, supplier_user, supplier_company = register(client, "supplier")
        outsider, outside_org, outside_user, _ = register(client, "buyer")
        base = "/api/v1/business-intelligence"
        assert client.get(base).status_code == 401
        rfq = client.post("/api/v1/rfqs", headers=buyer, json={"confirmed": True, "title": "Synthetic basmati",
            "category_slug": "rice", "hs_code": "100630", "quantity": 10, "unit": "mt",
            "origin_country_preference": "IN", "destination_country": "AE"})
        assert rfq.status_code == 201, rfq.text
        rfq_id = uuid.UUID(rfq.json()["id"])
        now = datetime.now(UTC)
        with get_admin_session() as db:
            quote = Quote(rfq_id=rfq_id, supplier_org_id=supplier_org, supplier_user_id=supplier_user,
                supplier_company_id=supplier_company, unit_price=Decimal("250"), currency="USD",
                quantity_offered=10, unit="mt", status="accepted", created_at=now + timedelta(seconds=1))
            db.add(quote)
            db.flush()
            order = OrderRecord(order_number="SYN-" + secrets.token_hex(8), rfq_id=rfq_id, quote_id=quote.id,
                buyer_org_id=org, supplier_org_id=supplier_org, product_title="Synthetic basmati",
                category_slug="rice", quantity=10, unit="mt", agreed_unit_price=250, agreed_total=2500,
                currency="USD", status="delivered")
            db.add(order)
            db.flush()
            shipment = Shipment(order_id=order.id, buyer_org_id=org, supplier_org_id=supplier_org,
                commodity="Synthetic basmati", quantity=10, unit="mt", origin="IN", destination="AE",
                transport_mode="sea", incoterm="FOB", estimated_arrival=now.date(),
                actual_arrival=now.date(), status="delivered", created_by=user)
            db.add(shipment)
            db.flush()
            db.add(ShipmentIssue(shipment_id=shipment.id, owner_org_id=org, kind="quantity",
                                 description="Synthetic discrepancy", status="open"))
            db.add(OrderRecord(order_number="SYN-" + secrets.token_hex(8), buyer_org_id=org,
                supplier_org_id=supplier_org, product_title="Synthetic canceled", category_slug="rice",
                quantity=100, unit="mt", agreed_unit_price=1, agreed_total=100, currency="INR",
                status="cancelled"))
            db.add(OrderRecord(order_number="SYN-" + secrets.token_hex(8), buyer_org_id=org,
                supplier_org_id=supplier_org, product_title="Synthetic demo", category_slug="rice",
                quantity=100, unit="mt", agreed_unit_price=1, agreed_total=100, currency="INR",
                is_demo=True))
            db.commit()
        result = client.get(base + "?commodity=rice", headers=buyer)
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["metrics"]["rfqs"] == 1
        assert data["metrics"]["orders"] == 1
        assert data["metrics"]["conversion_pct"] == 100
        assert data["metrics"]["on_time_pct"] == 100
        assert data["financial"]["order_values"][0]["currency"] == "USD"
        assert Decimal(data["financial"]["order_values"][0]["amount"]) == 2500
        assert data["volume"][0]["unit"] == "mt"
        assert any(a["rule"] == "Unresolved quantity discrepancy" for a in data["alerts"])
        assert client.get(base + "?commodity=rice", headers=outsider).json()["metrics"]["orders"] == 0
        assert client.get(base + "?commodity=rice", headers=supplier).json()["metrics"]["orders"] == 1
        assert client.get(base + "?include_demo=true", headers=buyer).json()["metrics"]["orders"] == 2
        assert client.get(base + "?start=2020-01-01&end=2025-01-01", headers=buyer).status_code == 422
        profiles = client.get(base + "/suppliers", headers=buyer)
        assert profiles.status_code == 200, profiles.text
        assert profiles.json()["items"][0]["delivery_observations"] == 1
        # Pending company profiles remain hidden by the marketplace RLS policy.
        assert profiles.json()["items"][0]["verification_status"] is None
        with get_admin_session() as db:
            db.query(Company).filter_by(organization_id=supplier_org).update({"moderation_status": "approved"})
            db.commit()
        assert client.get(base + "/suppliers", headers=buyer).json()["items"][0]["verification_status"] == "unverified"
        assert client.get(base + "/records/orders", headers=buyer).json()["total"] == 2
        assert client.get(base + "/records/orders", headers=outsider).json()["total"] == 0
        for fmt in ("csv", "pdf"):
            export = client.get(base + "/export?format=" + fmt, headers=buyer)
            assert export.status_code == 200
            assert "no-store" in export.headers["cache-control"]
            if fmt == "pdf":
                assert len(PdfReader(io.BytesIO(export.content)).pages) > 0
            else:
                assert "response_observations" in export.text
        view = client.post(base + "/views", headers=buyer, json={"name": "Rice view", "filters": data["filters"],
                                                               "widgets": ["overview", "suppliers"]})
        assert view.status_code == 201, view.text
        assert client.get(base + "/views", headers=outsider).json() == []
        assert client.delete(base + "/views/" + view.json()["id"], headers=outsider).status_code == 404
        key = data["alerts"][0]["key"]
        for _ in range(2):
            assert client.post(base + "/alerts/ack", headers=buyer, json={"key": key, "filters": data["filters"]}).status_code == 204
        assert next(a for a in client.get(base + "?commodity=rice", headers=buyer).json()["alerts"] if a["key"] == key)["acknowledged"]
        schedule = client.post(base + "/schedules", headers=buyer, json={"name": "Weekly rice", "insight": "suppliers",
            "filters": data["filters"], "window_days": 7})
        assert schedule.status_code == 201, schedule.text
        sid = uuid.UUID(schedule.json()["id"])
        with get_admin_session() as db:
            db.get(BIArtifact, sid).next_at = now - timedelta(seconds=1)
            db.commit()
        assert run_bi_tick() == 1
        assert run_bi_tick() == 0
        with get_admin_session() as db:
            run = db.query(BIArtifact).filter_by(organization_id=org, kind="run").one()
            job_id = uuid.UUID(run.data["job_id"])
            # Simulate a worker that stopped after claiming the summary.
            job = db.get(ResearchJob, job_id)
            job.status, job.execution_attempts = "running", 1
            job.lease_token = uuid.uuid4()
            job.lease_expires_at = now - timedelta(minutes=1)
            db.commit()
        assert run_next_job(job_id)
        with get_admin_session() as db:
            assert db.get(ResearchJob, job_id).execution_attempts == 2
        runs = client.get(base + "/schedules", headers=buyer).json()
        assert len([r for r in runs if r["kind"] == "run"]) == 1
        assert next(r for r in runs if r["kind"] == "run")["status"] == "completed"
        second = client.post(base + "/schedules", headers=buyer, json={"name": "Cancellation test"})
        assert second.status_code == 201
        with get_admin_session() as db:
            db.get(BIArtifact, uuid.UUID(second.json()["id"])).next_at = now - timedelta(seconds=1)
            db.commit()
        assert run_bi_tick() == 1
        with get_admin_session() as db:
            run = db.query(BIArtifact).filter_by(organization_id=org, kind="run").filter(
                BIArtifact.status == "active").one()
            run_id, job_id = str(run.id), uuid.UUID(run.data["job_id"])
        assert client.post(base + "/runs/" + run_id + "/cancel", headers=buyer).status_code == 200
        assert not run_next_job(job_id)
        assert client.post(base + "/runs/" + run_id + "/retry", headers=buyer).status_code == 200
        assert run_next_job(job_id)
        assert client.get(base + "/schedules", headers=outsider).json() == []
        report = client.post(base + "/reports", headers=buyer, json={"title": "Synthetic BI report", "filters": data["filters"]})
        assert report.status_code == 201, report.text
        assert client.get("/api/v1/research-reports/" + report.json()["id"], headers=outsider).status_code == 404
        with SessionLocal() as db:
            set_rls_context(db, user_id=outside_user, org_id=outside_org, role="buyer")
            assert db.query(BIArtifact).filter_by(organization_id=org).count() == 0
        with get_admin_session() as db:
            db.query(Membership).filter_by(user_id=user, organization_id=org).update({"workspace_role": "finance_viewer"})
            db.commit()
        limited = client.get(base, headers=buyer)
        assert limited.status_code == 200
        assert limited.json()["metrics"]["document_observations"] is None
        assert client.post(base + "/schedules", headers=buyer, json={"name": "Denied"}).status_code == 403


def test_bi_synthetic_latency():
    with TestClient(app) as client:
        _, org, user, _ = register(client, "buyer")
        _, supplier, _, _ = register(client, "supplier")
        with get_admin_session() as db:
            db.add_all([RFQ(buyer_org_id=org, buyer_user_id=user, title=f"Synthetic {i}",
                category_slug="rice", quantity=10, unit="mt", destination_country="AE", is_demo=True)
                for i in range(500)])
            db.add_all([OrderRecord(order_number="BENCH-" + uuid.uuid4().hex, buyer_org_id=org,
                supplier_org_id=supplier, product_title="Synthetic rice", category_slug="rice",
                quantity=10, unit="mt", agreed_unit_price=2, agreed_total=20, currency="USD", is_demo=True)
                for _ in range(500)])
            db.commit()
        with SessionLocal() as db:
            set_rls_context(db, user_id=user, org_id=org, role="buyer")
            member = db.query(Membership).filter_by(user_id=user, organization_id=org).one()
            samples = []
            for _ in range(10):
                start = time.perf_counter()
                result = dashboard(db, org, user, member, Filters(commodity="rice", include_demo=True))
                samples.append((time.perf_counter() - start) * 1000)
            assert result["metrics"]["rfqs"] == 500 and result["metrics"]["orders"] == 500
            samples.sort()
            print(f"BI_BENCH 500 RFQs/500 orders, 10 warm runs, p50={statistics.median(samples):.1f}ms "
                  f"p95_nearest_rank={samples[9]:.1f}ms")


def test_bi_ask_handoff(monkeypatch):
    from app.services.ask_store import ASKOrchestrator

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    original = ASKOrchestrator.run
    contexts = []

    def local_run(self, request, **kwargs):
        contexts.append(request.conversation_context)
        return original(self, request.model_copy(update={"local_evidence_only": True}), **kwargs)

    monkeypatch.setattr(ASKOrchestrator, "run", local_run)
    with TestClient(app) as client:
        buyer, _, _, _ = register(client, "buyer")
        conv = client.post("/api/ask/conversations", headers=buyer, json={"title": "Synthetic BI"}).json()
        url = "/api/ask/conversations/" + conv["id"] + "/messages"
        assert client.post(url, headers=buyer, json={"content": "Summarize", "extra_params": {
            "bi_filters": {"start": "invalid"}}}).status_code == 422
        response = client.post(url, headers=buyer, json={"content": "Summarize procurement metrics",
            "extra_params": {"bi_filters": {"commodity": "rice"}}})
        assert response.status_code == 201, response.text
        assert run_next_job(uuid.UUID(response.json()["job"]["id"]))
        assert contexts and "Authorized workspace metric snapshot" in contexts[-1]
        messages = client.get(url, headers=buyer).json()
        assert any(c.get("source_type") == "workspace_metrics" for m in messages for c in m["citations_json"])
