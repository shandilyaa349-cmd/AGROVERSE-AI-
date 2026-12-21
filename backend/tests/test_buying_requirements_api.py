"""Exercise private saved requirements with synthetic providers on an isolated test database."""
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import DatasetRow, ResearchJob
from app.services import ask_dispatch
from app.trade_ai.ask import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem


def test_requirement_shortlist_is_private_and_idempotent(monkeypatch):
    settings = get_settings()
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    source = "https://notices.example/rfq/123"
    today = datetime.now(UTC).date()
    content = (
        "Buyer: Synthetic Rice Buyer\nBuyer country: UAE\nBuyer website: https://notices.example\nCommodity: Basmati rice\n"
        f"Published date: {today - timedelta(days=1)}\nClosing date: {today + timedelta(days=10)}\n"
        "RFQ number: SYNTHETIC-123\nStatus: Open\nRequired quantity: 25 tonnes\n"
        "Delivery country: UAE\nProcurement: trade@buyer.example"
    )
    monkeypatch.setattr("app.trade_ai.ask.providers.SearchProvider.search", lambda self, req: SearchResponse(
        query=req.query, provider_used="fixture", results=[
            SearchResultItem(title="Synthetic RFQ", url=source, source_provider="fixture")]))
    monkeypatch.setattr("app.trade_ai.ask.providers.FetchProvider.fetch_batch", lambda self, req: FetchResponse(
        results=[FetchUrlResult(url=source, final_url=source, ok=True, content=content,
            metadata={"title": "Request for Quotation", "canonical_url": source})]))
    monkeypatch.setattr("app.services.tinyfish_research.start_tinyfish_research_job", lambda *a, **k: False)
    runtime = getattr(app.state, "security_runtime", None)
    if runtime:
        runtime.rate_limiter.reset()

    with TestClient(app) as client:
        def register():
            tag = secrets.token_hex(5)
            response = client.post("/api/v1/auth/register", json={
                "email": f"notice_{tag}@agrotest.example", "password": "StrongPassword#2026",
                "full_name": "Synthetic Tester", "org_name": f"Notice Test {tag}",
                "org_type": "buyer", "country_code": "AE"})
            assert response.status_code == 201, response.text
            token = response.json()["access_token"]
            return {"Authorization": f"Bearer {token}"}, decode_jwt_token(token, expected_type="access")

        headers, auth = register()
        other_headers, _ = register()
        org_id, user_id = uuid.UUID(auth["org_id"]), uuid.UUID(auth["sub"])
        invalid = client.post("/api/ask/jobs", headers=headers, json={
            "goal": "Find RFQs", "input_params": {"requirement_filters": {"buyer_country": "ZZ"}}})
        assert invalid.status_code == 422
        queued = client.post("/api/ask/jobs", headers=headers, json={
            "goal": "Find UAE buying requirements for basmati rice", "mode": "research",
            "input_params": {"commodity": "basmati rice", "country": "AE",
                "requirement_filters": {"buyer_country": "AE"},
                "extra_params": {"policy_mode": "auto_local_first", "web_consent": True}}})
        assert queued.status_code == 201, queued.text
        job_id, lease = uuid.UUID(queued.json()["id"]), uuid.uuid4()
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
            job = db.get(ResearchJob, job_id)
            job.status, job.lease_token = "running", lease
            db.commit()
        monkeypatch.setattr(ask_dispatch, "claim_next_job", lambda: (job_id, org_id, user_id, auth["role"], lease))
        assert ask_dispatch.run_next_job()
        result = client.get(f"/api/ask/jobs/{job_id}/results", headers=headers)
        assert result.status_code == 200, result.text
        item = result.json()["buying_requirements"][0]
        assert item["status"] == "active"
        endpoint = f"/api/ask/jobs/{job_id}/requirements/{item['id']}/shortlist"
        assert client.post(endpoint, headers=other_headers).status_code == 404
        first = client.post(endpoint, headers=headers)
        second = client.post(endpoint, headers=headers)
        assert first.status_code == second.status_code == 200, first.text
        assert first.json()["dataset_id"] == second.json()["dataset_id"]
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
            rows = db.query(DatasetRow).filter_by(dataset_id=uuid.UUID(first.json()["dataset_id"])).all()
            assert len(rows) == 1 and rows[0].row_data_json["source_url"] == source
