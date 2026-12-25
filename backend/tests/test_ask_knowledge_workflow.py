"""Synthetic, local-only ASK knowledge acceptance and ranking checks."""
import os
import secrets
import subprocess
import sys
import uuid
from ipaddress import IPv6Address

import pytest
from fastapi.testclient import TestClient
from test_ask_api import _register

from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import ResearchJob
from app.services.ask_documents import retrieve_document_chunks
from app.services.ask_store import execute_ask_job


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def knowledge_client():
    address = str(IPv6Address(int(IPv6Address("2001:db8::")) | secrets.randbits(64)))
    with TestClient(app, client=(address, 50000)) as client:
        yield client


def test_synthetic_basmati_document_memory_and_deletion(knowledge_client, monkeypatch):
    client = knowledge_client
    from app.services.ask_store import ASKOrchestrator

    contexts = []
    original_run = ASKOrchestrator.run

    def capture_run(self, request, **kwargs):
        contexts.append(request.memory_context)
        return original_run(self, request, **kwargs)

    monkeypatch.setattr(ASKOrchestrator, "run", capture_run)
    monkeypatch.setattr("app.api.ask.embed_texts", lambda _: None)
    monkeypatch.setattr("app.services.ask_documents.embed_texts", lambda _: None)
    user = _register(client)
    other = _register(client)
    headers, other_headers = _headers(user["access_token"]), _headers(other["access_token"])
    claims = decode_jwt_token(user["access_token"], expected_type="access")
    doc = client.post("/api/ask/documents", headers=headers, files={"file": (
        "synthetic-basmati.txt", b"Synthetic trade report. Indian basmati rice shipment: 100 tonnes. "
        b"Destination: UAE. Delivery term: FOB Mumbai.", "text/plain")})
    assert doc.status_code == 201, doc.text
    doc_id = doc.json()["id"]
    assert doc.json()["status"] == "ready"
    assert client.get(f"/api/ask/documents/{doc_id}/chunks", headers=other_headers).status_code == 404
    assert client.delete(f"/api/ask/documents/{doc_id}", headers=other_headers).status_code == 404
    assert client.post(f"/api/ask/documents/{doc_id}/reindex", headers=other_headers).status_code == 404
    assert client.post(f"/api/ask/documents/{doc_id}/reindex", headers=headers).status_code == 409
    conv = client.post("/api/ask/conversations", headers=headers, json={"title": "Synthetic rice"}).json()

    def ask(text, attachments=None):
        response = client.post(f"/api/ask/conversations/{conv['id']}/messages", headers=headers,
                               json={"content": text, "mode": "auto", "attachments": attachments or []})
        assert response.status_code == 201, response.text
        job_id = response.json()["job"]["id"]
        with db_session_with_rls(user_id=claims["sub"], org_id=claims["org_id"], role=claims["role"]) as db:
            execute_ask_job(db, job=db.get(ResearchJob, uuid.UUID(job_id)), org_id=uuid.UUID(claims["org_id"]),
                            user_id=uuid.UUID(claims["sub"]), role=claims["role"])
        return client.get(f"/api/ask/jobs/{job_id}/results", headers=headers).json()

    result = ask("What quantity is in the document?", [{"document_id": doc_id, "name": "synthetic-basmati.txt"}])
    assert result["document_citations"][0]["document_id"] == doc_id
    citation = result["document_citations"][0]
    assert "100 tonnes" in citation["excerpt"]
    assert client.get(f"/api/ask/documents/{doc_id}/chunks", headers=headers,
                      params={"chunk_index": citation["chunk_index"]}).status_code == 200
    followup = ask("What is its delivery term?")
    assert followup["document_citations"][0]["document_id"] == doc_id
    assert client.put("/api/v1/agent-memory/preferences", headers=headers,
                      json={"enabled": True}).status_code == 200
    saved = client.put("/api/v1/agent-memory", headers=headers,
                       json={"memory_key": "commodity", "content": "Prefer Indian basmati rice"})
    assert saved.status_code == 200, saved.text
    ask("Which commodity do I prefer?")
    assert "Prefer Indian basmati rice" in contexts[-1]
    # A fresh Python process reads the same persisted record through a new DB connection.
    code = ("import uuid; from app.core.database import db_session_with_rls; from app.models import AgentMemory; "
            "import os; d=db_session_with_rls(user_id=uuid.UUID(os.environ['TEST_UID']),"
            "org_id=uuid.UUID(os.environ['TEST_OID']),role='buyer'); "
            "s=d.__enter__(); assert s.query(AgentMemory).filter_by(memory_key='commodity').count()==1; d.__exit__(None,None,None)")
    subprocess.run([sys.executable, "-c", code], check=True,
                   env={**os.environ, "TEST_UID": claims["sub"], "TEST_OID": claims["org_id"]})
    assert client.get("/api/v1/agent-memory", headers=other_headers).json() == []
    assert client.put("/api/v1/agent-memory/preferences", headers=headers, json={"enabled": False}).status_code == 200
    assert client.get("/api/v1/agent-memory/preferences", headers=headers).json() == {"enabled": False}
    ask("Which commodity do I prefer?")
    assert "Prefer Indian basmati rice" not in contexts[-1]
    assert client.put("/api/v1/agent-memory", headers=headers,
                      json={"memory_key": "new", "content": "test"}).status_code == 409
    assert client.get("/api/v1/agent-memory", headers=headers).json()[0]["id"] == saved.json()["id"]
    assert client.delete(f"/api/v1/agent-memory/{saved.json()['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/ask/documents/{doc_id}", headers=headers).status_code == 204
    assert client.get(f"/api/ask/documents/{doc_id}/chunks", headers=headers).status_code == 404
    with db_session_with_rls(user_id=claims["sub"], org_id=claims["org_id"], role=claims["role"]) as db:
        assert retrieve_document_chunks(db, organization_id=uuid.UUID(claims["org_id"]),
                                        document_ids=[uuid.UUID(doc_id)], query="basmati shipment") == []


