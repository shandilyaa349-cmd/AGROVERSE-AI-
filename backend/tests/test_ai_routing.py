"""Local synthetic routing, recovery, budget and comparison tests."""
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.services import ai_providers as ai
from app.services.ai_routing import ProviderError, RoutingConfig, reserve_budget, run_with_recovery


def register(client):
    tag = uuid.uuid4().hex
    response = client.post("/api/v1/auth/register", json={"email": tag + "@routing.example",
        "password": "SyntheticRouting#2026", "full_name": "Synthetic Owner", "org_name": "Synthetic " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def identity(headers):
    claims = decode_jwt_token(headers["Authorization"].split()[1], expected_type="access")
    return uuid.UUID(claims["org_id"]), uuid.UUID(claims["sub"]), claims["role"]


def test_recovery_is_bounded_and_never_replays_stream():
    calls = []
    def fail(key, delta):
        calls.append(key)
        if key == "ollama|one":
            raise ProviderError("timeout")
        return "ok"
    result, used = run_with_recovery("ollama|one", ["ollama|two"], RoutingConfig(retry_limit=1), fail)
    assert (result, used) == ("ok", "ollama|two")
    assert calls == ["ollama|one", "ollama|one", "ollama|two"]
    calls.clear()
    def partial(key, delta):
        calls.append(key)
        delta("partial")
        raise ProviderError("network_error")
    import pytest
    with pytest.raises(ProviderError):
        run_with_recovery("ollama|one", ["ollama|two"], RoutingConfig(retry_limit=2), partial, lambda _: None)
    assert calls == ["ollama|one"]


def test_routing_comparison_and_isolation(monkeypatch):
    import app.api.v1.ai_providers as routes
    monkeypatch.setattr(routes, "catalog", lambda *args: [
        {"id": "local-one", "vision": True, "context_length": 8000},
        {"id": "local-two", "vision": False, "context_length": 16000}])
    calls = []
    def generate(provider, model, row, key, prompt, system, tokens, on_delta, images):
        calls.append(model)
        return "Synthetic buyer demand is unconfirmed [1].", 12
    monkeypatch.setattr(ai, "_generate", generate)
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, other = register(client), register(client)
        base = "/api/v1/ai-routing"
        assert client.put("/api/v1/ai-providers/ollama", headers=owner,
                          json={"enabled": True, "model": "local-one"}).status_code == 200
        assert client.post("/api/v1/ai-providers/ollama/test", headers=owner).status_code == 200
        policy = client.get(base + "/policy", headers=owner).json()["config"]
        policy.update(default_model="ollama|local-one", fallbacks=["ollama|local-two"],
                      custom_order=["ollama|local-two"], comparison_enabled=True)
        assert client.put(base + "/policy", headers=owner, json=policy).status_code == 200
        preview = client.post(base + "/preview", headers=owner, json={
            "routing": {"profile": "custom", "allow_fallback": True}}).json()
        assert preview["selected"] == "ollama|local-two"
        assert preview["fallbacks"] == []
        body = {"request_key": str(uuid.uuid4()), "fixture": "rice",
                "models": ["ollama|local-one", "ollama|local-two"], "approved": True}
        assert client.post(base + "/comparisons", headers=other, json=body).status_code == 403
        response = client.post(base + "/comparisons", headers=owner, json=body)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["status"] == "completed" and len(calls) == 2
        assert client.post(base + "/comparisons", headers=owner, json=body).json()["id"] == result["id"]
        assert len(calls) == 2
        assert client.put(base + "/comparisons/" + result["id"], headers=owner,
                          json={"preferred": "ollama|local-one"}).status_code == 200
        assert client.get(base + "/comparisons", headers=other).json() == []
        assert client.put(base + "/comparisons/" + result["id"], headers=other, json={}).status_code == 404
        assert client.delete(base + "/comparisons/" + result["id"], headers=other).status_code == 404
        health = client.get(base + "/health", headers=owner).json()["providers"]
        assert next(row for row in health if row["provider"] == "ollama")["last_success"]
        usage = client.get(base + "/usage", headers=owner).json()["rows"]
        assert sum(r["requests"] for r in usage) == 2
        assert client.get(base + "/usage", headers=other).json()["rows"] == []
        assert client.delete(base + "/comparisons/" + result["id"], headers=owner).status_code == 204
        assert client.get(base + "/comparisons", headers=owner).json() == []


def test_concurrent_reservations_and_cloud_denial(monkeypatch):
    import pytest

    import app.api.v1.ai_providers as routes
    monkeypatch.setattr(routes, "catalog", lambda *args: [{"id": "local", "vision": False}])
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner = register(client)
        org, user, role = identity(owner)
        client.put("/api/v1/ai-providers/ollama", headers=owner, json={"enabled": True, "model": "local"})
        client.post("/api/v1/ai-providers/ollama/test", headers=owner)
        cfg = client.get("/api/v1/ai-routing/policy", headers=owner).json()["config"]
        cfg.update(daily_requests=1, daily_research_requests=1)
        assert client.put("/api/v1/ai-routing/policy", headers=owner, json=cfg).status_code == 200
        def reserve(_):
            try:
                reserve_budget(org, "ollama", "local", "research", None, 0)
                return True
            except ProviderError:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert sum(pool.map(reserve, range(4))) == 1
        with pytest.raises(ProviderError):
            reserve_budget(org, "groq", "synthetic", "chat", 0.01, 0.1)
        with db_session_with_rls(user_id=user, org_id=org, role=role) as db:
            with pytest.raises(ProviderError, match="private_cloud_denied"):
                ai.complete(db, org, "groq", "synthetic", True, "Private data", cloud_budget_usd=0.1)


def test_ask_and_trade_research_use_approved_fallback(monkeypatch):
    import app.api.v1.ai_providers as routes
    from app.models import ResearchJob
    from app.services.ask_store import execute_ask_job
    from app.trade_ai.ask.schemas import FetchResponse, FetchUrlResult, SearchResponse, SearchResultItem

    def synthetic_search(self, request):
        return SearchResponse(query=request.query, provider_used="synthetic", results=[
            SearchResultItem(title="Synthetic rice record", url="https://fixture.invalid/rice",
                             snippet="Synthetic India–UAE rice record: 120 tonnes.", source_provider="synthetic")
        ])

    monkeypatch.setattr("app.trade_ai.ask.orchestrator.SearchProvider.search", synthetic_search)

    monkeypatch.setattr(routes, "catalog", lambda *args: [
        {"id": "first", "vision": False}, {"id": "second", "vision": False}])
    def synthetic_fetch(self, request):
        return FetchResponse(results=[FetchUrlResult(
            url=url, ok=True, content="Synthetic India–UAE rice trade record: 120 tonnes."
        ) for url in request.urls])

    monkeypatch.setattr("app.trade_ai.ask.orchestrator.FetchProvider.fetch_batch", synthetic_fetch)
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(get_settings(), "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)
    calls = []
    def generate(provider, model, row, key, prompt, system, tokens, on_delta, images):
        calls.append(model)
        if model == "first":
            raise ProviderError("timeout")
        if on_delta:
            on_delta("Synthetic evidence summary.")
        return "Synthetic evidence summary.", 10
    monkeypatch.setattr(ai, "_generate", generate)
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner = register(client)
        org, user, role = identity(owner)
        client.put("/api/v1/ai-providers/ollama", headers=owner, json={"enabled": True, "model": "first"})
        client.post("/api/v1/ai-providers/ollama/test", headers=owner)
        cfg = client.get("/api/v1/ai-routing/policy", headers=owner).json()["config"]
        cfg.update(default_model="ollama|first", fallbacks=["ollama|second"])
        client.put("/api/v1/ai-routing/policy", headers=owner, json=cfg)
        for market in (False, True):
            conv = client.post("/api/ask/conversations", headers=owner, json={"title": "Synthetic"}).json()["id"]
            res = client.post(f"/api/ask/conversations/{conv}/messages", headers=owner, json={
                "content": "Summarize the India UAE rice trade evidence", "mode": "research",
                "extra_params": {"routing": {"profile": "auto", "allow_fallback": True}, "market_workspace": market,
                                 "policy_mode": "auto_local_first", "web_consent": True}})
            assert res.status_code == 201, res.text
            job_id = uuid.UUID(res.json()["job"]["id"])
            with db_session_with_rls(user_id=user, org_id=org, role=role) as db:
                execute_ask_job(db, job=db.get(ResearchJob, job_id), org_id=org, user_id=user, role=role)
            job = client.get("/api/ask/jobs/" + str(job_id), headers=owner).json()
            assert job["provider_used"] == "ollama:second", job
            assert job["usage_summary_json"]["routing"]["fallback_used"] == "ollama:second"
        assert calls == ["first", "second", "first", "second"]


def test_cloud_budget_and_private_comparison_are_enforced(monkeypatch):
    import pytest

    import app.api.v1.ai_providers as routes

    monkeypatch.setattr(routes, "catalog", lambda *args: [{"id": "synthetic", "vision": False}])
    monkeypatch.setattr(get_settings(), "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setattr(get_settings(), "ASK_CLOUD_MAX_USD_PER_1K_TOKENS", 0.001)
    calls = []
    monkeypatch.setattr(ai, "_generate", lambda *args: (calls.append(args[1]) or "Synthetic result.", 10))
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner = register(client)
        org, _, _ = identity(owner)
        for provider in ("groq", "ollama"):
            client.put("/api/v1/ai-providers/" + provider, headers=owner, json={
                "enabled": True, "model": "synthetic", **({"api_key": "synthetic-key"} if provider == "groq" else {})})
            client.post("/api/v1/ai-providers/" + provider + "/test", headers=owner)
        cfg = client.get("/api/v1/ai-routing/policy", headers=owner).json()["config"]
        cfg.update(comparison_enabled=True, daily_budget_usd=0.01, monthly_budget_usd=0.02)
        client.put("/api/v1/ai-routing/policy", headers=owner, json=cfg)
        body = {"request_key": str(uuid.uuid4()), "fixture": None, "question": "Private rice question",
                "models": ["ollama|synthetic", "groq|synthetic"], "approved": True,
                "destinations": {"groq|synthetic": 0.01}}
        assert client.post("/api/v1/ai-routing/comparisons", headers=owner, json=body).status_code == 422
        assert not calls
        body.update(fixture="rice")
        response = client.post("/api/v1/ai-routing/comparisons", headers=owner, json=body)
        assert response.status_code == 200 and response.json()["status"] == "completed"
        assert calls == ["synthetic", "synthetic"]
        reserve_budget(org, "groq", "synthetic", "chat", 0.006, 0.01)
        with pytest.raises(ProviderError, match="daily_budget"):
            reserve_budget(org, "groq", "synthetic", "chat", 0.005, 0.01)


def test_structured_rfq_validation_uses_approved_fallback(monkeypatch):
    import app.api.v1.ai_providers as routes

    monkeypatch.setattr(routes, "catalog", lambda *args: [
        {"id": "first", "structured": True}, {"id": "second", "structured": True}])
    calls = []
    def generate(provider, model, *args):
        calls.append(model)
        return ("invalid JSON" if model == "first" else '{"description":"Synthetic rice RFQ."}', 10)
    monkeypatch.setattr(ai, "_generate", generate)
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner = register(client)
        client.put("/api/v1/ai-providers/ollama", headers=owner, json={"enabled": True, "model": "first"})
        client.post("/api/v1/ai-providers/ollama/test", headers=owner)
        policy = client.get("/api/v1/ai-routing/policy", headers=owner).json()["config"]
        policy.update(default_model="ollama|first", fallbacks=["ollama|second"])
        client.put("/api/v1/ai-routing/policy", headers=owner, json=policy)
        response = client.post("/api/v1/ai-providers/rfq-draft", headers=owner, json={
            "fields": {"title": "Basmati rice"}, "selection": {"routing": {"allow_fallback": True}}})
        assert response.status_code == 200, response.text
        assert response.json()["description"] == "Synthetic rice RFQ."
        assert calls == ["first", "second"]


def test_legacy_trade_paths_use_org_routing_and_metering(monkeypatch):
    import app.api.v1.ai_providers as routes

    monkeypatch.setattr(routes, "catalog", lambda *args: [{"id": "local"}])
    calls = []
    monkeypatch.setattr(ai, "_generate", lambda *args: (calls.append(args[1]) or "Synthetic draft.", 10))
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, other = register(client), register(client)
        client.put("/api/v1/ai-providers/ollama", headers=owner, json={"enabled": True, "model": "local"})
        client.post("/api/v1/ai-providers/ollama/test", headers=owner)
        response = client.post("/api/v1/rfq-assistance/description", headers=owner, json={"title": "Rice"})
        assert response.json()["provider"] == "ollama:local"
        response = client.post("/api/v1/rfq-assistance/description", headers=other, json={"title": "Rice"})
        assert response.json()["provider"] == "template"
        usage = client.get("/api/v1/ai-routing/usage", headers=owner).json()["rows"]
        assert [(r["type"], r["requests"]) for r in usage] == [("rfq", 1)]
        assert calls == ["local"]
