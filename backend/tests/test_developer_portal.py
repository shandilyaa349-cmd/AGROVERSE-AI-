"""Synthetic developer portal acceptance and security checks. Run against disposable PostgreSQL."""
import hashlib
import io
import runpy
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models.developer import DeveloperKey, DeveloperRequest
from app.services.developer import now
from app.services.partner_webhooks import sign, verify


def register(client):
    tag = uuid.uuid4().hex
    res = client.post("/api/v1/auth/register", json={"email": tag + "@developer.example",
        "password": "SyntheticDeveloper#2026", "full_name": "Synthetic Developer",
        "org_name": "Synthetic Trade " + tag, "org_type": "buyer", "country_code": "IN"})
    assert res.status_code == 201, res.text
    return {"Authorization": "Bearer " + res.json()["access_token"]}, res.json()["org"]["id"]


def create_app(client, headers):
    res = client.post("/api/v1/developer/apps", headers=headers, json={"name": "Synthetic ERP"})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def issue(client, headers, app_id, scopes):
    res = client.post("/api/v1/developer/keys", headers=headers,
                      json={"app_id": app_id, "name": "Test key", "scopes": scopes, "expires_in_days": 1})
    assert res.status_code == 201, res.text
    assert res.headers["cache-control"] == "no-store"
    return res.json()["key"]["id"], res.json()["secret"]


def test_partner_workflow_and_isolation(monkeypatch):
    monkeypatch.setattr(get_settings(), "DEVELOPER_RESEARCH_REQUESTS_PER_MINUTE", 1)
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, org = register(client)
        other, other_org = register(client)
        app_id = create_app(client, owner)
        other_app = create_app(client, other)
        key_id, raw = issue(client, owner, app_id, ["marketplace:read", "suppliers:read", "rfqs:read"])
        assert client.put("/api/v1/developer/limits", headers=owner, json={"requests_per_minute": 200}).status_code == 200
        assert client.put("/api/v1/developer/keys/" + key_id + "/limit", headers=other,
                          json={"requests_per_minute": 10}).status_code == 404
        assert client.put("/api/v1/developer/keys/" + key_id + "/limit", headers=owner,
                          json={"requests_per_minute": 10}).status_code == 200
        headers = {"X-API-Key": raw}
        sdk = runpy.run_path(str(Path(__file__).resolve().parents[2] / "examples/developer/client.py"))
        sdk_client = sdk["PartnerClient"]("http://127.0.0.1", raw)
        class LocalOpener:
            def open(self, request, timeout):
                url = urlsplit(request.full_url)
                response = client.request(request.get_method(), url.path + "?" + url.query,
                                          headers=dict(request.header_items()), content=request.data)
                assert response.status_code == 200
                return io.BytesIO(response.content)
        sdk_client.opener = LocalOpener()
        assert next(sdk_client.products("basmati"))["title"] == "1121 Basmati rice"
        listing = client.get("/api/v1/developer", headers=owner).json()
        assert raw not in str(listing) and "secret_hash" not in str(listing)
        assert client.get("/api/v1/developer", headers=other).json()["keys"] == []
        assert client.post("/api/v1/developer/keys/" + key_id + "/revoke", headers=other).status_code == 404
        assert client.post("/api/v1/developer/keys", headers=other, json={"app_id": app_id,
            "name": "Bad key", "scopes": ["marketplace:read"]}).status_code == 404
        assert client.get("/api/partner/v1/products", headers=headers, params={"q": "basmati"}).json()["synthetic"]
        assert client.get("/api/partner/v1/suppliers", headers=headers).status_code == 200
        assert client.post("/api/partner/v1/rfqs", headers={**headers, "Idempotency-Key": "test-key-123"},
                           json={"commodity": "Rice", "quantity": 10, "destination": "UAE"}).status_code == 403
        assert client.get("/api/partner/v1/buyers", headers=headers).status_code == 403
        assert client.get("/api/partner/v1/products", headers={"X-API-Key": raw + "x"}).status_code == 401
        assert client.get("/api/partner/v1/products").status_code == 401
        rotated = client.post("/api/v1/developer/keys/" + key_id + "/rotate", headers=owner)
        assert rotated.status_code == 200, rotated.text
        new = rotated.json()
        assert client.get("/api/partner/v1/products", headers=headers).status_code == 401
        assert client.get("/api/partner/v1/products", headers={"X-API-Key": new["secret"]}).status_code == 200
        assert client.post("/api/v1/developer/keys/" + new["key"]["id"] + "/revoke", headers=owner).status_code == 200
        assert client.get("/api/partner/v1/products", headers={"X-API-Key": new["secret"]}).status_code == 401
        _, writer = issue(client, owner, app_id, ["rfqs:read", "rfqs:write", "research:run", "research:read"])
        write_headers = {"X-API-Key": writer, "Idempotency-Key": "synthetic-idem-1"}
        body = {"commodity": "Basmati rice", "quantity": 100, "unit": "MT", "destination": "UAE"}
        first = client.post("/api/partner/v1/rfqs", headers=write_headers, json=body)
        assert first.status_code == 201, first.text
        assert client.post("/api/partner/v1/rfqs", headers=write_headers, json=body).json()["id"] == first.json()["id"]
        assert client.post("/api/partner/v1/rfqs", headers=write_headers, json={**body, "quantity": 20}).status_code == 409
        assert client.get("/api/partner/v1/rfqs", headers=write_headers).json()["total"] == 2
        _, other_key = issue(client, other, other_app, ["rfqs:read"])
        assert client.get("/api/partner/v1/rfqs", headers={"X-API-Key": other_key}).json()["total"] == 1
        research = client.post("/api/partner/v1/research", headers=write_headers, json={"topic": "Rice trade"})
        assert research.status_code == 201 and research.json()["synthetic"]
        assert client.post("/api/partner/v1/research", headers=write_headers, json={"topic": "Rice trade"}).status_code == 201
        assert client.post("/api/partner/v1/research", headers={**headers, "X-API-Key": writer,
            "Idempotency-Key": "another-research"}, json={"topic": "Turmeric"}).status_code == 429
        assert client.post("/api/v1/developer/apps/" + app_id + "/reset", headers=other).status_code == 404
        assert client.post("/api/v1/developer/apps/" + app_id + "/reset", headers=owner).status_code == 200
        assert client.get("/api/partner/v1/rfqs", headers=write_headers).json()["total"] == 1
        stats = client.get("/api/v1/developer/usage", headers=owner).json()
        assert stats["total"] > 0 and stats["failed"] > 0
        assert client.get("/api/v1/developer/usage.csv", headers=owner).status_code == 200
        schema = client.get("/api/partner/v1/openapi.json").json()
        assert all(p.startswith("/api/partner/v1/") for p in schema["paths"])
        assert "ProductPage" in schema["components"]["schemas"]
        assert client.post("/api/v1/developer/keys", headers=owner, json={"app_id": app_id,
            "name": "Live key", "scopes": ["marketplace:read"], "environment": "live"}).status_code == 403
        with get_admin_session() as db:
            row = db.query(DeveloperKey).filter_by(organization_id=uuid.UUID(org), prefix=new["key"]["prefix"]).one()
            assert row.secret_hash == hashlib.sha256(new["secret"].encode()).hexdigest()
            row.expires_at = now() - timedelta(seconds=1)
            db.commit()
        with SessionLocal() as db:
            set_rls_context(db, org_id=uuid.UUID(other_org), role="buyer", bypass=False)
            assert db.query(DeveloperKey).filter_by(organization_id=uuid.UUID(org)).count() == 0
            assert db.query(DeveloperRequest).filter_by(organization_id=uuid.UUID(org)).count() == 0


