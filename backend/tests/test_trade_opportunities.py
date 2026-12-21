"""Synthetic market evidence, permissions and durable monitor regression tests."""
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.database import get_admin_session
from app.main import app
from app.models import TradeOpportunityMonitor
from app.services.trade_opportunities import WEIGHTS, ask_lane_evidence, compare
from app.services.trade_opportunity_monitor import fingerprint, run_trade_opportunity_tick
from app.trade_ai.ingestion import persist_aggregate_flows
from app.trade_ai.schemas import (
    AdapterMode,
    AggregateTradeFlow,
    DataCategory,
    DataSourceId,
    ProvenanceMetadata,
)


def row(country, year, value, **changes):
    return {"id": country + str(year), "hs_code": "100630", "hs_version": "H6", "reporter": country,
            "partner": "WLD", "flow": "import", "year": year, "month": None, "value_usd": value,
            "source": "Synthetic fixture", "source_id": "synthetic", "dataset_id": "test",
            "source_url": "https://example.org/test", "retrieved_at": "2025-01-01T00:00:00Z",
            "is_demo": True, **changes}


def test_comparison_requires_compatible_evidence():
    rows = [row("AE", 2024, 200), row("AE", 2023, 100), row("GB", 2024, 100), row("GB", 2023, 100),
            row("AE", 2024, 80, partner="IN"), row("US", 2024, 900, hs_version="H5")]
    args = dict(hs="100630", origin="IN", markets=["AE", "GB", "US"], weights=WEIGHTS, year=2024, now_year=2025)
    assert all(m["score"] is None for m in compare(rows, **args)["markets"])
    result = compare(rows, include_demo=True, **args)
    ae, gb, us = result["markets"]
    assert result["year"] == 2024 and result["cohort"]["hs_version"] == "H6"
    assert ae["factors"]["demand"] == 100 and ae["factors"]["growth"] == 100
    assert ae["factors"]["relationship"] == 100 and ae["score"] > gb["score"]
    assert us["score"] is None and us["observation"] is None
    assert "access" in ae["missing"]
    assert fingerprint(rows, "100630", "AE", 2024, True) == fingerprint(
        [{**r, "retrieved_at": "2026-01-01"} for r in rows], "100630", "AE", 2024, True)
    assert fingerprint(rows, "100630", "AE", 2024, False) is None
    assert compare([row("AE", 2024, 10, is_estimate=True)], include_demo=True, **args)["year"] is None


def test_public_preview_uses_one_period_and_preserves_provenance(monkeypatch):
    import httpx

    from app.services.trade_opportunities import refresh_comtrade

    calls = []
    captured = []

    class Database:
        def execute(self, *args):
            pass

    def get(url, *, params, **kwargs):
        calls.append(params)
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [{
            "period": "2024", "reporterCode": 784, "partnerCode": 0, "flowCode": "M",
            "cmdCode": "100630", "freqCode": "A", "classificationCode": "H6",
            "customsCode": "C00", "motCode": 0, "partner2Code": 0, "primaryValue": 200, "netWgt": 10,
        }]})

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr("app.trade_ai.ingestion.persist_aggregate_flows",
                        lambda db, flows, **kwargs: captured.extend(flows))
    assert refresh_comtrade(Database(), uuid.uuid4(), hs="100630", market="AE", year=2024) == 1
    assert calls[0]["period"] == "2024" and calls[0]["partnerCode"] == "0"
    assert captured[0].hs_version == "H6" and captured[0].partner_country == "WLD"
    assert not captured[0].export_allowed and captured[0].provenance.source_url.startswith("https://")


def register(client):
    tag = secrets.token_hex(5)
    response = client.post("/api/v1/auth/register", json={
        "email": f"trade-op-{tag}@example.com", "password": "StrongPassword#2026",
        "full_name": "Synthetic Tester", "org_name": "Synthetic " + tag, "org_type": "buyer",
        "country_code": "IN", "state_region": "Test", "city": "Test"})
    assert response.status_code == 201, response.text
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, uuid.UUID(me["org"]["id"]), uuid.UUID(me["user"]["id"])


