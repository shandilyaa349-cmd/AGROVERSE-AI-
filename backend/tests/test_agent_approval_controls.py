"""Synthetic, local-only tests for content-bound approvals and scheduled research."""
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import AgentApprovalRequest, DatasetRow, DiscoveredCompany, MonitorRule, ResearchJob
from app.services.agent_approvals import consume, decide, propose


@pytest.fixture
def client():
    runtime = getattr(app.state, "security_runtime", None)
    if runtime:
        runtime.rate_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client


def register(client):
    tag = secrets.token_hex(6)
    response = client.post("/api/v1/auth/register", json={
        "email": f"approval_{tag}@agrotest.example", "password": "StrongPassword#2026",
        "full_name": "Approval Tester", "org_name": f"Approval Org {tag}",
        "org_type": "buyer", "country_code": "IN",
    })
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, decode_jwt_token(token, expected_type="access")


def test_outreach_review_is_content_bound_and_never_sends(client, monkeypatch):
    monkeypatch.setenv("OUTREACH_DELIVERY_ENABLED", "false")
    get_settings.cache_clear()
    monkeypatch.setattr("app.api.v1.outreach.get_email_adapter", lambda: pytest.fail("No delivery permitted"))
    headers, _ = register(client)
    other, _ = register(client)
    prospect = client.post("/api/v1/outreach/prospects", headers=headers, json={
        "company_name": "Synthetic UAE Rice Buyer", "role": "buyer",
        "category_slug": "rice", "country": "AE", "contact_email": "procurement@example.com",
    })
    assert prospect.status_code == 201, prospect.text
    draft = client.post("/api/v1/outreach/drafts", headers=headers, json={
        "prospect_id": prospect.json()["id"], "subject": "Basmati inquiry",
        "body": "Please share your current basmati rice requirements.",
    })
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    queue = client.get("/api/v1/agent-approvals?status=pending", headers=headers)
    assert queue.status_code == 200, queue.text
    original = next(r for r in queue.json() if r["target_id"] == draft_id)
    assert client.get("/api/v1/agent-approvals?status=pending", headers=other).json() == []
    decision = {"decision": "approved", "content_hash": original["content_hash"], "confirmed": True}
    url = f"/api/v1/agent-approvals/{original['id']}/decision"
    assert client.post(url, headers=other, json=decision).status_code == 404
    assert client.post(url, headers=headers, json={**decision, "confirmed": False}).status_code == 409
    edit = client.patch(f"/api/v1/outreach/drafts/{draft_id}", headers=headers, json={
        "subject": "Updated basmati inquiry", "body": "Please share your current rice specifications and quantity.",
    })
    assert edit.status_code == 200, edit.text
    assert client.post(f"/api/v1/outreach/drafts/{draft_id}/approve", headers=headers, json={
        "approval_confirmed": True, "content_hash": original["content_hash"]}).status_code == 409
    assert client.post(url, headers=headers, json=decision).status_code == 409
    pending = client.get("/api/v1/agent-approvals?status=pending", headers=headers).json()
    current = next(r for r in pending if r["target_id"] == draft_id)
    url = f"/api/v1/agent-approvals/{current['id']}/decision"
    decision["content_hash"] = current["content_hash"]
    assert client.post(url, headers=headers, json=decision).status_code == 200
    assert client.post(url, headers=headers, json=decision).status_code == 409
    assert client.post(f"/api/v1/outreach/drafts/{draft_id}/send", headers=headers).status_code == 403
    assert client.post(f"/api/v1/outreach/drafts/{draft_id}/gmail-draft", headers=headers,
                       json={"approval_confirmed": True}).status_code == 403
    get_settings.cache_clear()


def test_mcp_approval_is_single_use_and_bound_to_arguments(client):
    _, auth = register(client)
    org_id, user_id = uuid.UUID(auth["org_id"]), uuid.UUID(auth["sub"])
    with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
        payload = {"tool_name": "prospect_search", "arguments": {"query": "basmati UAE"}}
        row = propose(db, org_id=org_id, user_id=user_id, action="mcp_call", target="tool", payload=payload)
        request_id = row.id
        decide(db, row, user_id=user_id, decision="approved")
        db.commit()
        with pytest.raises(HTTPException) as changed:
            consume(db, org_id=org_id, request_id=request_id, action="mcp_call", target="tool",
                    payload={**payload, "arguments": {"query": "different"}})
        assert changed.value.status_code == 409
        consume(db, org_id=org_id, request_id=request_id, action="mcp_call", target="tool", payload=payload)
        db.commit()
        assert db.get(AgentApprovalRequest, request_id).status == "consumed"
        with pytest.raises(HTTPException) as replay:
            consume(db, org_id=org_id, request_id=request_id, action="mcp_call", target="tool", payload=payload)
        assert replay.value.status_code == 409


