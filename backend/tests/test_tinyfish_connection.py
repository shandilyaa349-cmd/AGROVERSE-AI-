"""Exercise the explicit connection test with a fake provider and no network."""

from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import ask
from app.core.config import get_settings
from app.core.security import get_current_auth, get_rls_db
from app.trade_ai.ask.tinyfish_client import TinyFishProviderError


def test_connection_requires_admin_confirmation_and_server_policy(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    calls = []

    class FakeTinyFish:
        configured = True

        def search(self, request):
            calls.append(request.query)
            raise TinyFishProviderError("sensitive upstream text", status_code=429)

    monkeypatch.setattr(ask, "TinyFishClient", FakeTinyFish)
    monkeypatch.setattr(ask, "reserve_research", lambda *args: None)
    monkeypatch.setattr(ask, "record_audit_log", lambda *args, **kwargs: None)
    auth = SimpleNamespace(role="buyer", user_id=uuid4(), org_id=uuid4())
    app = FastAPI()
    app.include_router(ask.router)
    app.dependency_overrides[get_current_auth] = lambda: auth
    app.dependency_overrides[get_rls_db] = lambda: SimpleNamespace(commit=lambda: None)
    client = TestClient(app)
    path = "/api/ask/providers/tinyfish/test-connection"
    assert client.post(path, json={"confirm_external_request": True}).status_code == 403
    auth.role = "admin"
    assert client.post(path, json={}).status_code == 400
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    assert client.post(path, json={"confirm_external_request": True}).status_code == 403
    assert calls == []
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    response = client.post(path, json={"confirm_external_request": True})
    assert response.json() == {"status": "failed", "error_category": "rate_limited"}
    assert calls == ["agricultural trade public information"]
