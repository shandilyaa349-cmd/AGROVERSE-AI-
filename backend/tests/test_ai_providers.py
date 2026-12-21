"""Synthetic provider contracts and organization isolation. No live inference."""
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import ai_providers as ai


@pytest.mark.parametrize("streaming", [False, True])
def test_ollama_qwen_disables_thinking_for_answer_text(monkeypatch, streaming):
    captured = []
    monkeypatch.setattr(ai, "base_url", lambda *args: "http://127.0.0.1:11434")

    def request(method, url, key, **kwargs):
        if url.endswith("/api/show"):
            return httpx.Response(200, json={})
        captured.append(kwargs["json"])
        return httpx.Response(200, json={"message": {"content": "Rice."}, "eval_count": 2})

    monkeypatch.setattr(ai, "request", request)
    if streaming:
        original = httpx.Client

        def handle(req):
            captured.append(json.loads(req.content))
            return httpx.Response(200, text='{"message":{"content":"Rice."},"done":true}\n')

        transport = httpx.MockTransport(handle)
        monkeypatch.setattr(ai.httpx, "Client", lambda **kw: original(transport=transport, **kw))
        answer, _ = ai.stream_chat("ollama", "http://127.0.0.1:11434", "", "qwen3:4b",
                                   [{"role": "system", "content": "Answer"}], 100, lambda _: None)
    else:
        answer, _ = ai._generate("ollama", "qwen3:4b", None, "", "Rice?", "Answer", 100, None, [])
    assert answer == "Rice."
    assert captured[0]["think"] is False


def register(client):
    tag = uuid.uuid4().hex
    response = client.post("/api/v1/auth/register", json={
        "email": tag + "@providers.example", "password": "SyntheticProviders#2026",
        "full_name": "Synthetic Owner", "org_name": "Synthetic " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_provider_settings_vault_isolation_and_selection(monkeypatch):
    import app.api.v1.ai_providers as routes
    monkeypatch.setattr(routes, "catalog", lambda *args: [{"id": "synthetic/chat", "name": "Synthetic", "vision": True}])
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, other = register(client), register(client)
        url = "/api/v1/ai-providers"
        body = {"enabled": True, "model": "synthetic/chat", "api_key": "synthetic-secret-value"}
        response = client.put(url + "/groq", headers=owner, json=body)
        assert response.status_code == 200, response.text
        assert "synthetic-secret-value" not in response.text
        assert response.json()["status"] == "not_tested"
        assert client.post(url + "/groq/test", headers=owner).json()["status"] == "connected"
        assert client.put(url + "/groq", headers=owner,
                          json={"enabled": True, "model": "synthetic/other"}).json()["status"] == "model_unavailable"
        assert client.put(url + "/groq", headers=owner,
                          json={"enabled": True, "model": "synthetic/chat"}).json()["status"] == "connected"
        assert client.get(url, headers=other).json()["providers"][1]["configured"] is False
        assert client.post(url + "/groq/test", headers=other).status_code == 409
        assert "synthetic-secret-value" not in client.get(url, headers=owner).text
        conversation = client.post("/api/ask/conversations", headers=owner, json={"title": "Synthetic"}).json()["id"]
        message = {"content": "Summarize rice trade", "extra_params": {
            "selected_provider": "groq", "selected_model": "synthetic/chat"}}
        endpoint = "/api/ask/conversations/" + conversation + "/messages"
        assert client.post(endpoint, headers=owner, json=message).status_code == 422
        monkeypatch.setattr(get_settings(), "ASK_ALLOW_PAID_PROVIDERS", True)
        monkeypatch.setattr(get_settings(), "ASK_CLOUD_MAX_USD_PER_1K_TOKENS", 0.001)
        message["extra_params"].update(cloud_consent=True, cloud_budget_usd=0.5, policy_mode="cloud_authorized",
                                       data_class="synthetic")
        assert client.post(endpoint, headers=owner, json=message).status_code == 201
        message["extra_params"]["selected_model"] = "other/model"
        assert client.post(endpoint, headers=owner, json=message).status_code == 422
        assert client.put(url + "/ollama", headers=owner, json={"base_url": "http://169.254.169.254"}).status_code == 422
        assert client.put(url + "/groq", headers=owner, json={**body, "remove_key": True}).status_code == 422


@pytest.mark.parametrize("provider", ["groq", "gemini", "nvidia", "openrouter", "openai", "anthropic", "ollama"])
def test_stream_contract(monkeypatch, provider):
    if provider == "ollama":
        lines = [json.dumps({"message": {"content": "Rice"}, "done": False}),
                 json.dumps({"message": {"content": "."}, "done": True, "eval_count": 2})]
    elif provider == "anthropic":
        lines = ["data: " + json.dumps({"type": "content_block_delta", "delta": {"text": "Rice."}}),
                 'data: {"type":"message_stop"}']
    else:
        lines = ["data: " + json.dumps({"choices": [{"delta": {"content": "Rice."}, "finish_reason": "stop"}]}),
                 "data: [DONE]"]
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text="\n".join(lines)))
    original = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kw: original(transport=transport, **kw))
    deltas = []
    answer, _ = ai.stream_chat(provider, "https://example.test", "synthetic", "synthetic/chat",
                               [{"role": "system", "content": "Evidence"}, {"role": "user", "content": "Rice"}],
                               100, deltas.append)
    assert answer == "Rice."
    assert "".join(deltas) == "Rice."


