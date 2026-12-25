import uuid

from app.services.ai_providers import catalog


def test_ollama_chat_catalog_excludes_embedding_models(monkeypatch):
    import httpx

    names = ["all-minilm:latest", "nomic-embed-text:latest", "qwen2.5:3b"]
    response = httpx.Response(200, json={"models": [{"name": name} for name in names]})
    monkeypatch.setattr("app.services.ai_providers.request", lambda *args, **kwargs: response)
    models = catalog(None, uuid.uuid4(), "ollama", None)
    assert [model["id"] for model in models] == ["qwen2.5:3b"]