def test_rate_limit_and_expiration(monkeypatch):
    app.state.security_runtime.rate_limiter.reset()
    settings = get_settings()
    monkeypatch.setattr(settings, "DEVELOPER_KEY_REQUESTS_PER_MINUTE", 1)
    with TestClient(app) as client:
        owner, org = register(client)
        app_id = create_app(client, owner)
        key_id, raw = issue(client, owner, app_id, ["marketplace:read"])
        headers = {"X-API-Key": raw}
        assert client.get("/api/partner/v1/products", headers=headers).status_code == 200
        limited = client.get("/api/partner/v1/products", headers=headers)
        assert limited.status_code == 429 and "retry-after" in limited.headers
        with get_admin_session() as db:
            db.get(DeveloperKey, uuid.UUID(key_id)).expires_at = now() - timedelta(seconds=1)
            db.commit()
        assert client.get("/api/partner/v1/products", headers=headers).status_code == 401
        monkeypatch.setattr(settings, "DEVELOPER_KEY_REQUESTS_PER_MINUTE", 60)
        assert client.put("/api/v1/developer/limits", headers=owner, json={"requests_per_minute": 1}).status_code == 200
        _, second = issue(client, owner, app_id, ["marketplace:read"])
        assert client.get("/api/partner/v1/products", headers={"X-API-Key": second}).status_code == 429


def test_local_webhook_signature_and_replay():
    secret = b"x" * 32
    body = b'{"event":"synthetic"}'
    signature = sign(secret, "evt_1", 1000, body)
    seen = set()
    def consume(event):
        if event in seen:
            return False
        seen.add(event)
        return True
    assert not verify(secret, "evt_1", 1000, b"changed", signature, consume, current_time=1000)
    assert not verify(secret, "evt_1", 1000, body, signature, consume, current_time=1400)
    assert verify(secret, "evt_1", 1000, body, signature, consume, current_time=1000)
    assert not verify(secret, "evt_1", 1000, body, signature, consume, current_time=1000)