def test_stream_failure_and_local_url_guard(monkeypatch):
    original = httpx.Client
    transport = httpx.MockTransport(lambda req: httpx.Response(429))
    monkeypatch.setattr(ai.httpx, "Client", lambda **kw: original(transport=transport, **kw))
    with pytest.raises(ai.ProviderError, match="rate_limited"):
        ai.stream_chat("groq", "https://example.test", "synthetic", "test", [], 100, lambda _: None)
    for url in ("http://127.0.0.1@evil.example", "http://169.254.169.254", "https://example.org"):
        with pytest.raises(ai.ProviderError, match="invalid_local_url"):
            ai.validate_local_url(url)


def test_openrouter_catalog_requires_key_verification(monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "credential", lambda *args: "synthetic-key")

    def request(method, url, key, **kwargs):
        calls.append(url)
        if url.endswith("/key"):
            raise ai.ProviderError("invalid_credentials")
        return httpx.Response(200, json={"data": [{"id": "synthetic/model"}]})

    monkeypatch.setattr(ai, "request", request)
    with pytest.raises(ai.ProviderError, match="invalid_credentials"):
        ai.catalog(None, uuid.uuid4(), "openrouter", None)
    assert calls == ["https://openrouter.ai/api/v1/key"]


def test_cost_limit_rejects_before_provider_request(monkeypatch):
    import app.services.ai_routing as routing
    from app.services.ai_routing import RoutingConfig
    monkeypatch.setattr(routing, "config_for", lambda *args: RoutingConfig(allow_private_cloud=True))
    class Row:
        provider = "groq"
    monkeypatch.setattr(ai, "resolve_selection", lambda *args: Row())
    monkeypatch.setattr(get_settings(), "ASK_CLOUD_MAX_USD_PER_1K_TOKENS", 1.0)
    monkeypatch.setattr(get_settings(), "ASK_MAX_ESTIMATED_COST_USD", 0.5)
    monkeypatch.setattr(ai, "reserve_call", lambda *args: pytest.fail("must not reserve or call"))
    with pytest.raises(ai.ProviderError, match="cost_limit"):
        ai.complete(None, uuid.uuid4(), "groq", "synthetic", True, "Synthetic evidence", cloud_budget_usd=0.01)