def test_workspace_permissions_and_monitor(monkeypatch):
    with TestClient(app) as client:
        owner, org, user = register(client)
        outsider, _, _ = register(client)
        dataset = "synthetic-" + uuid.uuid4().hex
        # Other tests may have imported public aggregate observations. Keep this
        # scenario's comparison and monitor baseline scoped to its own fixture.
        from app.api.v1 import trade_opportunities as opportunities_api
        from app.services import trade_opportunities as opportunities
        from app.services import trade_opportunity_monitor as monitor_service

        load_rows = opportunities.load_rows

        def fixture_rows(*args, **kwargs):
            return [row for row in load_rows(*args, **kwargs) if row["dataset_id"] == dataset]

        monkeypatch.setattr(opportunities, "load_rows", fixture_rows)
        monkeypatch.setattr(monitor_service, "load_rows", fixture_rows)
        monkeypatch.setattr(opportunities_api, "load_rows", fixture_rows)
        provenance = ProvenanceMetadata(source_id=DataSourceId.UN_COMTRADE, source_name="Synthetic",
            source_url="https://example.org/test", dataset_id=dataset, license_name="Synthetic",
            terms_summary="Synthetic fixture", mode=AdapterMode.MANUAL_IMPORT,
            data_category=DataCategory.AGGREGATE_TRADE_FLOW, is_demo=True)
        flows = [AggregateTradeFlow(commodity_name="Synthetic rice", hs_code="100630", category="rice",
            reporter_country=market, partner_country="WLD", trade_flow="import", period_year=year,
            value_usd=value, hs_version="H6", provenance=provenance)
            for market, year, value in [("AE", 2024, 200), ("AE", 2023, 100), ("GB", 2024, 100), ("GB", 2023, 90)]]
        with get_admin_session() as db:
            persist_aggregate_flows(db, flows, organization_id=org)
            lane = {"hs": "100630", "origin": "IN", "market": "AE", "year": 2024, "include_demo": True}
            assert len(ask_lane_evidence(db, org, lane)) == 2
            assert ask_lane_evidence(db, uuid.uuid4(), lane) == []
            assert ask_lane_evidence(db, org, {**lane, "year": "2024"}) == []
            from app.trade_ai.ingestion import read_aggregate_flows

            assert all(f.provenance.dataset_id != dataset for f in read_aggregate_flows(db, hs_code="100630"))
        base = "/api/v1/trade-opportunities"
        scope = {"hs": "100630", "origin": "IN", "markets": ["AE", "GB"], "year": 2024, "include_demo": True}
        assert client.post(base + "/compare", json=scope).status_code == 401
        result = client.post(base + "/compare", json=scope, headers=owner)
        assert result.status_code == 200, result.text
        assert result.json()["markets"][0]["score"] is not None
        assessment = {"hs": "100630", "origin": "IN", "market": "AE", "constraint_level": "low",
                      "source_url": "https://example.org/synthetic-guidance", "note": "Synthetic review for tests.",
                      "reviewed_on": datetime.now(UTC).date().isoformat(), "reviewed": True}
        saved = client.put(base + "/access", json=assessment, headers=owner)
        assert saved.status_code == 200 and saved.json()["current"], saved.text
        assert client.get(base + "/access?hs=100630&origin=IN", headers=outsider).json()["assessments"] == {}
        rescored = client.post(base + "/compare", json=scope, headers=owner).json()
        assert rescored["markets"][0]["factors"]["access"] == 100
        assert client.put(base + "/access", json={**assessment, "reviewed": False}, headers=owner).status_code == 422
        assert client.delete(base + "/access?hs=100630&origin=IN&market=AE", headers=outsider).status_code == 404
        other = client.post(base + "/compare", json=scope, headers=outsider)
        assert other.status_code == 200 and other.json()["year"] is None
        assert client.post(base + "/compare", json={**scope, "markets": ["AE", "AE"]}, headers=owner).status_code == 422
        report = client.post(base + "/reports", json={"title": "Synthetic comparison", "scope": scope}, headers=owner)
        assert report.status_code == 201, report.text
        rid = report.json()["id"]
        assert client.get(base + "/reports/" + rid + "/export", headers=outsider).status_code == 404
        assert client.get(base + "/reports/" + rid + "/export?format=csv", headers=owner).status_code == 200
        assert client.get(base + "/reports/" + rid + "/export?format=pdf", headers=owner).content.startswith(b"%PDF")
        from app.models import ResearchJob
        from app.services.ask_store import execute_ask_job
        from app.trade_ai.ask.schemas import SearchResponse

        monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search",
                            lambda self, req: SearchResponse(query=req.query, provider_used="test", results=[]))
        monkeypatch.setattr("app.trade_ai.ask.ollama_client.OllamaChatClient.resolve_model", lambda *a, **k: None)
        launch = client.post("/api/ask/jobs", headers=owner, json={"mode": "research",
            "goal": "Summarize the selected rice trade lane", "input_params": {"local_evidence_only": True,
            "extra_params": {"market_workspace": True, "policy_mode": "local_only",
            "trade_opportunity_scope": {**lane, "year": 2024}}}})
        assert launch.status_code == 201, launch.text
        with get_admin_session() as db:
            job = db.get(ResearchJob, uuid.UUID(launch.json()["id"]))
            execute_ask_job(db, job=job, org_id=org, user_id=user, role="buyer")
            assert len(job.result_summary["market_observations"]) == 2
            assert "synthetic sample" in job.result_summary["answer_markdown"]
            from app.services.market_workspace import research_snapshot

            citations = research_snapshot(job)["citations"]
            assert any(c["url"] == "https://example.org/test" and c["retrieved_at"] for c in citations)
        monitor = client.post(base + "/monitors", json={"hs": "100630", "market": "AE", "year": 2024,
            "include_demo": True, "interval_hours": 24}, headers=owner)
        assert monitor.status_code == 201, monitor.text
        mid = monitor.json()["id"]
        assert client.patch(base + "/monitors/" + mid + "?status=paused", headers=outsider).status_code == 404
        assert client.post(base + "/monitors", json={"hs": "100630", "market": "AE", "year": 2024,
            "include_demo": True, "interval_hours": 24}, headers=owner).status_code == 409
        run_trade_opportunity_tick()
        with get_admin_session() as db:
            m = db.get(TradeOpportunityMonitor, uuid.UUID(mid))
            assert m.fingerprint and m.last_checked
            m.next_at = datetime.now(UTC) - timedelta(seconds=1)
            m.fingerprint = "0" * 64
            db.commit()
        run_trade_opportunity_tick()
        with get_admin_session() as db:
            m = db.get(TradeOpportunityMonitor, uuid.UUID(mid))
            assert m.fingerprint != "0" * 64
        assert client.delete(base + "/monitors/" + mid, headers=owner).status_code == 204

