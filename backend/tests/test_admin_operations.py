"""Synthetic platform operations acceptance and permission checks."""
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.main import app
from app.models import AnalyticsEvent, OperationalAlert, ResearchJob, VerificationRecord
from app.services.admin_operations import sync_alerts


@pytest.fixture
def client():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def register(c):
    result = c.post("/api/v1/auth/register", json={"email": f"ops-{uuid4().hex}@example.org",
        "password": "StrongPassword#2026", "full_name": "Synthetic Operator",
        "org_name": f"Synthetic Rice {uuid4().hex}", "org_type": "supplier", "country_code": "IN"})
    assert result.status_code == 201, result.text
    data = result.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data


def test_admin_operations_acceptance(client):
    user, account = register(client)
    login = client.post("/api/v1/auth/login", json={"email": "admin.demo@agroverse.example",
                        "password": os.environ["DEMO_SEED_PASSWORD"]})
    assert login.status_code == 200
    admin = {"Authorization": "Bearer " + login.json()["access_token"]}
    base = "/api/v1/admin/operations"
    assert client.get(base + "/overview").status_code == 401
    for path in ("/overview", "/users", "/companies", "/jobs", "/audit"):
        assert client.get(base + path, headers=user).status_code == 403
    assert client.post(base + "/refresh-alerts", headers=user).status_code == 403
    assert client.get("/api/v1/diagnostics", headers=user).status_code == 403
    verification = client.post("/api/v1/verifications", headers=user, json={
        "verification_type": "APEDA_ERCMC", "identifier_value": "SYNTHETIC-OPS",
        "source_name": "Synthetic APEDA", "verification_scope": "APEDA registration"})
    assert verification.status_code == 201
    listing = client.post("/api/v1/products", headers=user, json={"title": "Synthetic basmati rice",
        "category_slug": "rice", "hs_code": "100630", "origin_country": "IN", "moq": 10, "unit": "mt"})
    assert listing.status_code == 201, listing.text
    product_id = listing.json()["id"]
    assert client.post(f"/api/v1/admin/moderation/products/{product_id}", headers=admin,
                       json={"status": "approved", "notes": "Synthetic review"}).status_code == 200
    report = client.post("/api/v1/marketplace/quality-reports", headers=user,
                         json={"target_type": "product", "target_id": product_id, "reason": "incorrect_information"})
    assert report.status_code == 201
    queue = {"verifications": [], "quality_reviews": []}
    for page in range(1, 101):
        response = client.get(f"/api/v1/admin/moderation/queue?page={page}", headers=admin)
        assert response.status_code == 200
        batch = response.json()
        queue["verifications"].extend(batch["verifications"])
        queue["quality_reviews"].extend(batch["quality_reviews"])
        has_verification = any(v["id"] == verification.json()["id"] for v in queue["verifications"])
        has_review = any(r["target_id"] == product_id for r in queue["quality_reviews"])
        if has_verification and has_review or not batch["has_more"]:
            break
    assert any(v["id"] == verification.json()["id"] for v in queue["verifications"])
    assert any(r["target_id"] == product_id for r in queue["quality_reviews"])
    assert client.get("/api/v1/admin/moderation/queue?page=2", headers=admin).json()["page"] == 2
    review = next(r for r in queue["quality_reviews"] if r["target_id"] == product_id)
    assert client.post(f"/api/v1/admin/moderation/quality/{review['id']}", headers=user,
                       json={"status": "approved", "notes": "Synthetic review"}).status_code == 403
    assert client.post(f"/api/v1/admin/moderation/quality/{review['id']}", headers=admin,
                       json={"status": "approved", "notes": "Synthetic review"}).status_code == 200
    assert client.post(f"/api/v1/admin/moderation/verifications/{verification.json()['id']}", headers=admin,
                       json={"status": "needs_clarification", "review_notes": "Please provide evidence"}).status_code == 200
    # Simulate an expired historical review and check the evidence-derived filter.
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        record = db.get(VerificationRecord, UUID(verification.json()["id"]))
        record.status = "verified"
        record.reviewer_user_id = UUID(login.json()["user"]["id"])
        record.reviewed_at = datetime.now(timezone.utc) - timedelta(days=400)
        db.commit()
    expired = client.get(base + "/companies?verification=expired", headers=admin)
    assert expired.status_code == 200, expired.text
    assert any(c["verification"] == "expired" for c in expired.json()["items"])
    assert client.get(base + "/overview?start=2026-12-10&end=2026-12-01", headers=admin).status_code == 422
    assert client.get(base + "/overview?start=2020-01-01&end=2026-01-01", headers=admin).status_code == 422
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        job = ResearchJob(organization_id=UUID(account["org"]["id"]), requested_by_user_id=UUID(account["user"]["id"]),
                          job_type="ask_research", status="failed", execution_attempts=3,
                          query_params={"goal": "PRIVATE SYNTHETIC CONTENT", "dispatch_mode": "worker_cron"})
        db.add(job)
        db.add(AnalyticsEvent(event_name="private_unconsented", session_anonymous_id="anon", consent_granted=False))
        db.flush()
        job_id = str(job.id)
        db.commit()
    overview = client.get(base + "/overview", headers=admin)
    assert overview.status_code == 200, overview.text
    assert overview.json()["health"]["database"] == "available"
    assert "private_unconsented" not in overview.text
    assert client.get(base + "/users?size=1&page=1", headers=admin).json()["size"] == 1
    assert client.get(base + "/companies?verification=pending", headers=admin).status_code == 200
    jobs = client.get(base + "/jobs?status=failed", headers=admin)
    assert jobs.status_code == 200 and "PRIVATE SYNTHETIC CONTENT" not in jobs.text
    assert any(j["id"] == job_id for j in jobs.json()["items"])
    refreshed = client.post(base + "/refresh-alerts", headers=admin)
    assert refreshed.status_code == 200, refreshed.text
    alert = next(a for a in refreshed.json()["alerts"] if a["key"] == "jobs_failed")
    ack = base + f"/alerts/{alert['id']}/acknowledge"
    assert client.post(ack, headers=user, json={"confirmed": True, "reason": "Reviewed"}).status_code == 403
    assert client.post(ack, headers=admin, json={"confirmed": False, "reason": "Reviewed"}).status_code == 422
    assert client.post(ack, headers=admin, json={"confirmed": True, "reason": "Reviewed queue"}).status_code == 200
    assert client.post(ack, headers=admin, json={"confirmed": True, "reason": "Reviewed queue"}).status_code == 409
    audit = client.get(base + "/audit?action=admin.alert_acknowledged&size=1", headers=admin)
    assert audit.status_code == 200 and audit.json()["total"] >= 1
    assert audit.json()["items"][0]["target_id"] == alert["id"]
    action = {"confirmed": True, "reason": "Reviewed failure"}
    assert client.post(base + f"/jobs/{job_id}/retry", headers=user, json=action).status_code == 403
    retry = client.post(base + f"/jobs/{job_id}/retry", headers=admin, json=action)
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "queued"
    queued = client.get(base + "/jobs?status=queued", headers=admin).json()["items"]
    assert any(j["id"] == job_id and j["can_cancel"] and j["history"][0]["status"] == "queued" for j in queued)
    assert client.post(base + f"/jobs/{job_id}/cancel", headers=admin, json=action).json()["status"] == "cancelled"
    status_url = base + f"/users/{account['user']['id']}"
    assert client.patch(status_url, headers=admin, json={"confirmed": False, "active": False, "reason": "Review"}).status_code == 422
    assert client.patch(status_url, headers=admin, json={"confirmed": True, "active": False, "reason": "Review"}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=user).status_code == 401
    assert client.patch(base + f"/users/{login.json()['user']['id']}", headers=admin,
                        json={"confirmed": True, "active": False, "reason": "Review"}).status_code == 403


