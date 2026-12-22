"""Synthetic offline tests for ASK model preparation and inspection."""

import hashlib

import httpx
import pytest

from app.trade_ai.ask.ollama_client import DEFAULT_ASK_OLLAMA_MODEL, OllamaChatClient
from app.trade_ai.ask.ollama_model import (
    inspect_local_model,
    prepare_gguf,
    validate_local_name,
    validate_loopback_url,
)


def test_prepare_checks_header_and_digest(tmp_path):
    path = tmp_path / "merged model.gguf"
    content = b"GGUF" + (3).to_bytes(4, "little") + b"synthetic"
    path.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    assert prepare_gguf(path, digest) == f'FROM "{path.resolve().as_posix()}"\n'
    with pytest.raises(ValueError, match="mismatch"):
        prepare_gguf(path, "0" * 64)
    path.write_bytes(b"not a model")
    with pytest.raises(ValueError, match="header"):
        prepare_gguf(path, digest)


def test_prepare_rejects_non_single_file_paths(tmp_path):
    path = tmp_path / "model[1].gguf"
    path.write_bytes(b"GGUF" + (2).to_bytes(4, "little"))
    with pytest.raises(ValueError, match="Path"):
        prepare_gguf(path, "0" * 64)
    with pytest.raises(ValueError):
        prepare_gguf(tmp_path, "0" * 64)
    shard = tmp_path / "model-00001-of-00002.gguf"
    shard.write_bytes(b"GGUF" + (3).to_bytes(4, "little"))
    with pytest.raises(ValueError, match="Split"):
        prepare_gguf(shard, "0" * 64)


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:11434", "http://example.com", "http://127.0.0.1@evil.test",
    "http://127.0.0.1/path", "http://localhost:0", "http://localhost?x=1",
])
def test_reject_non_loopback_urls(url):
    with pytest.raises(ValueError):
        validate_loopback_url(url)


@pytest.mark.parametrize("name", ["qwen2.5", "org/model:tag", "model:cloud", "model:latest-cloud", "../x:tag"])
def test_reject_nonlocal_names(name):
    with pytest.raises(ValueError):
        validate_local_name(name)


def test_inspection_only_reads_metadata_and_checks_digest():
    requests = []
    digest = "a" * 64

    def handler(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "agri:test", "digest": digest}]})
        assert request.content == b'{"model":"agri:test"}'
        return httpx.Response(200, json={"capabilities": ["completion"]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = inspect_local_model(client, "http://127.0.0.1:11434", "agri:test", digest)
    assert requests == [("GET", "/api/tags"), ("POST", "/api/show")]
    assert result["manifest_sha256"] == digest
    assert result["inference_tested"] is False


@pytest.mark.parametrize("case", ["missing", "digest", "remote", "bad_tags", "redirect"])
def test_inspection_fails_closed(case):
    def handler(request):
        if case == "redirect":
            return httpx.Response(302, headers={"location": "http://example.com"})
        if request.url.path == "/api/tags":
            if case == "bad_tags":
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"models": [
                {"name": "other:test" if case == "missing" else "agri:test", "digest": "a" * 64}
            ]})
        return httpx.Response(200, json={"remote_host": "https://example.com"} if case == "remote" else {})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises((ValueError, httpx.HTTPError)):
            inspect_local_model(client, "http://localhost:11434", "agri:test", "b" * 64 if case == "digest" else None)


def test_existing_config_and_explicit_selection_do_not_substitute_models(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)
    client = OllamaChatClient()
    assert client.default_model == DEFAULT_ASK_OLLAMA_MODEL == "llama3.2:3b"
    monkeypatch.setattr(client, "list_installed_models", lambda: (
        True, [{"name": "llama3.2:3b"}, {"name": "agri:test"}], None
    ))
    assert client.resolve_model() == "llama3.2:3b"
    assert client.resolve_model("agri:test") == "agri:test"
    assert client.resolve_model("missing:test") is None
    monkeypatch.setenv("OLLAMA_MODEL", "agri:test")
    configured = OllamaChatClient()
    monkeypatch.setattr(configured, "list_installed_models", client.list_installed_models)
    assert configured.resolve_model() == "agri:test"


def test_disabled_client_does_not_contact_ollama(monkeypatch):
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "true")
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: pytest.fail("unexpected network"))
    assert OllamaChatClient().resolve_model("agri:test") is None
