"""Synthetic HTTP reindex and retrieval contracts using an in-memory database."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import ask
from app.models.ask import AskDocument, AskDocumentChunk
from app.services import ask_documents, ask_embeddings, document_intelligence
from app.trade_ai.ask import native_embeddings

CURRENT = "a" * 64
VECTOR = [1.0] + [0.0] * 767
OLD_VECTOR = [0.0, 1.0] + [0.0] * 766


@pytest.fixture
def rag_http(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    # Only the columns used by the RAG ORM are needed. This does not exercise PostgreSQL RLS.
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE ask_documents (
            id CHAR(32) PRIMARY KEY, organization_id CHAR(32), uploaded_by_user_id CHAR(32),
            stored_file_id CHAR(32), original_filename VARCHAR(255), language_hint VARCHAR(5),
            localized_titles TEXT, content_type VARCHAR(120), size_bytes INTEGER, status VARCHAR(20),
            embedding_model VARCHAR(64), created_at DATETIME)"""))
        conn.execute(text("""CREATE TABLE ask_document_chunks (
            id CHAR(32) PRIMARY KEY, organization_id CHAR(32), document_id CHAR(32),
            chunk_index INTEGER, page_number INTEGER, location VARCHAR(180), content TEXT,
            embedding TEXT)"""))
        conn.execute(text("""CREATE TABLE intelligence_documents (
            id CHAR(32) PRIMARY KEY, organization_id CHAR(32), owner_id CHAR(32), ask_document_id CHAR(32))"""))
    sessions = sessionmaker(bind=engine)
    org, other_org, owner, other_user = (uuid4() for _ in range(4))
    ids = [uuid4() for _ in range(3)]
    with sessions.begin() as db:
        for index, doc_id in enumerate(ids):
            tenant = other_org if index == 2 else org
            db.add(AskDocument(id=doc_id, organization_id=tenant, uploaded_by_user_id=owner,
                               stored_file_id=uuid4(), original_filename=f"synthetic-{index}.txt",
                               content_type="text/plain", size_bytes=10, status="ready",
                               embedding_model="b" * 64, created_at=datetime.now(UTC)))
            for part in range(2):
                db.add(AskDocumentChunk(organization_id=tenant, document_id=doc_id, chunk_index=part,
                                        page_number=part + 1, location=f"Page {part + 1}",
                                        content=f"Synthetic rice shipment {index} part {part}", embedding=OLD_VECTOR))
    state = SimpleNamespace(auth=SimpleNamespace(org_id=org, user_id=owner, role="member"),
                            calls=[], fail=False)

    class SyntheticModel:
        fingerprint = CURRENT

        def embed_texts(self, texts):
            state.calls.append(list(texts))
            if state.fail:
                raise ask_embeddings.EmbeddingProviderError("Synthetic failure")
            return [VECTOR.copy() for _ in texts]

    settings = SimpleNamespace(ASK_EMBEDDING_PROVIDER="native", ASK_EMBEDDING_BASE_URL="http://127.0.0.1:11434",
                               ASK_EMBEDDING_MODEL="synthetic")
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: settings)
    monkeypatch.setattr(document_intelligence, "get_settings", lambda: settings)
    monkeypatch.setattr(native_embeddings, "configured_embeddings", lambda: SyntheticModel())
    monkeypatch.setenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST", "synthetic-manifest")
    monkeypatch.setattr(ask, "set_rls_context", lambda *a, **kw: None)
    monkeypatch.setattr(ask, "record_audit_log", lambda *a, **kw: None)
    app = FastAPI()
    app.include_router(ask.router)

    def db_dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[ask.get_rls_db] = db_dependency
    app.dependency_overrides[ask.get_current_auth] = lambda: state.auth
    try:
        with TestClient(app) as client:
            yield SimpleNamespace(client=client, sessions=sessions, state=state, ids=ids, org=org,
                                  owner=owner, other_user=other_user)
    finally:
        engine.dispose()


def test_http_reindex_updates_only_authorized_document(rag_http):
    h = rag_http
    response = h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex")
    assert response.status_code == 200
    assert response.json()["semantic_indexed"] is True
    assert len(h.state.calls) == 1
    assert len(h.state.calls[0]) == 2
    with h.sessions() as db:
        assert db.get(AskDocument, h.ids[0]).embedding_model == CURRENT
        assert db.get(AskDocument, h.ids[1]).embedding_model == "b" * 64
        assert db.get(AskDocument, h.ids[2]).embedding_model == "b" * 64
        assert all(row.embedding == VECTOR for row in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.ids[0]).all())
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org, document_ids=h.ids,
                                                        query="rice shipment")
        assert {r.document_id for r in results} == set(h.ids[:2])


