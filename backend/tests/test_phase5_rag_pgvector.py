"""Opt-in PostgreSQL HTTP/RLS tests. Run via scripts/test_phase5_rag_pgvector.ps1."""

import os
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.api import ask
from app.core.database import set_rls_context
from app.models import AskDocument, AskDocumentChunk, StoredFile
from app.models.document_intelligence import IntelligenceDocument
from app.models.organization import Organization, User
from app.services import ask_documents, ask_embeddings, document_intelligence
from app.trade_ai.ask import native_embeddings

CURRENT = "a" * 64
OLD = "b" * 64
VECTOR = [1.0] + [0.0] * 767
OLD_VECTOR = [0.0, 1.0] + [0.0] * 766

pytestmark = pytest.mark.integration


def disposable_urls():
    if os.getenv("PHASE5_RAG_DISPOSABLE") != "1":
        pytest.skip("Disposable Phase 5 cluster not requested")
    urls = [make_url(os.environ[key]) for key in ("DATABASE_URL", "DATABASE_ADMIN_URL")]
    for url, role in zip(urls, ("phase5_runtime", "phase5_admin"), strict=True):
        if (url.drivername != "postgresql+pg8000" or url.host != "127.0.0.1"
                or not url.port or url.port in {5432, 5439, 11434, 15432}
                or url.username != role or url.query
                or not re.fullmatch(r"phase5_rag_[0-9a-f]{32}", url.database or "")):
            pytest.fail("Expected dedicated disposable Phase 5 database URLs")
    if (urls[0].port, urls[0].database) != (urls[1].port, urls[1].database):
        pytest.fail("Runtime and admin must use the same disposable cluster")
    return urls


@pytest.fixture
def pg_rag(monkeypatch):
    runtime_url, admin_url = disposable_urls()
    runtime_engine = create_engine(runtime_url, hide_parameters=True)
    admin_engine = create_engine(admin_url, hide_parameters=True)
    runtime = sessionmaker(bind=runtime_engine)
    admin = sessionmaker(bind=admin_engine)
    try:
        with runtime_engine.connect() as conn:
            role = conn.execute(text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles "
                                     "WHERE rolname = current_user")).one()
            assert tuple(role) == ("phase5_runtime", False, False)
            assert conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
            assert conn.scalar(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                                    "WHERE oid = 'ask_documents'::regclass"))
        orgs, users, docs = ([uuid4(), uuid4()] for _ in range(3))
        with admin.begin() as db:
            for i in range(2):
                db.add(Organization(id=orgs[i], name=f"Synthetic org {i}", slug=f"synthetic-{orgs[i]}"))
                db.add(User(id=users[i], email=f"synthetic-{users[i]}@example.invalid",
                            password_hash="synthetic-unused", full_name=f"Synthetic user {i}"))
            db.flush()
            for i in range(2):
                file_id = uuid4()
                db.add(StoredFile(id=file_id, organization_id=orgs[i], uploaded_by_user_id=users[i],
                                  purpose="ask_document", original_filename=f"synthetic-{i}.txt",
                                  content_type="text/plain", size_bytes=10, sha256_hex="0" * 64,
                                  storage_key=f"synthetic/{file_id}", quarantine_status="clean", is_private=True))
                db.flush()
                db.add(AskDocument(id=docs[i], organization_id=orgs[i], uploaded_by_user_id=users[i],
                                   stored_file_id=file_id, original_filename=f"synthetic-{i}.txt",
                                   content_type="text/plain", size_bytes=10, status="ready", embedding_model=OLD))
                db.flush()
                for j in range(2):
                    db.add(AskDocumentChunk(organization_id=orgs[i], document_id=docs[i], chunk_index=j,
                                            page_number=j + 1, location=f"Page {j + 1}",
                                            content=f"Synthetic rice shipment {i} part {j}", embedding=OLD_VECTOR))
        state = SimpleNamespace(auth=SimpleNamespace(org_id=orgs[0], user_id=users[0], role="buyer"),
                                fail=False, calls=[])

        class SyntheticModel:
            fingerprint = CURRENT

            def embed_texts(self, texts):
                state.calls.append(list(texts))
                if state.fail:
                    raise ask_embeddings.EmbeddingProviderError("Synthetic failure")
                return [VECTOR.copy() for _ in texts]

        settings = SimpleNamespace(ASK_EMBEDDING_PROVIDER="native")
        monkeypatch.setattr(ask_embeddings, "get_settings", lambda: settings)
        monkeypatch.setattr(document_intelligence, "get_settings", lambda: settings)
        if os.getenv("PHASE5_REAL_EMBEDDINGS") != "1":
            monkeypatch.setattr(native_embeddings, "configured_embeddings", lambda: SyntheticModel())
            monkeypatch.setenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST", "synthetic")
        app = FastAPI()
        app.include_router(ask.router)

        def db_dependency():
            with runtime() as db:
                set_rls_context(db)
                yield db

        app.dependency_overrides[ask.get_rls_db] = db_dependency
        app.dependency_overrides[ask.get_current_auth] = lambda: state.auth
        with TestClient(app) as client:
            yield SimpleNamespace(client=client, runtime=runtime, admin=admin, state=state,
                                  orgs=orgs, users=users, docs=docs)
    finally:
        runtime_engine.dispose()
        admin_engine.dispose()


