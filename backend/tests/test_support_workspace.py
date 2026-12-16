"""Synthetic support workflow and tenant isolation regression tests."""
import base64
import os
import secrets
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import SessionLocal, set_rls_context
from app.main import app
from app.models.support import SupportAttachment, SupportMessage
from app.services.storage import get_storage

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXioAAAAASUVORK5CYII=")


def register(client, role):
    tag = secrets.token_hex(5)
    r = client.post("/api/v1/auth/register", json={"email": f"{tag}@support.example",
        "password": "SyntheticPassword#2026", "full_name": "Synthetic Support Tester",
        "org_name": f"Synthetic {tag}", "org_type": role, "country_code": "IN"})
    assert r.status_code == 201
    data = r.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data


def admin_headers(client):
    r = client.post("/api/v1/auth/login", json={"email": "admin.demo@agroverse.example",
        "password": os.environ["DEMO_SEED_PASSWORD"]})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()


def test_support_workspace():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        buyer, buyer_data = register(client, "buyer")
        supplier, _ = register(client, "supplier")
        admin, admin_data = admin_headers(client)
        base = "/api/v1"
        articles = client.get(base + "/support/articles", params={"q": "create an RFQ"})
        assert articles.status_code == 200 and articles.json()["items"][0]["slug"] == "create-rfq"
        answer = client.post(base + "/support/assistant", json={"question": "How do I create an RFQ?"})
        assert answer.json()["sources"][0]["slug"] == "create-rfq"
        assert client.post(base + "/support/assistant", json={"question": "xyzzyqwerty"}).json()["answer"] is None
        created = client.post(base + "/support/requests", headers=buyer, json={"topic": "rfq",
            "subject": "Synthetic RFQ question", "message": "How can I update this request?", "priority": "high"})
        assert created.status_code == 201, created.text
        tid = created.json()["id"]
        path = base + "/support/requests/" + tid
        staff_path = base + "/admin/support/requests/" + tid
        assert client.get(path, headers=supplier).status_code == 404
        assert client.get(staff_path, headers=buyer).status_code == 403
        assert client.patch(staff_path, headers=supplier, json={"status": "resolved"}).status_code == 403
        assert client.patch(staff_path, headers=admin, json={"assigned_to": str(uuid.uuid4())}).status_code == 422
        review = client.patch(staff_path, headers=admin, json={"status": "waiting_customer",
            "assigned_to": admin_data["user"]["id"], "reply": "Please review the RFQ guide.",
            "internal_note": "Synthetic staff-only note."})
        assert review.status_code == 200, review.text
        customer = client.get(path, headers=buyer).json()
        assert len(customer["messages"]) == 1 and not customer["messages"][0]["internal"]
        assert len(client.get(staff_path, headers=admin).json()["messages"]) == 2
        with SessionLocal() as db:
            set_rls_context(db, user_id=buyer_data["user"]["id"], org_id=buyer_data["org"]["id"], role="buyer")
            assert db.query(SupportMessage).filter_by(request_id=uuid.UUID(tid)).count() == 1
        assert client.post(path + "/messages", headers=buyer, json={"body": "Thank you for the guide."}).status_code == 201
        assert client.post(path + "/attachments", headers=buyer, files={"file": ("bad.exe", b"MZ", "image/png")}).status_code == 422
        uploaded = client.post(path + "/attachments", headers=buyer, files={"file": ("screen.png", PNG, "image/png")})
        assert uploaded.status_code == 201, uploaded.text
        aid = uploaded.json()["id"]
        assert client.get(path + "/attachments/" + aid, headers=supplier).status_code == 404
        assert client.get(path + "/attachments/" + aid, headers=buyer).content == PNG
        assert client.get(staff_path + "/attachments/" + aid, headers=admin).content == PNG
        assert client.post(path + "/resolve", headers=buyer).status_code == 200
        assert client.post(path + "/messages", headers=buyer, json={"body": "Closed reply"}).status_code == 409
        assert client.post(path + "/reopen", headers=buyer).status_code == 200
        feedback = client.post(base + "/support/requests", headers=buyer, json={"topic": "feedback",
            "subject": "Synthetic feedback", "message": "A synthetic feature request.", "feedback_type": "feature", "rating": 4})
        assert feedback.status_code == 201
        assert client.put(base + "/support/preferences", headers=buyer, json={"notifications_enabled": False}).status_code == 200
        before = len(client.get(base + "/notifications", headers=buyer).json())
        assert client.patch(staff_path, headers=admin, json={"reply": "Second synthetic reply."}).status_code == 200
        assert len(client.get(base + "/notifications", headers=buyer).json()) == before
        metrics = client.get(base + "/admin/support/analytics", headers=admin)
        assert metrics.status_code == 200, metrics.text
        assert metrics.json()["rating_count"] >= 1
        assert client.get(base + "/admin/support/analytics", headers=buyer).status_code == 403
        assert client.get(base + "/support/onboarding", headers=buyer).status_code == 200
        assert client.post(base + "/support/articles/create-rfq/vote", headers=buyer, json={"helpful": True}).status_code == 200
        exported = client.get(base + "/privacy/export", headers=buyer).json()["support_requests"]
        exported_ticket = next(r for r in exported if r["id"] == tid)
        assert all("staff-only" not in m["body"] for m in exported_ticket["messages"])
        with SessionLocal() as db:
            set_rls_context(db, bypass=True)
            storage_key = db.query(SupportAttachment.storage_key).filter_by(id=uuid.UUID(aid)).scalar()
        deleted = client.post(base + "/privacy/requests", headers=buyer,
                              json={"request_type": "deletion", "password": "SyntheticPassword#2026"})
        assert deleted.status_code == 201, deleted.text
        with pytest.raises(HTTPException) as exc:
            get_storage().read_private_bytes(storage_key)
        assert exc.value.status_code == 404


def test_knowledge_review_and_private_drafts():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        buyer, _ = register(client, "buyer")
        admin, _ = admin_headers(client)
        slug = "synthetic-internal-" + secrets.token_hex(4)
        article = {"slug": slug, "title": "Synthetic internal article", "category": "Troubleshooting",
                   "body": "Internal synthetic troubleshooting instructions.", "state": "published", "audience": "internal"}
        path = "/api/v1/admin/support/articles/" + slug
        assert client.put(path, headers=buyer, json=article).status_code == 403
        assert client.put(path, headers=admin, json=article).status_code == 200
        assert client.get("/api/v1/support/articles/" + slug).status_code == 404
        assert client.put(path, headers=admin, json={**article, "state": "draft"}).status_code == 200
        assert len(client.get(path + "/revisions", headers=admin).json()) == 2
        assert client.get(path + "/revisions", headers=buyer).status_code == 403