def test_http_reindex_denies_other_tenant_and_other_owner(rag_http):
    h = rag_http
    assert h.client.post(f"/api/ask/documents/{h.ids[2]}/reindex").status_code == 404
    h.state.auth.user_id = h.other_user
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 404
    assert h.state.calls == []


def test_http_private_intelligence_reindex_requires_owner_and_local_provider(rag_http):
    h = rag_http
    with h.sessions.begin() as db:
        db.execute(text("INSERT INTO intelligence_documents VALUES (:id, :org, :owner, :doc)"),
                   dict(id=uuid4().hex, org=h.org.hex, owner=h.owner.hex, doc=h.ids[0].hex))
    h.state.auth.user_id, h.state.auth.role = h.other_user, "admin"
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 404
    h.state.auth.user_id = h.owner
    from unittest.mock import patch

    with patch.object(document_intelligence, "local_embeddings_allowed", return_value=False):
        assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 403
    assert h.state.calls == []
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 200


def test_http_provider_failure_leaves_index_unchanged(rag_http):
    h = rag_http
    h.state.fail = True
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 503
    with h.sessions() as db:
        assert db.get(AskDocument, h.ids[0]).embedding_model == "b" * 64
        assert all(row.embedding == OLD_VECTOR for row in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.ids[0]).all())


def test_http_disabled_indexing_preserves_existing_index(rag_http, monkeypatch):
    h = rag_http
    monkeypatch.setattr(ask_embeddings, "get_settings",
                        lambda: SimpleNamespace(ASK_EMBEDDING_PROVIDER="disabled"))
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 409
    with h.sessions() as db:
        assert db.get(AskDocument, h.ids[0]).embedding_model == "b" * 64
        assert all(row.embedding == OLD_VECTOR for row in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.ids[0]).all())


def test_only_reindexed_vectors_participate_in_semantic_ranking(rag_http):
    h = rag_http
    with h.sessions.begin() as db:
        for row in db.query(AskDocumentChunk).filter(AskDocumentChunk.document_id.in_(h.ids[:2])):
            row.content = "Synthetic wheat shipment"
            row.embedding = VECTOR
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 200
    with h.sessions() as db:
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org,
                                                        document_ids=h.ids[:2], query="barley")
    assert {r.document_id for r in results} == {h.ids[0]}


def test_retrieval_rejects_cross_tenant_document_links(rag_http):
    h = rag_http
    with h.sessions.begin() as db:
        # A malformed chunk can reference a document from another organization.
        db.add(AskDocumentChunk(organization_id=h.org, document_id=h.ids[2], chunk_index=99,
                                location="Page 99", content="Synthetic secret rice shipment", embedding=VECTOR))
    with h.sessions() as db:
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org, document_ids=h.ids,
                                                        query="rice shipment", limit=20)
    assert h.ids[2] not in {r.document_id for r in results}


def test_retrieval_private_document_never_calls_external_embedder(rag_http, monkeypatch):
    h = rag_http
    with h.sessions.begin() as db:
        db.execute(text("INSERT INTO intelligence_documents VALUES (:id, :org, :owner, :doc)"),
                   dict(id=uuid4().hex, org=h.org.hex, owner=h.owner.hex, doc=h.ids[0].hex))
    monkeypatch.setattr(document_intelligence, "local_embeddings_allowed", lambda: False)
    monkeypatch.setattr(ask_documents, "embed_texts", lambda _: pytest.fail("External embedding attempted"))
    with h.sessions() as db:
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org, document_ids=h.ids[:2],
                                                        query="rice shipment")
    assert results


def test_all_private_documents_block_external_embedding(rag_http, monkeypatch):
    h = rag_http
    monkeypatch.setattr(ask_embeddings, "get_settings", lambda: SimpleNamespace(
        ASK_EMBEDDING_PROVIDER="openai_compatible", ASK_EMBEDDING_BASE_URL="https://example.invalid/v1"))
    monkeypatch.setattr(ask_documents, "embed_texts", lambda _: pytest.fail("External embedding attempted"))
    assert h.client.post(f"/api/ask/documents/{h.ids[0]}/reindex").status_code == 403
    with h.sessions() as db:
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org, document_ids=h.ids[:2],
                                                        query="rice shipment")
    assert results and not h.state.calls


def test_fingerprint_failure_falls_back_to_keywords(rag_http, monkeypatch):
    h = rag_http

    def fail():
        raise ask_embeddings.EmbeddingProviderError("Synthetic fingerprint failure")

    monkeypatch.setattr(ask_documents, "embedding_fingerprint", fail)
    diagnostics = {}
    with h.sessions() as db:
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.org, document_ids=h.ids[:2],
                                                        query="rice shipment", diagnostics=diagnostics)
    assert results
    assert "Semantic search is unavailable" in diagnostics["warning"]
