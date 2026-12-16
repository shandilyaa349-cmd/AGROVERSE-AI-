"""Local-only market workspace contracts with synthetic, explicitly marked fixtures."""

import secrets
import uuid
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from app.core.database import get_admin_session
from app.main import app
from app.models import ResearchJob
from app.services.ask_store import execute_ask_job
from app.services.market_workspace import fetch_public_preview, research_sources, safe_source_url
from app.trade_ai.ask.providers import LocalRegistryProvider, RegistryProvider
from app.trade_ai.ingestion import persist_aggregate_flows
from app.trade_ai.schemas import (
    AdapterMode,
    AggregateTradeFlow,
    DataCategory,
    DataSourceId,
    ProvenanceMetadata,
)

SCOPE = {"commodity": "basmati", "hs": "100630", "origin": "IN", "destination": "AE", "include_demo": False}


def test_market_workspace_lifecycle(monkeypatch):
    security = getattr(app.state, "security_runtime", None)
    if security:
        security.rate_limiter.reset()
        security.turnstile.clear_replay_cache()
    with TestClient(app) as client:
        def register():
            tag = secrets.token_hex(5)
            r = client.post("/api/v1/auth/register", json={
                "email": f"market-{tag}@example.com", "password": "StrongPassword#2026",
                "full_name": "Market Tester", "org_name": "Market " + tag,
                "org_type": "buyer", "country_code": "IN", "state_region": "Test", "city": "Test",
            })
            assert r.status_code == 201, r.text
            token = r.json()["access_token"]
            headers = {"Authorization": "Bearer " + token}
            me = client.get("/api/v1/auth/me", headers=headers).json()
            return headers, uuid.UUID(me["org"]["id"]), uuid.UUID(me["user"]["id"])

        owner, org, user = register()
        outsider, _, _ = register()
        base = "/api/v1/market-workspace"
        assert client.get(base).status_code == 401
        fixture_source = "Synthetic test " + uuid.uuid4().hex
        flow = AggregateTradeFlow(
            commodity_name="Synthetic milled rice", hs_code="100630", category="rice",
            reporter_country="IN", partner_country="AE", trade_flow="export", period_year=2023,
            quantity=10, quantity_unit="MT", value_usd=100,
            provenance=ProvenanceMetadata(source_id=DataSourceId.UN_COMTRADE, source_name=fixture_source,
                source_url="https://example.org/test", dataset_id="test", license_name="Test only",
                terms_summary="Synthetic fixture", mode=AdapterMode.MANUAL_IMPORT,
                data_category=DataCategory.AGGREGATE_TRADE_FLOW, is_demo=True),
        )
        with get_admin_session() as db:
            persist_aggregate_flows(db, [flow])
        # Public observations from other tests may exist; identify this fixture explicitly.
        assert all(row["source"] != fixture_source for row in client.get(base, params=SCOPE, headers=owner).json()["rows"])
        data = client.get(base, params={**SCOPE, "include_demo": True}, headers=owner).json()
        synthetic = next(row for row in data["rows"] if row["source"] == fixture_source)
        assert synthetic["is_demo"]
        assert len(data["compliance"]) >= 4
        assert all(c["url"].startswith("https://") and c["checked_at"] for c in data["compliance"])
        assert client.get(base, params={**SCOPE, "origin": "US", "include_demo": True}, headers=owner).json()["rows"] == []
        assert client.get(base, params={**SCOPE, "hs": "999999", "include_demo": True}, headers=owner).status_code == 422
        assert client.get(base, params={"hs": "abc"}, headers=owner).status_code == 422
        assert client.get(base, params={**SCOPE, "hs": "1001"}, headers=owner).status_code == 422
        assert client.get(base, params={**SCOPE, "commodity": "category_grains"}, headers=owner).status_code == 422

        preview_id = str(uuid.uuid4())

        def preview(**kwargs):
            return [{**synthetic, "id": preview_id, "is_demo": False, "year": kwargs["year"]}]

        monkeypatch.setattr("app.api.v1.market_workspace.fetch_public_preview", preview)
        p = client.post(base + "/preview", headers=owner, json={"scope": SCOPE, "year": 2024})
        assert p.status_code == 200 and p.json()["count"] == 1, p.text
        assert client.post(base + "/preview", headers=owner, json={"scope": SCOPE, "year": 2024}).json()["status"] == "cached"
        owner_rows = client.get(base, params=SCOPE, headers=owner).json()["rows"]
        assert preview_id in {row["id"] for row in owner_rows}
        outsider_rows = client.get(base, params=SCOPE, headers=outsider).json()["rows"]
        assert preview_id not in {row["id"] for row in outsider_rows}

        def failed_preview(**kwargs):
            raise httpx.ConnectError("offline")

        monkeypatch.setattr("app.api.v1.market_workspace.fetch_public_preview", failed_preview)
        assert client.post(base + "/preview", headers=owner, json={"scope": SCOPE, "year": 2022}).status_code == 502
        assert client.post(base + "/preview", headers=owner, json={
            "scope": {**SCOPE, "origin": "ZZ"}, "year": 2022}).status_code == 422

        launch = client.post("/api/ask/jobs", headers=owner, json={
            "mode": "research", "goal": "Research Indian basmati rice exports to UAE",
            "input_params": {"extra_params": {"policy_mode": "local_only"}},
        })
        assert launch.status_code == 201, launch.text
        jid = launch.json()["id"]
        payload = {"kind": "report", "title": "Basmati corridor report", "scope": SCOPE, "job_id": jid}
        assert client.post(base + "/entries", headers=owner, json=payload).status_code == 409
        assert client.post(base + "/entries", headers=outsider, json=payload).status_code == 404
        with get_admin_session() as db:
            job = db.get(ResearchJob, uuid.UUID(jid))
            job.status = "failed"
            job.error_message = "Synthetic provider failure"
            db.commit()
        assert client.get("/api/ask/jobs/" + jid, headers=owner).json()["status"] == "failed"
        retry = client.post("/api/ask/jobs/" + jid + "/retry", headers=owner)
        assert retry.status_code == 200 and retry.json()["status"] == "queued", retry.text
        assert client.post("/api/ask/jobs/" + jid + "/retry", headers=owner).status_code == 409
        # Run the existing ASK worker with network search and model calls stubbed.
        from app.trade_ai.ask.schemas import SearchResponse

        monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search",
                            lambda self, req: SearchResponse(query=req.query, provider_used="test", results=[]))
        monkeypatch.setattr("app.trade_ai.ask.ollama_client.OllamaChatClient.resolve_model", lambda *a, **k: None)
        with get_admin_session() as db:
            job = db.get(ResearchJob, uuid.UUID(jid))
            execute_ask_job(db, job=job, org_id=org, user_id=user, role="buyer")
        result = client.get("/api/ask/jobs/" + jid + "/results", headers=owner)
        assert result.status_code == 200 and result.json()["job"]["status"] in {"completed", "partial"}, result.text
        saved = client.post(base + "/entries", headers=owner, json=payload)
        assert saved.status_code == 201, saved.text
        eid = saved.json()["id"]
        library = client.get(base + "/entries", headers=owner).json()
        assert next(e for e in library if e["id"] == eid)["data"]["research"]["job_id"] == jid
        assert client.get(base + "/entries", headers=outsider).json() == []
        assert client.get(base + "/entries/" + eid + "/export", headers=outsider).status_code == 404
        assert client.get(base + "/research/" + jid, headers=outsider).status_code == 404
        assert client.delete(base + "/entries/" + eid, headers=outsider).status_code == 404
        pdf = client.get(base + "/entries/" + eid + "/export?format=pdf", headers=owner)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        csv = client.get(base + "/entries/" + eid + "/export?format=csv", headers=owner)
        # Demo and non-redistributable preview rows must not be exported.
        assert csv.status_code == 200 and fixture_source.encode() not in csv.content
        assert b"https://apeda.gov.in/Requirement_Export_Rice" in csv.content
        assert b"year" in csv.content and b"Limitation" in csv.content
        lane = client.post(base + "/entries", headers=owner, json={**payload, "kind": "lane", "job_id": None})
        assert lane.status_code == 201
        assert client.get(base + "/entries/" + lane.json()["id"] + "/export", headers=owner).status_code == 409
        assert client.delete(base + "/entries/" + eid, headers=owner).status_code == 204


