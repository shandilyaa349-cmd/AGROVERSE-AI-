"""Indian basmati/UAE workflow using synthetic source fixtures and no external services."""
import secrets
import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import DatasetRow, ResearchJob
from app.services import ask_dispatch
from app.trade_ai.ask import (
    ASKOrchestrator,
    ASKRunRequest,
    FetchResponse,
    FetchUrlResult,
    SearchResponse,
    SearchResultItem,
)


def test_basmati_approved_research_to_reviewed_draft(monkeypatch):
    # Exercise the fetch path with fixtures even when the local environment
    # disables public retrieval. All retrieval providers below are mocked.
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    monkeypatch.setattr("app.services.tinyfish_research.start_tinyfish_research_job", lambda *a, **k: False)
    source = "https://basmati-buyer.example/contact"
    monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search", lambda self, req: SearchResponse(
        query=req.query, provider_used="synthetic_fixture", results=[
            SearchResultItem(title="Synthetic Basmati Imports", url=source, source_provider="fixture",
                             domain="basmati-buyer.example")]))
    monkeypatch.setattr("app.trade_ai.ask.providers.FetchProvider.fetch_batch", lambda self, req: FetchResponse(
        results=[FetchUrlResult(url=source, final_url=source, ok=True,
            content="Synthetic Basmati Imports\nUAE basmati rice importer\nProcurement: trade@basmati-buyer.example",
            metadata={"title": "Synthetic Basmati Imports | Contact"})]))
    monkeypatch.setattr("app.services.ask_store.browser_research_fetch", lambda *a, **k: [])
    monkeypatch.setattr("dns.resolver.resolve", lambda *a, **k: [])
    monkeypatch.setattr("app.api.v1.outreach.get_email_adapter", lambda: (_ for _ in ()).throw(AssertionError("No sending")))
    runtime = getattr(app.state, "security_runtime", None)
    if runtime:
        runtime.rate_limiter.reset()
    with TestClient(app) as client:
        tag = secrets.token_hex(5)
        registered = client.post("/api/v1/auth/register", json={
            "email": f"agent_{tag}@agrotest.example", "password": "StrongPassword#2026",
            "full_name": "Synthetic Agent Tester", "org_name": f"Agent Test {tag}",
            "org_type": "buyer", "country_code": "IN"})
        assert registered.status_code == 201, registered.text
        token = registered.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        auth = decode_jwt_token(token, expected_type="access")
        org_id, user_id = uuid.UUID(auth["org_id"]), uuid.UUID(auth["sub"])
        queued = client.post("/api/ask/jobs", headers=headers, json={
            "goal": "Find UAE buyers of Indian basmati rice with public business emails, phone numbers and source links.",
            "mode": "research",
            "input_params": {"commodity": "basmati rice", "country": "AE", "origin_country": "IN",
                "extra_params": {"policy_mode": "auto_local_first", "web_consent": True,
                                 "routing": {"profile": "auto", "allow_fallback": False, "data_class": "private",
                                             "destinations": []}}},
        })
        assert queued.status_code == 201, queued.text
        job_id, lease = uuid.UUID(queued.json()["id"]), uuid.uuid4()
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
            job = db.get(ResearchJob, job_id)
            job.status, job.lease_token = "running", lease
            db.commit()
        monkeypatch.setattr(ask_dispatch, "claim_next_job", lambda: (job_id, org_id, user_id, auth["role"], lease))
        assert ask_dispatch.run_next_job()
        results = client.get(f"/api/ask/jobs/{job_id}/results", headers=headers)
        assert results.status_code == 200, results.text
        companies = results.json()["discovered_companies"]
        assert companies, results.text
        assert companies[0]["buyer_activity_status"] == "unknown"
        assert companies[0]["contacts"][0]["source_url"] == source
        company_id = companies[0]["id"]
        saved = client.post(f"/api/ask/companies/{company_id}/shortlist", headers=headers)
        assert saved.status_code == 200, saved.text
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
            row = db.query(DatasetRow).filter_by(dataset_id=uuid.UUID(saved.json()["dataset_id"])).one()
            assert row.row_data_json["public_email"] == "trade@basmati-buyer.example"
            assert any(source["url"] == "https://basmati-buyer.example/contact"
                       for source in row.row_data_json["sources"])
        imported = client.post("/api/v1/outreach/import-from-ask", headers=headers, json={
            "job_id": str(job_id), "discovered_company_ids": [company_id]})
        assert imported.status_code == 200, imported.text
        prospects = imported.json()["prospects"]
        assert prospects
        draft = client.post("/api/v1/outreach/drafts", headers=headers, json={
            "prospect_id": prospects[0]["id"], "subject": "Basmati sourcing inquiry",
            "body": "Please share your current basmati rice requirements and delivery terms."})
        assert draft.status_code == 201, draft.text
        pending = client.get("/api/v1/agent-approvals?status=pending", headers=headers).json()
        proposal = next(item for item in pending if item["target_id"] == draft.json()["id"])
        decision = client.post(f"/api/v1/agent-approvals/{proposal['id']}/decision", headers=headers, json={
            "decision": "rejected", "content_hash": proposal["content_hash"], "confirmed": True})
        assert decision.status_code == 200, decision.text


def test_public_web_disabled_skips_fetch(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", False)
    monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search", lambda self, req: SearchResponse(
        query=req.query, provider_used="synthetic_fixture", results=[
            SearchResultItem(title="Synthetic buyer", url="https://buyer.example/contact", source_provider="fixture")]))
    monkeypatch.setattr("app.trade_ai.ask.providers.FetchProvider.fetch_batch",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Fetch must remain disabled")))
    monkeypatch.setattr("app.trade_ai.ask.ollama_client.OllamaChatClient.resolve_model", lambda *a, **k: None)
    result = ASKOrchestrator().run(ASKRunRequest(
        goal="Find Indian basmati rice buyers in UAE", mode="research", urls=["https://buyer.example/contact"]))
    assert not result.fetch_results
    assert not result.discovered_companies
    assert "Public web retrieval is disabled by configuration." in result.limitations