def test_selected_model_runs_in_ask_with_private_document(monkeypatch):
    import base64
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)

    import app.api.v1.ai_providers as routes
    from app.core.database import db_session_with_rls
    from app.core.security import decode_jwt_token
    from app.models import ResearchJob
    from app.services.ask_store import execute_ask_job

    monkeypatch.setattr(routes, "catalog", lambda *args: [{"id": "synthetic-local", "name": "Synthetic", "vision": False}])
    calls = []
    def generate(provider, model, row, key, prompt, system, tokens, on_delta, images):
        calls.append((provider, model, prompt, images))
        on_delta("The synthetic document records 100 tonnes.")
        return "The synthetic document records 100 tonnes.", 12
    monkeypatch.setattr(ai, "_generate", generate)
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", False)
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        headers = register(client)
        token = headers["Authorization"].split()[1]
        claims = decode_jwt_token(token, expected_type="access")
        assert client.put("/api/v1/ai-providers/ollama", headers=headers,
                          json={"enabled": True, "model": "synthetic-local", "reviewed_vision": True}).status_code == 200
        assert client.post("/api/v1/ai-providers/ollama/test", headers=headers).json()["status"] == "connected"
        doc = client.post("/api/ask/documents", headers=headers, files={"file": (
            "synthetic.txt", b"Synthetic rice order quantity: 100 tonnes.", "text/plain")})
        assert doc.status_code == 201
        conv = client.post("/api/ask/conversations", headers=headers, json={"title": "Synthetic"}).json()["id"]
        message = client.post("/api/ask/conversations/" + conv + "/messages", headers=headers, json={
            "content": "What quantity is in the document?", "attachments": [{"document_id": doc.json()["id"]}],
            "extra_params": {"selected_provider": "ollama", "selected_model": "synthetic-local"}})
        assert message.status_code == 201, message.text
        job_id = uuid.UUID(message.json()["job"]["id"])
        org_id, user_id = uuid.UUID(claims["org_id"]), uuid.UUID(claims["sub"])
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=claims["role"]) as db:
            job = db.get(ResearchJob, job_id)
            execute_ask_job(db, job=job, org_id=org_id, user_id=user_id, role=claims["role"])
        result = client.get("/api/ask/jobs/" + str(job_id), headers=headers).json()
        assert result["provider_used"] == "ollama:synthetic-local"
        assert calls and calls[0][:2] == ("ollama", "synthetic-local")
        assert "100 tonnes" in calls[0][2]
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
        image = client.post("/api/ask/documents", headers=headers, files={"file": ("sample.png", png, "image/png")})
        assert image.status_code == 201, image.text
        attachment = [{"document_id": image.json()["id"]}]
        endpoint = "/api/ask/conversations/" + conv + "/messages"
        assert client.post(endpoint, headers=headers, json={"content": "Describe this image", "attachments": attachment}).status_code == 422
        response = client.post(endpoint, headers=headers, json={"content": "Describe this image", "attachments": attachment,
            "extra_params": {"selected_provider": "ollama", "selected_model": "synthetic-local"}})
        assert response.status_code == 201, response.text
        image_job = uuid.UUID(response.json()["job"]["id"])
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=claims["role"]) as db:
            execute_ask_job(db, job=db.get(ResearchJob, image_job), org_id=org_id, user_id=user_id, role=claims["role"])
        assert calls[-1][3] == [("image/png", png)]


def test_selected_listings_respect_moderation_and_membership():
    from app.core.database import db_session_with_rls
    from app.core.security import decode_jwt_token
    from app.models import Company, Product, SavedLead
    from app.services.ask_listings import listing_summary, selected_listings, shortlisted_listings

    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, other = register(client), register(client)
        def identity(headers):
            claims = decode_jwt_token(headers["Authorization"].split()[1], expected_type="access")
            return uuid.UUID(claims["org_id"]), uuid.UUID(claims["sub"]), claims["role"]
        org, user, role = identity(owner)
        other_org, other_user, other_role = identity(other)
        def create(org_id, user_id, user_role, title):
            with db_session_with_rls(user_id=user_id, org_id=org_id, role=user_role) as db:
                company = db.query(Company).filter_by(organization_id=org_id).one()
                product = Product(company_id=company.id, organization_id=org_id, title=title,
                    slug=uuid.uuid4().hex, category_slug="rice", hs_code="100630",
                    origin_country="India", moderation_status="pending", is_demo=True)
                db.add(product)
                db.flush()
                return product.id
        own_id = create(org, user, role, "Synthetic own rice")
        private_id = create(other_org, other_user, other_role, "Synthetic private rice")
        with db_session_with_rls(user_id=user, org_id=org, role=role) as db:
            context, citations = selected_listings(db, org, user, [str(own_id), str(private_id)])
            assert "Synthetic own rice" in context and "Synthetic private rice" not in context
            assert len(citations) == 1 and citations[0]["url"] == f"/products/{own_id}"
            assert "demo" in listing_summary(context)
            assert selected_listings(db, org, other_user, [str(own_id)]) == ("", [])
            db.add(SavedLead(organization_id=org, user_id=user, target_type="product", target_id=own_id))
            db.add(SavedLead(organization_id=org, user_id=user, target_type="product", target_id=private_id))
            db.commit()
            saved, sources = shortlisted_listings(db, org, user)
            assert "Synthetic own rice" in saved and "Synthetic private rice" not in saved
            assert len(sources) == 1
            assert shortlisted_listings(db, org, other_user) == ("", [])


def test_cloud_selection_requires_explicit_cloud_policy(monkeypatch):
    import app.services.ai_routing as routing
    from app.services.ai_routing import RoutingConfig
    monkeypatch.setattr(routing, "config_for", lambda *args: RoutingConfig(allow_private_cloud=True))
    monkeypatch.setattr(ai, "resolve_selection", lambda *args: None)
    org = uuid.uuid4()
    selection = {"selected_provider": "groq", "selected_model": "synthetic", "cloud_consent": True,
                 "cloud_budget_usd": 0.01}
    with pytest.raises(ai.ProviderError, match="local_only_policy"):
        ai.validate_request_selection(None, org, {**selection, "policy_mode": "local_only"})
    ai.validate_request_selection(None, org, {**selection, "policy_mode": "cloud_authorized"})