def test_public_preview_rejects_mismatched_rows(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [
                {"cmdCode": "100630", "reporterCode": 699, "partnerCode": 784, "flowCode": "X", "period": str(datetime.now(UTC).year - 1),
                 "primaryValue": 100, "netWgt": 20},
                {"cmdCode": "100630", "reporterCode": 699, "partnerCode": 840, "flowCode": "X"},
            ]}

    monkeypatch.setattr("app.services.market_workspace.httpx.get", lambda *a, **kw: Response())
    rows = fetch_public_preview(hs="100630", origin="IN", destination="AE", year=datetime.now(UTC).year - 1)
    assert len(rows) == 1 and rows[0]["quantity"] == 20 and rows[0]["unit"] == "kg"


def test_research_sources_distinguishes_search_from_fetched():
    sources = research_sources({
        "fetch_results": [{"ok": True, "final_url": "https://example.org/page", "metadata": {"title": "Page"},
                           "retrieved_at": "2025-01-01T00:00:00Z"}],
        "search_results": [{"url": "https://example.org/page", "title": "Duplicate"},
                           {"url": "https://example.org/search", "title": "Search result"},
                           {"url": "javascript:alert(1)"}],
    })
    assert [source["source_type"] for source in sources] == ["fetched", "search_result"]
    assert sources[0]["title"] == "Page"
    assert safe_source_url("https://[invalid") is None


def test_market_registry_never_uses_remote_credentials(monkeypatch):
    def forbidden(**kwargs):
        raise AssertionError("Remote registry access must remain disabled")

    monkeypatch.setattr(RegistryProvider, "_credentialed_check", forbidden)
    result = LocalRegistryProvider().check_registry(
        registry_type="IEC", country_code="IN", company_name="Synthetic Company",
    )
    assert result.status == "restricted_manual"