def test_monitor_enqueues_once_and_cancel_records_failure(client):
    headers, auth = register(client)
    response = client.post("/api/ask/monitors", headers=headers, json={
        "name": "Basmati to UAE", "target_type": "rfq_watch",
        "target_value": "Find Indian basmati rice buyers in UAE",
        "condition_prompt": "Prefer current procurement evidence", "cadence_minutes": 60,
    })
    assert response.status_code == 201, response.text
    rule_id = response.json()["id"]
    queued = client.post(f"/api/ask/monitors/{rule_id}/run", headers=headers)
    assert queued.status_code == 200, queued.text
    job_id = queued.json()["job_id"]
    assert client.post(f"/api/ask/monitors/{rule_id}/run", headers=headers).status_code == 409
    with db_session_with_rls(user_id=auth["sub"], org_id=auth["org_id"], role=auth["role"]) as db:
        job = db.get(ResearchJob, uuid.UUID(job_id))
        assert job.query_params["dispatch_mode"] == "worker_cron"
        assert job.query_params["quota_reserved"] is True
        rule = db.get(MonitorRule, uuid.UUID(rule_id))
        rule.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    from app.services.monitor_scheduler import run_due_monitor_rules
    run_due_monitor_rules()
    assert client.post(f"/api/ask/jobs/{job_id}/cancel", headers=headers).status_code == 200
    runs = client.get(f"/api/ask/monitors/{rule_id}/runs", headers=headers)
    assert runs.status_code == 200, runs.text
    assert any(r["job_id"] == job_id and r["status"] == "failed" for r in runs.json())
    retry = client.post(f"/api/ask/jobs/{job_id}/retry", headers=headers)
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "queued"
    assert client.post(f"/api/ask/monitors/{rule_id}/run", headers=headers).status_code == 409
    assert client.post(f"/api/ask/jobs/{job_id}/cancel", headers=headers).status_code == 200


def test_research_shortlist_is_private_and_idempotent(client):
    headers, auth = register(client)
    other, _ = register(client)
    org_id, user_id = uuid.UUID(auth["org_id"]), uuid.UUID(auth["sub"])
    with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
        job = ResearchJob(organization_id=org_id, requested_by_user_id=user_id, job_type="ask_research",
                          mode="research", depth="standard", query_params={}, status="completed")
        db.add(job)
        db.flush()
        company = DiscoveredCompany(organization_id=org_id, job_id=job.id, legal_name="Synthetic Rice Supplier",
                                    country_code="IN", company_type="supplier", categories_json=["rice"],
                                    hs_codes_json=["100630"], website="https://supplier.example")
        db.add(company)
        db.flush()
        company_id = str(company.id)
        db.commit()
    url = f"/api/ask/companies/{company_id}/shortlist"
    assert client.post(url, headers=other).status_code == 404
    first = client.post(url, headers=headers)
    assert first.status_code == 200, first.text
    second = client.post(url, headers=headers)
    assert second.json() == first.json()
    with db_session_with_rls(user_id=user_id, org_id=org_id, role=auth["role"]) as db:
        assert db.query(DatasetRow).filter_by(dataset_id=uuid.UUID(first.json()["dataset_id"])).count() == 1


def test_estimated_cost_limit_is_enforced():
    from app.security.ask_guards import AskBudgetExceededError, AskBudgetPolicy, AskBudgetTracker
    tracker = AskBudgetTracker(AskBudgetPolicy(max_steps=5, max_urls=2, max_records=10, max_llm_tokens=100,
                                               max_browser_minutes=1, max_estimated_cost_usd=0.25))
    tracker.charge_tokens(10, estimated_cost_usd=0.20)
    with pytest.raises(AskBudgetExceededError):
        tracker.charge_tokens(1, estimated_cost_usd=0.10)
    assert tracker.summary()["llm_tokens_used"] == 10