def test_audit_records_are_append_only(client):
    _, account = register(client)
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE audit_logs SET action = 'tampered' WHERE actor_user_id = :uid"),
                       {"uid": UUID(account["user"]["id"])})
        db.rollback()


def test_storage_alert_resolves_and_reopens(client, monkeypatch, tmp_path):
    settings = get_settings()
    missing = settings.model_copy(update={"STORAGE_BACKEND": "local", "LOCAL_STORAGE_PATH": str(tmp_path / "missing")})
    healthy = settings.model_copy(update={"STORAGE_BACKEND": "local", "LOCAL_STORAGE_PATH": str(tmp_path)})
    with SessionLocal() as db:
        set_rls_context(db, bypass=True)
        monkeypatch.setattr("app.services.admin_operations.get_settings", lambda: missing)
        sync_alerts(db)
        alert = db.query(OperationalAlert).filter_by(key="storage_unavailable").one()
        alert.acknowledged_at = alert.last_seen_at
        monkeypatch.setattr("app.services.admin_operations.get_settings", lambda: healthy)
        sync_alerts(db)
        assert not alert.active
        monkeypatch.setattr("app.services.admin_operations.get_settings", lambda: missing)
        sync_alerts(db)
        assert alert.active and alert.acknowledged_at is None
        db.rollback()
