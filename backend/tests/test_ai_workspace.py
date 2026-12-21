"""Synthetic workspace integration checks. No external providers are used."""
import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import db_session_with_rls, get_admin_session
from app.core.security import decode_jwt_token
from app.main import app
from app.models import Membership, ResearchJob, WorkspaceRun, WorkspaceSchedule
from app.services.ai_workspace import BUILTINS, Config, extra_for_run, run_workspace_tick, utcnow
from app.services.billing import lock_subscription


def register(client):
    tag = uuid.uuid4().hex
    response = client.post("/api/v1/auth/register", json={"email": tag + "@workspace.example",
        "password": "SyntheticWorkspace#2026", "full_name": "Synthetic Owner", "org_name": "Test " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    claims = decode_jwt_token(token, expected_type="access")
    return {"Authorization": "Bearer " + token}, (uuid.UUID(claims["org_id"]), uuid.UUID(claims["sub"]), claims["role"])


def definition_body():
    return {"kind": "workflow", "name": "Synthetic rice research", "status": "saved", "visibility": "private",
        "config": {"description": "Synthetic test", "instructions": "", "inputs": ["commodity", "origin", "destination"],
            "steps": ["trade", "report"], "allowed_tools": ["research", "report"], "max_seconds": 10,
            "profile": "local_only", "model": ""}}


def test_workspace_definitions_runs_and_isolation():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, ids = register(client)
        other, _ = register(client)
        base = "/api/v1/ai-workspace"
        assert len([x for x in client.get(base + "/definitions", headers=owner).json() if x["kind"] == "agent"]) == 8
        created = client.post(base + "/definitions", headers=owner, json=definition_body())
        assert created.status_code == 201, created.text
        ref = created.json()["ref"]
        assert client.put(base + "/favorites/" + ref, headers=owner).json()["favorite"]
        assert client.get(base + "/definitions", headers=other).status_code == 200
        assert client.post(base + "/runs", headers={**other, "Idempotency-Key": str(uuid.uuid4())},
                           json={"ref": ref, "inputs": {"commodity": "rice", "origin": "IN", "destination": "AE"}}).status_code == 404
        body = {"ref": ref, "inputs": {"commodity": "Basmati rice", "origin": "IN", "destination": "AE"}}
        headers = {**owner, "Idempotency-Key": str(uuid.uuid4())}
        started = client.post(base + "/runs", headers=headers, json=body)
        assert started.status_code == 201, started.text
        run_id = started.json()["id"]
        assert client.post(base + "/runs", headers=headers, json=body).json()["id"] == run_id
        assert client.get(base + "/runs/" + run_id, headers=other).status_code == 404
        assert client.get(base + "/runs/" + run_id + "/report", headers=other).status_code == 404
        assert client.post(base + "/runs/" + run_id + "/cancel", headers=other).status_code == 404
        run_workspace_tick()
        with db_session_with_rls(user_id=ids[1], org_id=ids[0], role=ids[2]) as db:
            run = db.get(WorkspaceRun, uuid.UUID(run_id))
            job = db.get(ResearchJob, uuid.UUID(run.steps[0]["job_id"]))
            assert job.query_params["local_evidence_only"] is True
            assert job.query_params["dispatch_mode"] == "worker_cron"
            # A controlled fixture stands in for the durable worker's result.
            job.status = "completed"
            job.result_summary = {"answer_markdown": "Synthetic India–UAE rice evidence.", "search_results": [],
                                  "limitations": ["Synthetic fixture."]}
            job.provider_used = "deterministic"
            run.next_poll_at = None
        for _ in range(3):
            run_workspace_tick()
            with get_admin_session() as db:
                db.get(WorkspaceRun, uuid.UUID(run_id)).next_poll_at = None
                db.commit()
        result = client.get(base + "/runs/" + run_id, headers=owner).json()
        assert result["status"] == "completed"
        assert client.post(base + "/runs/" + run_id + "/save-report", headers=owner).json()["saved"]
        report = client.get(base + "/runs/" + run_id + "/report", headers=owner)
        assert report.status_code == 200 and "Synthetic India" in report.text


def test_schedule_dedup_and_version_history():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, ids = register(client)
        base = "/api/v1/ai-workspace"
        ref = client.post(base + "/definitions", headers=owner, json=definition_body()).json()["ref"]
        inputs = {"commodity": "Basmati rice", "origin": "IN", "destination": "AE"}
        body = {"definition_id": ref, "inputs": inputs, "next_at": (utcnow() + timedelta(hours=1)).isoformat(),
                "interval_minutes": 60}
        response = client.post(base + "/schedules", headers=owner, json=body)
        assert response.status_code == 201, response.text
        sid = response.json()["id"]
        assert client.post(base + "/schedules", headers=owner, json=body).status_code == 409
        with db_session_with_rls(user_id=ids[1], org_id=ids[0], role=ids[2]) as db:
            db.get(WorkspaceSchedule, uuid.UUID(sid)).next_at = utcnow() - timedelta(seconds=1)
        run_workspace_tick()
        run_workspace_tick()
        assert len(client.get(base + "/overview", headers=owner).json()["runs"]) == 1
        update = {**definition_body(), "version": 1, "name": "Updated synthetic workflow"}
        assert client.put(base + "/definitions/" + ref, headers=owner, json=update).status_code == 200
        assert client.put(base + "/definitions/" + ref, headers=owner, json=update).status_code == 409
        assert client.get(base + "/definitions/" + ref + "/history", headers=owner).json()["version"] == 2
        assert client.patch(base + "/schedules/" + sid, headers=owner, json={"status": "paused"}).status_code == 200
        assert client.delete(base + "/schedules/" + sid, headers=owner).status_code == 204


def test_config_validation_and_private_model_routing():
    assert len([x for x in BUILTINS if x["kind"] == "agent"]) == 8
    cfg = Config.model_validate(BUILTINS[0]["config"])
    with pytest.raises(HTTPException) as exc:
        extra_for_run(cfg, {"model": "groq|example", "cloud_consent": False})
    assert exc.value.status_code == 403
    document = Config.model_validate(next(x["config"] for x in BUILTINS if x["ref"] == "builtin:document_analysis"))
    with pytest.raises(HTTPException):
        extra_for_run(document, {"model": "groq|example", "cloud_consent": True, "cloud_budget_usd": 0.1})
    with pytest.raises(ValueError):
        Config.model_validate({**cfg.model_dump(), "steps": ["review"]})


def test_workspace_research_respects_record_budget(monkeypatch):
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import ASKBudgeConfig, ASKRunRequest

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "true")
    result = ASKOrchestrator().run(ASKRunRequest(
        goal="Find 25 wheat buyers in UAE", local_evidence_only=True, workspace_bounded=True,
        budget=ASKBudgeConfig(max_records=3),
    ))
    assert any("Target lead count: 3 " in step for step in result.plan_steps)


def test_review_requires_different_authorized_member():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, ids = register(client)
        reviewer, reviewer_ids = register(client)
        with get_admin_session() as db:
            subscription = lock_subscription(db, ids[0])
            subscription.overrides = {**subscription.overrides, "seats": 2}
            db.flush()
            db.add(Membership(organization_id=ids[0], user_id=reviewer_ids[1], role="buyer",
                              workspace_role="admin", is_primary=False))
            db.commit()
        switched = client.post(f"/api/v1/billing/organizations/{ids[0]}/switch", headers=reviewer)
        assert switched.status_code == 200, switched.text
        reviewer = {"Authorization": "Bearer " + switched.json()["access_token"]}
        base = "/api/v1/ai-workspace"
        res = client.post(base + "/runs", headers={**owner, "Idempotency-Key": str(uuid.uuid4())},
            json={"ref": "builtin:rfq_drafting", "inputs": {"commodity": "Basmati rice", "quantity": "100 mt",
                                                          "destination": "AE"}})
        assert res.status_code == 201, res.text
        run_id = res.json()["id"]
        for _ in range(2):
            run_workspace_tick()
            with get_admin_session() as db:
                db.get(WorkspaceRun, uuid.UUID(run_id)).next_poll_at = None
                db.commit()
        result = client.get(base + "/runs/" + run_id, headers=owner).json()
        assert result["status"] == "waiting"
        approval = client.get("/api/v1/agent-approvals?status=pending", headers=reviewer).json()[0]
        decision = {"decision": "approved", "content_hash": approval["content_hash"], "confirmed": True}
        path = "/api/v1/agent-approvals/" + approval["id"] + "/decision"
        assert client.post(path, headers=owner, json=decision).status_code == 409
        assert client.post(path, headers=reviewer, json=decision).status_code == 200
        for _ in range(2):
            with get_admin_session() as db:
                db.get(WorkspaceRun, uuid.UUID(run_id)).next_poll_at = None
                db.commit()
            run_workspace_tick()
        assert client.get(base + "/runs/" + run_id, headers=owner).json()["status"] == "completed"
        assert client.get(base + "/runs/" + run_id, headers=reviewer).status_code == 404
        assert client.post(base + "/runs/" + run_id + "/save-report", headers=owner,
                           json={"share_with_organization": True}).status_code == 200
        assert client.get(base + "/runs/" + run_id, headers=reviewer).status_code == 200
        assert len(client.get(base + "/overview", headers=reviewer).json()["shared_reports"]) == 1
        assert client.post(base + "/runs/" + run_id + "/save-report", headers=owner,
                           json={"share_with_organization": False}).status_code == 200
        assert client.get(base + "/runs/" + run_id, headers=reviewer).status_code == 404


def test_local_queue_and_cancel(monkeypatch):
    from app.services.ask_dispatch import run_next_job
    from app.trade_ai.ask.providers import SearchProvider

    def forbidden(*args, **kwargs):
        raise AssertionError("Local-only workspace must not search the web")

    monkeypatch.setattr(SearchProvider, "search", forbidden)
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "true")
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, ids = register(client)
        base = "/api/v1/ai-workspace"
        response = client.post(base + "/runs", headers={**owner, "Idempotency-Key": str(uuid.uuid4())},
            json={"ref": "builtin:trade_intelligence", "inputs": {"commodity": "Basmati rice", "origin": "IN", "destination": "AE"}})
        assert response.status_code == 201
        run_id = response.json()["id"]
        run_workspace_tick()
        job_id = client.get(base + "/runs/" + run_id, headers=owner).json()["steps"][0]["job_id"]
        assert run_next_job(uuid.UUID(job_id))
        with db_session_with_rls(user_id=ids[1], org_id=ids[0], role=ids[2]) as db:
            assert db.get(ResearchJob, uuid.UUID(job_id)).status in {"completed", "partial"}
        assert client.post(base + "/runs/" + run_id + "/cancel", headers=owner).json()["status"] == "cancelled"
        retry = client.post(base + "/runs/" + run_id + "/retry",
            headers={**owner, "Idempotency-Key": str(uuid.uuid4())}, json={})
        assert retry.status_code == 201, retry.text
        assert retry.json()["id"] != run_id