def test_pg_rls_denies_unscoped_and_cross_tenant_access(pg_rag):
    h = pg_rag
    with h.runtime() as db:
        set_rls_context(db)
        assert db.query(AskDocument).filter(AskDocument.id.in_(h.docs)).count() == 0
        set_rls_context(db, org_id=h.orgs[0], user_id=h.users[0], role="buyer")
        assert [r.id for r in db.query(AskDocument).filter(AskDocument.id.in_(h.docs))] == [h.docs[0]]
        assert db.query(AskDocumentChunk).filter_by(document_id=h.docs[1]).count() == 0
        assert db.query(AskDocument).filter_by(id=h.docs[1]).update({"embedding_model": CURRENT}) == 0
        db.commit()
        # Session event must restore transaction-local RLS after commit.
        assert db.query(AskDocument).filter_by(id=h.docs[0]).count() == 1
        assert db.query(AskDocument).filter_by(id=h.docs[1]).count() == 0
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text("UPDATE ask_documents SET organization_id = :other WHERE id = :doc"),
                       {"other": h.orgs[1], "doc": h.docs[0]})


def test_pg_http_reindex_and_vector_retrieval(pg_rag):
    h = pg_rag
    response = h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex")
    assert response.status_code == 200, response.text
    assert response.json()["semantic_indexed"] is True
    assert len(h.state.calls) == 1 and len(h.state.calls[0]) == 2
    with h.runtime() as db:
        set_rls_context(db, org_id=h.orgs[0], user_id=h.users[0], role="buyer")
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.orgs[0],
                                                        document_ids=h.docs, query="barley")
        assert {r.document_id for r in results} == {h.docs[0]}
        assert db.get(AskDocument, h.docs[0]).embedding_model == CURRENT
        assert all(r.embedding == VECTOR for r in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.docs[0]))
    with h.admin() as db:
        assert db.get(AskDocument, h.docs[1]).embedding_model == OLD
        assert all(r.embedding == OLD_VECTOR for r in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.docs[1]))


@pytest.mark.skipif(os.getenv("PHASE5_REAL_EMBEDDINGS") != "1", reason="Explicit local model test only")
def test_pg_http_real_local_embeddings(pg_rag):
    h = pg_rag
    response = h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex")
    assert response.status_code == 200, response.text
    assert response.json()["semantic_indexed"] is True
    fingerprint = native_embeddings.configured_embeddings().fingerprint
    with h.runtime() as db:
        set_rls_context(db, org_id=h.orgs[0], user_id=h.users[0], role="buyer")
        chunks = db.query(AskDocumentChunk).filter_by(document_id=h.docs[0]).all()
        assert len(chunks) == 2 and all(len(chunk.embedding) == 768 for chunk in chunks)
        assert db.get(AskDocument, h.docs[0]).embedding_model == fingerprint
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.orgs[0],
                                                        document_ids=h.docs, query="rice shipment")
        assert {result.document_id for result in results} == {h.docs[0]}
    with h.admin() as db:
        assert db.get(AskDocument, h.docs[1]).embedding_model == OLD
    assert h.client.post(f"/api/ask/documents/{h.docs[1]}/reindex").status_code == 404


def test_pg_http_denial_and_failure_are_atomic(pg_rag):
    h = pg_rag
    assert h.client.post(f"/api/ask/documents/{h.docs[1]}/reindex").status_code == 404
    h.state.auth.user_id = h.users[1]
    assert h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex").status_code == 404
    assert not h.state.calls
    h.state.auth.user_id = h.users[0]
    h.state.fail = True
    assert h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex").status_code == 503
    with h.admin() as db:
        assert db.get(AskDocument, h.docs[0]).embedding_model == OLD
        assert all(r.embedding == OLD_VECTOR for r in db.query(AskDocumentChunk)
                   .filter_by(document_id=h.docs[0]))


def test_pg_keyword_fallback_preserves_hindi(pg_rag, monkeypatch):
    h = pg_rag
    with h.runtime() as db:
        set_rls_context(db, org_id=h.orgs[0], user_id=h.users[0], role="buyer")
        chunks = db.query(AskDocumentChunk).filter_by(document_id=h.docs[0]).order_by(
            AskDocumentChunk.chunk_index).all()
        chunks[0].content = "चावल की कीमत 420 रुपये है"
        chunks[1].content = "प्याज की कीमत 200 रुपये है"
        db.commit()
        monkeypatch.setattr(ask_documents, "embed_texts", lambda _: None)
        results = ask_documents.retrieve_document_chunks(db, organization_id=h.orgs[0],
                                                        document_ids=h.docs, query="चावल की कीमत")
        assert results and results[0].document_id == h.docs[0] and "चावल" in results[0].content


def test_pg_http_private_intelligence_owner_and_provider_guard(pg_rag, monkeypatch):
    h = pg_rag
    with h.admin.begin() as db:
        doc = db.get(AskDocument, h.docs[0])
        db.add(IntelligenceDocument(organization_id=h.orgs[0], owner_id=h.users[0],
                                    file_id=doc.stored_file_id, ask_document_id=doc.id,
                                    kind="purchase_order", filename="synthetic-0.txt"))
    h.state.auth.user_id, h.state.auth.role = h.users[1], "admin"
    assert h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex").status_code == 404
    h.state.auth.user_id, h.state.auth.role = h.users[0], "buyer"
    monkeypatch.setattr(document_intelligence, "local_embeddings_allowed", lambda: False)
    assert h.client.post(f"/api/ask/documents/{h.docs[0]}/reindex").status_code == 403
    assert not h.state.calls