def test_pgvector_hybrid_ranking_and_failure_fallback(knowledge_client, monkeypatch):
    client = knowledge_client
    from app.services.ask_embeddings import EmbeddingProviderError

    # Controlled vectors measure the ranking implementation, independent of a model's quality.
    def vectors(texts):
        def vector(text):
            idx = 0 if any(w in text.lower() for w in ("rice", "paddy")) else (
                1 if any(w in text.lower() for w in ("wheat", "flour")) else 2)
            return [float(i == idx) for i in range(768)]
        return [vector(text) for text in texts]

    monkeypatch.setattr("app.api.ask.embed_texts", vectors)
    monkeypatch.setattr("app.api.ask.embedding_fingerprint", lambda: "a" * 64)
    monkeypatch.setattr("app.services.ask_documents.embed_texts", vectors)
    monkeypatch.setattr("app.services.ask_documents.embedding_fingerprint", lambda: "a" * 64)
    user = _register(client)
    headers = _headers(user["access_token"])
    claims = decode_jwt_token(user["access_token"], expected_type="access")
    ids = []
    for name, text in [("rice", "Indian basmati rice shipment"), ("wheat", "Wheat export quantity"),
                       ("turmeric", "Turmeric quality specification")]:
        response = client.post("/api/ask/documents", headers=headers,
                               files={"file": (name + ".txt", text.encode(), "text/plain")})
        assert response.status_code == 201, response.text
        ids.append(uuid.UUID(response.json()["id"]))
    reindexed = client.post(f"/api/ask/documents/{ids[0]}/reindex", headers=headers)
    assert reindexed.status_code == 200 and reindexed.json()["semantic_indexed"] is True
    with db_session_with_rls(user_id=claims["sub"], org_id=claims["org_id"], role=claims["role"]) as db:
        hits = 0
        for query, expected in [("paddy", ids[0]), ("flour", ids[1]), ("turmeric", ids[2])]:
            ranked = retrieve_document_chunks(db, organization_id=uuid.UUID(claims["org_id"]),
                                              document_ids=ids, query=query, limit=1)
            hits += bool(ranked and ranked[0].document_id == expected)
        assert hits == 3  # synthetic top-1 accuracy
        def unavailable(_):
            raise EmbeddingProviderError("offline")
        monkeypatch.setattr("app.services.ask_documents.embed_texts", unavailable)
        diagnostics = {}
        ranked = retrieve_document_chunks(db, organization_id=uuid.UUID(claims["org_id"]),
                                          document_ids=ids, query="basmati rice", diagnostics=diagnostics)
        assert ranked[0].document_id == ids[0] and "warning" in diagnostics


def test_memory_and_conversations_are_private_within_an_organization(knowledge_client):
    from app.core.database import AdminSessionLocal, set_rls_context
    from app.core.security import create_access_token
    from app.models.organization import Membership
    from app.services.billing import lock_subscription

    client = knowledge_client
    first, second = _register(client), _register(client)
    a = decode_jwt_token(first["access_token"], expected_type="access")
    b = decode_jwt_token(second["access_token"], expected_type="access")
    with AdminSessionLocal() as db:
        set_rls_context(db, role="system", bypass=True)
        subscription = lock_subscription(db, uuid.UUID(a["org_id"]))
        subscription.overrides = {**subscription.overrides, "seats": 2}
        db.flush()
        db.add(Membership(user_id=uuid.UUID(b["sub"]), organization_id=uuid.UUID(a["org_id"]),
                          role="buyer", is_primary=False))
        db.commit()
    token, _, _ = create_access_token(user_id=uuid.UUID(b["sub"]), org_id=uuid.UUID(a["org_id"]),
                                      role="buyer", session_id=b["sid"])
    ha, hb = _headers(first["access_token"]), _headers(token)
    assert client.put("/api/v1/agent-memory/preferences", headers=ha,
                      json={"enabled": True}).status_code == 200
    assert client.put("/api/v1/agent-memory/preferences", headers=hb,
                      json={"enabled": True}).status_code == 200
    assert client.put("/api/v1/agent-memory", headers=ha,
                      json={"memory_key": "private", "content": "Synthetic private preference"}).status_code == 200
    assert client.put("/api/v1/agent-memory/preferences", headers=ha, json={"enabled": False}).status_code == 200
    assert client.get("/api/v1/agent-memory/preferences", headers=hb).json() == {"enabled": True}
    assert client.get("/api/v1/agent-memory", headers=hb).json() == []
    conv = client.post("/api/ask/conversations", headers=ha, json={"title": "Private research"}).json()
    message = client.post(f"/api/ask/conversations/{conv['id']}/messages", headers=ha,
                          json={"content": "Research basmati rice"}).json()
    assert client.get("/api/ask/conversations", headers=hb).json() == []
    assert client.get(f"/api/ask/conversations/{conv['id']}/messages", headers=hb).status_code == 404
    assert client.get(f"/api/ask/jobs/{message['job']['id']}/results", headers=hb).status_code == 404
