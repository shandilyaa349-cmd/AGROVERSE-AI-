"""Synthetic contracts for the isolated CPU embedding provider."""

import json
import sys
from types import SimpleNamespace

import pytest

from app.services import ask_embeddings
from app.trade_ai.ask import native_embeddings as native


@pytest.mark.parametrize("flag", ["1", " TRUE ", "yes"])
def test_disabled_ollama_fails_closed(monkeypatch, flag):
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", flag)
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(ASK_EMBEDDING_PROVIDER="ollama"))
    monkeypatch.setattr(ask_embeddings.httpx, "post", lambda *a, **kw: pytest.fail("network accessed"))
    with pytest.raises(ask_embeddings.EmbeddingProviderError, match="disabled"):
        ask_embeddings.embed_texts(["synthetic"])
    with pytest.raises(ask_embeddings.EmbeddingProviderError, match="disabled"):
        ask_embeddings.embedding_fingerprint()


@pytest.fixture
def local_model(tmp_path, monkeypatch):
    directory = tmp_path / "model"
    directory.mkdir()
    (directory / "weights.bin").write_bytes(b"synthetic weights")
    state = SimpleNamespace(loads=[], result=None, version="1")

    class Model:
        def __init__(self, *args, **kwargs):
            state.loads.append((args, kwargs))

        def get_sentence_embedding_dimension(self):
            return 768

        def encode(self, texts, **kwargs):
            assert kwargs["normalize_embeddings"] is True
            return state.result if state.result is not None else [
                SimpleNamespace(tolist=lambda: [0.25] * 768) for _ in texts
            ]

    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Model))
    monkeypatch.setattr(native.importlib.metadata, "version", lambda _: state.version)
    return directory, state


def test_cpu_model_identity_covers_artifacts_and_runtime(local_model):
    directory, state = local_model
    digest = native.model_directory_digest(directory)
    first = native.LocalSentenceEmbeddings(model_path=directory, artifact_sha256=digest)
    assert first.embed_texts(["rice"]) == [[0.25] * 768]
    assert state.loads[0][1] == {"device": "cpu", "local_files_only": True, "trust_remote_code": False,
                                 "model_kwargs": {"use_safetensors": True}}
    assert native.LocalSentenceEmbeddings(model_path=directory, artifact_sha256=digest).fingerprint == first.fingerprint
    state.version = "2"
    assert native.LocalSentenceEmbeddings(model_path=directory, artifact_sha256=digest).fingerprint != first.fingerprint
    (directory / "weights.bin").write_bytes(b"changed weights")
    with pytest.raises(ask_embeddings.EmbeddingProviderError, match="digest mismatch"):
        native.LocalSentenceEmbeddings(model_path=directory, artifact_sha256=digest)
    changed = native.LocalSentenceEmbeddings(model_path=directory,
                                             artifact_sha256=native.model_directory_digest(directory))
    assert changed.fingerprint != first.fingerprint


@pytest.mark.parametrize("result", [[], [SimpleNamespace(tolist=lambda: [0.0] * 768)],
                                    [SimpleNamespace(tolist=lambda: [float('nan')] * 768)]])
def test_invalid_cpu_vectors_fail_closed(local_model, result):
    directory, state = local_model
    adapter = native.LocalSentenceEmbeddings(model_path=directory,
                                              artifact_sha256=native.model_directory_digest(directory))
    state.result = result
    with pytest.raises(ask_embeddings.EmbeddingProviderError):
        adapter.embed_texts(["rice"])


def test_manifest_dispatches_without_legacy_fingerprint(local_model, tmp_path, monkeypatch):
    directory, _ = local_model
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"backend": "sentence_transformers", "model_path": directory.name,
                                   "artifact_sha256": native.model_directory_digest(directory)}))
    monkeypatch.setattr(native, "_configured", None)
    monkeypatch.setenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST", str(manifest))
    adapter = native.configured_embeddings()
    assert isinstance(adapter, native.LocalSentenceEmbeddings)
    assert len(adapter.fingerprint) == 64
    assert native.configured_embeddings() is adapter


def test_portable_retrieval_never_compares_other_spaces(monkeypatch):
    from app.services import ask_documents

    def chunk(fingerprint):
        return SimpleNamespace(id=fingerprint, organization_id="org", document_id="doc",
                               document=SimpleNamespace(organization_id="org", embedding_model=fingerprint),
                               page_number=1, location="page", content="synthetic", chunk_index=0,
                               embedding=[0.25] * 768)

    rows = [chunk("current"), chunk("other"), chunk(None)]

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return None

        def all(self):
            return rows

    db = SimpleNamespace(query=lambda *args: Query(),
                         get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="sqlite")))
    monkeypatch.setattr(ask_documents, "embed_texts", lambda _: [[0.25] * 768])
    monkeypatch.setattr(ask_documents, "embedding_fingerprint", lambda: "current")
    seen = []

    def rank(candidates, **kwargs):
        seen.extend(candidates)
        return []

    monkeypatch.setattr(ask_documents, "rank_document_chunks_hybrid", rank)
    ask_documents.retrieve_document_chunks(db, organization_id="org", document_ids=["doc"], query="rice")
    assert seen[0].embedding is not None
    assert seen[1].embedding is None
    assert seen[2].embedding is None
