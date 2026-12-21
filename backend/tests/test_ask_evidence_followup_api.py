"""Synthetic evidence reuse across a private conversation on the local test DB."""

import secrets
import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import ResearchJob
from app.services import ask_dispatch
from app.trade_ai.ask import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem


def test_contact_followup_reuses_only_owned_conversation_evidence(monkeypatch):
    settings = get_settings()
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    home, contact = "https://rice.example/about", "https://rice.example/contact"
    second_home = "https://second-rice.example/about"
    calls = []

    def search(self, request):
        calls.append("search")
        results = [SearchResultItem(title="Synthetic Rice Buyer", url=home, source_provider="fixture")]
        if "more" in request.query.lower():
            results.append(SearchResultItem(title="Synthetic Second Rice Buyer", url=second_home,
                                            source_provider="fixture"))
        return SearchResponse(query=request.query, provider_used="fixture", results=results)

    def fetch(self, request):
        calls.append("fetch")
        pages = []
        for url in request.urls:
            if url == home:
                pages.append(FetchUrlResult(url=home, ok=True,
                    content="Synthetic Rice Buyer\nUAE basmati rice importer from India",
                    metadata={"title": "Synthetic Rice Buyer", "published_at": "2026-01-01"}, links=[contact]))
            elif url == contact:
                pages.append(FetchUrlResult(url=contact, ok=True,
                    content="Sales: sales@rice.example\nPhone: +971 50 123 4567"))
            elif url == second_home:
                pages.append(FetchUrlResult(url=second_home, ok=True,
                    content="Synthetic Second Rice Buyer\nUAE basmati rice importer from India\nSales: sales@second-rice.example",
                    metadata={"title": "Synthetic Second Rice Buyer"}))
        return FetchResponse(results=pages)

    monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search", search)
    monkeypatch.setattr("app.trade_ai.ask.providers.FetchProvider.fetch_batch", fetch)
    runtime = getattr(app.state, "security_runtime", None)
    if runtime:
        runtime.rate_limiter.reset()

    with TestClient(app) as client:
        def register():
            tag = secrets.token_hex(5)
            response = client.post("/api/v1/auth/register", json={
                "email": f"evidence_{tag}@agrotest.example", "password": "StrongPassword#2026",
                "full_name": "Synthetic Tester", "org_name": f"Evidence Test {tag}",
                "org_type": "buyer", "country_code": "AE"})
            assert response.status_code == 201, response.text
            token = response.json()["access_token"]
            return {"Authorization": f"Bearer {token}"}, decode_jwt_token(token, expected_type="access")

        headers, auth = register()
        other_headers, _ = register()
        org_id, user_id = uuid.UUID(auth["org_id"]), uuid.UUID(auth["sub"])
        created = client.post("/api/ask/conversations", headers=headers, json={"title": "Synthetic research"})
        assert created.status_code == 201, created.text
        conversation = created.json()["id"]

        def send(content, mode, extra):
            response = client.post(f"/api/ask/conversations/{conversation}/messages", headers=headers,
                json={"content": content, "mode": mode, "extra_params": extra})
            assert response.status_code == 201, response.text
            job_id, lease = uuid.UUID(response.json()["job"]["id"]), uuid.uuid4()
            with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
                job = db.get(ResearchJob, job_id)
                job.status, job.lease_token = "running", lease
                db.commit()
            monkeypatch.setattr(ask_dispatch, "claim_next_job", lambda: (job_id, org_id, user_id, auth["role"], lease))
            assert ask_dispatch.run_next_job()
            return job_id

        first = send("Find UAE buyers for Indian basmati rice", "research",
                     {"web_consent": True, "policy_mode": "auto_local_first"})
        assert calls
        first_result = client.get(f"/api/ask/jobs/{first}/results", headers=headers).json()
        assert first_result["discovered_companies"], first_result.get("answer_markdown")
        company_id = first_result["discovered_companies"][0]["id"]
        assert client.post(f"/api/ask/companies/{company_id}/shortlist", headers=other_headers).status_code == 404
        assert client.post(f"/api/ask/companies/{company_id}/shortlist", headers=headers).status_code == 200
        imported = client.post("/api/v1/outreach/import-from-ask", headers=headers,
            json={"job_id": str(first), "discovered_company_ids": [company_id]})
        assert imported.status_code == 200, imported.text
        prospect = imported.json()["prospects"][0]
        assert prospect["contact_email"] == "sales@rice.example"
        draft = client.post("/api/v1/outreach/drafts", headers=headers, json={
            "prospect_id": prospect["id"], "source_job_id": str(first), "subject": "Synthetic inquiry",
            "body": "Please share your current rice requirements for review."})
        assert draft.status_code == 201, draft.text
        assert draft.json()["status"] == "pending_approval"
        calls.clear()
        refined = send("Only UAE companies", "auto", {"policy_mode": "local_only"})
        refined_result = client.get(f"/api/ask/jobs/{refined}/results", headers=headers).json()
        assert calls == []
        assert [c["legal_name"] for c in refined_result["discovered_companies"]] == ["Synthetic Rice Buyer"]
        assert refined_result["search_requirements"]["country"] == "AE"
        compared = send("Compare the first three", "auto", {"policy_mode": "local_only"})
        compared_result = client.get(f"/api/ask/jobs/{compared}/results", headers=headers).json()
        assert calls == []
        assert [c["legal_name"] for c in compared_result["discovered_companies"]] == ["Synthetic Rice Buyer"]
        followup = send("What are their phone numbers?", "auto", {"policy_mode": "local_only"})
        assert calls == []
        result = client.get(f"/api/ask/jobs/{followup}/results", headers=headers)
        assert result.status_code == 200, result.text
        assert "+971501234567" in result.json()["answer_markdown"]
        assert contact in result.json()["answer_markdown"]
        calls.clear()
        more = send("Find 5 more without duplicates", "research",
                    {"web_consent": True, "policy_mode": "auto_local_first"})
        more_result = client.get(f"/api/ask/jobs/{more}/results", headers=headers).json()
        assert "search" in calls
        assert [c["legal_name"] for c in more_result["discovered_companies"]] == ["Synthetic Second Rice Buyer"]
        assert more_result["search_requirements"]["commodity"] == "basmati rice"
        assert client.get(f"/api/ask/jobs/{first}/results", headers=other_headers).status_code == 404
        assert client.get(f"/api/ask/jobs/{more}/results", headers=other_headers).status_code == 404
        assert client.post(f"/api/ask/conversations/{conversation}/messages", headers=other_headers,
            json={"content": "What are their phone numbers?"}).status_code == 404
