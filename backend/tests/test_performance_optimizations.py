from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

from fastapi.testclient import TestClient
from test_ask_api import _register

from app.core.database import AdminSessionLocal, admin_engine, set_rls_context
from app.main import app
from app.models import AskMessage
from app.services.performance_metrics import record_request, snapshot
from app.services.public_catalog_cache import PublicCatalogCache, anonymous_catalog_key, public_catalog_cache


def test_cache_generation_expiry_and_private_requests(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("app.services.public_catalog_cache.monotonic", lambda: clock[0])
    cache = PublicCatalogCache(ttl_seconds=5, max_entries=2)
    _, generation = cache.lookup("a")
    cache.store("a", "public", generation)
    assert cache.lookup("a")[0] == "public"
    cache.invalidate()
    cache.store("a", "stale", generation)
    assert cache.lookup("a")[0] is None
    _, generation = cache.lookup("b")
    cache.store("b", "public", generation)
    clock[0] += 6
    assert cache.lookup("b")[0] is None
    request = SimpleNamespace(headers={"authorization": "Bearer private"}, url=SimpleNamespace(query="", path="/products"))
    assert anonymous_catalog_key(request, None, None) is None
    request.headers = {}
    assert anonymous_catalog_key(request, object(), None) is None


def test_commit_invalidates_public_cache():
    from sqlalchemy.orm import Session

    _, generation = public_catalog_cache.lookup("test")
    public_catalog_cache.store("test", "public", generation)
    with Session() as db:
        db.commit()
    assert public_catalog_cache.lookup("test")[0] is None


def test_cached_company_contacts_respect_withdrawal(monkeypatch):
    from sqlalchemy import text, update

    from app.models import Company

    stored = []
    original_store = public_catalog_cache.store

    def capture_store(key, value, generation):
        stored.append(value)
        original_store(key, value, generation)

    monkeypatch.setattr(public_catalog_cache, "store", capture_store)
    with TestClient(app) as client:
        user = _register(client, org_type="supplier")
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user['access_token']}"}).json()
        org_id = UUID(me["org"]["id"])
        with AdminSessionLocal() as db:
            set_rls_context(db, role="system", bypass=True)
            db.execute(update(Company).where(Company.organization_id == org_id).values(
                moderation_status="approved", show_contact_publicly=True,
                public_contact_email="public@example.com", public_contact_phone="+1234567890",
            ))
            db.commit()
        url = f"/api/v1/companies?q={me['org']['name']}"
        first = client.get(url)
        assert first.status_code == 200
        assert first.json()["items"][0]["public_contact_email"] == "public@example.com"
        assert stored and "public@example.com" not in stored[-1] and "+1234567890" not in stored[-1]
        # A direct connection simulates a commit in another process without invalidating this cache.
        with admin_engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.bypass_rls', 'true', true)"))
            conn.execute(update(Company).where(Company.organization_id == org_id).values(show_contact_publicly=False))
        second = client.get(url)
        assert second.status_code == 200
        assert second.json()["items"][0]["public_contact_email"] is None
        assert second.json()["items"][0]["public_contact_phone"] is None


def test_message_pages_are_stable_and_tenant_scoped():
    with TestClient(app) as client:
        first, other = _register(client), _register(client)
        headers = {"Authorization": f"Bearer {first['access_token']}"}
        other_headers = {"Authorization": f"Bearer {other['access_token']}"}
        response = client.post("/api/ask/conversations", json={"title": "Paging test"}, headers=headers)
        assert response.status_code == 201
        conversation = response.json()["id"]
        with AdminSessionLocal() as db:
            set_rls_context(db, role="system", bypass=True)
            from app.models import AskConversation
            conv = db.get(AskConversation, UUID(conversation))
            for n in range(7):
                db.add(AskMessage(conversation_id=conv.id, organization_id=conv.organization_id,
                                  role="user", content=str(n), created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)))
            db.commit()
        url = f"/api/ask/conversations/{conversation}/messages"
        page = client.get(url, params={"limit": 3}, headers=headers).json()
        second = client.get(url, params={"limit": 3, "before": page[0]["id"]}, headers=headers).json()
        last = client.get(url, params={"limit": 3, "before": second[0]["id"]}, headers=headers).json()
        assert len(page) == len(second) == 3 and len(last) == 1
        assert len({m["id"] for m in page + second + last}) == 7
        assert client.get(url, params={"limit": 3}, headers=other_headers).status_code == 404
        assert client.get(url, params={"limit": 0}, headers=headers).status_code == 422
        assert client.get("/api/v1/admin/performance", headers=headers).status_code == 403
        for n in range(3):
            assert client.post("/api/ask/conversations", json={"title": f"Paging {n}"}, headers=headers).status_code == 201
        first_page = client.get("/api/ask/conversations", params={"limit": 2}, headers=headers).json()
        next_page = client.get("/api/ask/conversations", params={"limit": 2, "offset": 2}, headers=headers).json()
        assert len({c["id"] for c in first_page + next_page}) == 4


def test_metrics_use_route_templates_only():
    record_request("GET", "/api/ask/conversations/{conversation_id}", 200, 12)
    metrics = snapshot()
    assert any(r["route"] == "/api/ask/conversations/{conversation_id}" for r in metrics["requests"])
    assert "database_pool" in metrics


def test_public_catalog_cache_respects_remote_redis_generation_and_skips_stale_writes(monkeypatch):
    state = {"gen": 1, "gen_calls": 0, "sets": []}
    fake_settings = SimpleNamespace(
        CACHE_ENABLED=True,
        REDIS_URL="rediss://example.invalid:6379/0",
        PUBLIC_CATALOG_CACHE_TTL_SECONDS=60,
    )
    monkeypatch.setattr("app.services.public_catalog_cache.get_settings", lambda: fake_settings)

    def fake_get_gen(_ns):
        state["gen_calls"] += 1
        return state["gen"]

    monkeypatch.setattr("app.services.public_catalog_cache.cache_get_generation", fake_get_gen)
    monkeypatch.setattr("app.services.public_catalog_cache.cache_get", lambda _k: None)
    monkeypatch.setattr(
        "app.services.public_catalog_cache.cache_set",
        lambda k, v, ttl_seconds: state["sets"].append((k, v, ttl_seconds)) or True,
    )

    cache = PublicCatalogCache(ttl_seconds=30, max_entries=8)
    _, gen1 = cache.lookup("k1")
    cache.store("k1", "v1", gen1)
    assert cache.lookup("k1")[0] == "v1"
    assert len(state["sets"]) == 1

    # Simulate another worker bumping Redis generation: local fallback entry must miss.
    state["gen"] = 2
    assert cache.lookup("k1")[0] is None

    # Stale in-flight store with old redis_gen must not write to Redis.
    cache.store("k1", "stale-remote", gen1)
    assert len(state["sets"]) == 1

    # Local invalidate before store must also skip Redis write.
    _, gen2 = cache.lookup("k2")
    cache.invalidate()
    cache.store("k2", "stale-local", gen2)
    assert len(state["sets"]) == 1

    # When CACHE_ENABLED is False, Redis generation lookup is never called even if REDIS_URL is set.
    fake_settings.CACHE_ENABLED = False
    before = state["gen_calls"]
    cache.lookup("k3")
    assert state["gen_calls"] == before
