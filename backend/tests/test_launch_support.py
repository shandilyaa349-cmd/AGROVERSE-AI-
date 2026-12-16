"""Private support workflow and consent event validation using synthetic accounts."""
import os
import secrets
import uuid

from fastapi.testclient import TestClient

from app.core.database import SessionLocal, set_rls_context
from app.main import app
from app.models import DataRequest
from app.schemas.compliance import AnalyticsEventCreate


def account(client, kind):
    tag = secrets.token_hex(5)
    response = client.post("/api/v1/auth/register", json={
        "email": f"{kind}-{tag}@agrotest.example", "password": "StrongPassword#2026",
        "full_name": "Synthetic Tester", "org_name": f"Synthetic {tag}",
        "org_type": kind, "country_code": "IN",
    })
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_private_support_and_admin_review():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        first, second = account(client, "buyer"), account(client, "supplier")
        path = "/api/v1/support/requests"
        assert client.post(path, json={"topic": "account", "message": "Synthetic support question"}).status_code == 401
        assert client.post(path, headers=first, json={"topic": "invalid", "message": "Synthetic support question"}).status_code == 422
        created = client.post(path, headers=first, json={"topic": "research", "message": "Synthetic support question"})
        assert created.status_code == 201, created.text
        assert client.get(path, headers=second).json() == []
        assert client.get(path, headers=first).json()[0]["id"] == created.json()["id"]
        admin_path = "/api/v1/admin/support/requests"
        assert client.get(admin_path, headers=first).status_code == 403
        assert client.patch(admin_path + "/" + created.json()["id"], headers=second,
                            json={"status": "resolved"}).status_code == 403
        login = client.post("/api/v1/auth/login", json={"email": "admin.demo@agroverse.example",
                            "password": os.environ["DEMO_SEED_PASSWORD"]})
        assert login.status_code == 200, login.text
        admin = {"Authorization": "Bearer " + login.json()["access_token"]}
        reviewed = client.patch(admin_path + "/" + created.json()["id"], headers=admin,
                                json={"status": "resolved", "reply": "Synthetic resolution"})
        assert reviewed.status_code == 200, reviewed.text
        assert client.get(path, headers=first).json()[0]["reply"] == "Synthetic resolution"
        for _ in range(4):
            assert client.post(path, headers=first, json={"topic": "account", "message": "Another synthetic question"}).status_code == 201
        assert client.post(path, headers=first, json={"topic": "account", "message": "Another synthetic question"}).status_code == 429
        exported = client.get("/api/v1/privacy/export", headers=first)
        assert exported.status_code == 200, exported.text
        assert len(exported.json()["support_requests"]) == 5
        stored = client.post("/api/v1/privacy/requests", headers=first, json={"request_type": "export"})
        assert stored.status_code == 201, stored.text
        deleted = client.post("/api/v1/privacy/requests", headers=first,
                              json={"request_type": "deletion", "password": "StrongPassword#2026"})
        assert deleted.status_code == 201, deleted.text
        with SessionLocal() as db:
            set_rls_context(db, bypass=True)
            previous = db.get(DataRequest, uuid.UUID(stored.json()["id"]))
            assert previous is not None and previous.export_payload_json is None
        assert client.patch(admin_path + "/" + created.json()["id"], headers=admin,
                            json={"status": "resolved"}).status_code == 404


def test_launch_analytics_events():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        for event in ("registration_completed", "onboarding_completed", "shortlist_saved", "research_completed"):
            assert AnalyticsEventCreate(event_name=event).event_name == event
            response = client.post("/api/v1/analytics/events", json={
                "event_name": event, "session_anonymous_id": "anon-synthetic", "consent_granted": True,
                "properties_json": {"message": "private synthetic text"},
            })
            assert response.status_code == 202 and response.json()["stored"] is True
        denied = client.post("/api/v1/analytics/events", json={
            "event_name": "registration_completed", "session_anonymous_id": "anon-synthetic", "consent_granted": False,
        })
        assert denied.status_code == 202 and denied.json()["stored"] is False
