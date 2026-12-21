"""Portable security regressions using only an in-memory synthetic database.

PostgreSQL RLS and advisory locks require separate PostgreSQL verification.
"""
import socket
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles, deregister
from sqlalchemy.orm import Session

from app.core import security
from app.core.database import Base
from app.models import Membership, Organization, RefreshToken, User
from app.models.ask import AskDocument
from app.models.document_intelligence import IntelligenceDocument
from app.models.enterprise import WorkspaceSettings, WorkspaceShare
from app.security.sanitization import AllowedUploadPolicy, UploadValidationError, validate_upload
from app.services import ai_providers as ai
from app.services.workspace_documents import document_visibility


@pytest.fixture
def synthetic_db(monkeypatch):
    def deny_network(*args, **kwargs):
        raise AssertionError("Network access is forbidden in synthetic tests")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(security, "set_rls_context", lambda *args, **kwargs: None)

    @compiles(JSONB, "sqlite")
    def jsonb_sqlite(*args, **kwargs):
        return "JSON"

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        tables = [model.__table__ for model in (
            User, Organization, Membership, RefreshToken, AskDocument,
            IntelligenceDocument, WorkspaceSettings, WorkspaceShare,
        )]
        Base.metadata.create_all(engine, tables=tables)
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()
        deregister(JSONB)


def test_auth_uses_live_membership_and_revokes_session(synthetic_db):
    db = synthetic_db
    user = User(email="owner@synthetic.example", full_name="Synthetic", password_hash="unused")
    org = Organization(name="Synthetic", slug="synthetic")
    other = Organization(name="Other", slug="other")
    db.add_all([user, org, other])
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=org.id, role="buyer"))
    session = RefreshToken(user_id=user.id, session_id="synthetic-session", token_jti="synthetic-jti",
                           token_hash="unused", expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    db.add(session)
    db.commit()
    token, _, _ = security.create_access_token(user_id=user.id, org_id=org.id, role="admin",
                                                 session_id=session.session_id)
    request = SimpleNamespace(state=SimpleNamespace())
    auth = security._resolve_auth_from_token(token, request, db)
    assert auth.role == "buyer"
    other_token, _, _ = security.create_access_token(user_id=user.id, org_id=other.id, role="admin",
                                                       session_id=session.session_id)
    with pytest.raises(HTTPException) as denied:
        security._resolve_auth_from_token(other_token, request, db)
    assert denied.value.status_code == 401
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    with pytest.raises(HTTPException) as revoked:
        security._resolve_auth_from_token(token, request, db)
    assert revoked.value.status_code == 401
    refresh, _, _ = security.create_refresh_token(user_id=user.id, org_id=org.id, role="buyer")
    with pytest.raises(HTTPException) as wrong_type:
        security.decode_jwt_token(refresh, expected_type="access")
    assert wrong_type.value.status_code == 401


def test_private_intelligence_cannot_be_shared_or_visible_via_stale_share(synthetic_db, monkeypatch):
    from app.api.v1.enterprise import owned_resource

    db = synthetic_db
    org, owner, teammate, foreign = (uuid.uuid4() for _ in range(4))
    private = AskDocument(organization_id=org, uploaded_by_user_id=owner, stored_file_id=uuid.uuid4(),
                          original_filename="private.txt", content_type="text/plain", size_bytes=4)
    shared = AskDocument(organization_id=org, uploaded_by_user_id=owner, stored_file_id=uuid.uuid4(),
                         original_filename="shared.txt", content_type="text/plain", size_bytes=4)
    db.add_all([private, shared])
    db.flush()
    db.add(IntelligenceDocument(organization_id=org, owner_id=owner, file_id=private.stored_file_id,
                                ask_document_id=private.id, filename="private.txt", kind="commercial_invoice"))
    for doc in (private, shared):
        db.add(WorkspaceShare(organization_id=org, owner_id=owner, resource_type="document",
                              resource_id=doc.id, title="Synthetic"))
    db.commit()

    def visible(user):
        return {row.id for row in db.query(AskDocument.id).filter(
            AskDocument.organization_id == org, document_visibility(org, user)).all()}

    assert visible(owner) == {private.id, shared.id}
    assert visible(teammate) == {shared.id}
    assert owned_resource(db, org, owner, "document", private.id) is None
    assert owned_resource(db, org, owner, "document", shared.id) is not None
    assert owned_resource(db, foreign, owner, "document", shared.id) is None

    from app.api import ask
    monkeypatch.setattr(ask, "set_rls_context", lambda *args, **kwargs: None)
    auth = SimpleNamespace(org_id=org, user_id=teammate, role="admin")
    with pytest.raises(HTTPException) as denied:
        ask.update_document_locale(private.id, ask.DocumentLocaleMetadata(locale="en", title="Changed"), auth, db)
    assert denied.value.status_code == 404
    assert not private.localized_titles


@pytest.mark.parametrize(("filename", "mime", "data"), [
    ("invoice.pdf", "image/png", b"%PDF-1.7 synthetic"),
    ("invoice.pdf", "application/pdf", b"MZsynthetic"),
    ("../payload.txt", "text/plain", b"hello\x00binary"),
    ("image.webp", "image/webp", b"RIFFxxxxNOTP"),
    ("large.txt", "text/plain", b"x" * 33),
])
def test_upload_rejects_spoofed_or_oversized_content(filename, mime, data):
    with pytest.raises(UploadValidationError):
        validate_upload(filename=filename, content_type=mime, data=data,
                        policy=AllowedUploadPolicy(max_bytes=32))


def test_upload_sanitizes_path_and_accepts_valid_text():
    result = validate_upload(filename=r"..\..\invoice.txt", content_type="text/plain",
                             data=b"Synthetic invoice")
    assert result.safe_filename == "invoice.txt"


@pytest.mark.parametrize(("status", "code"), [(401, "invalid_credentials"), (429, "rate_limited"),
                                               (503, "connection_failed"), (302, "connection_failed")])
def test_provider_failure_is_sanitized_and_does_not_redirect(monkeypatch, status, code):
    calls = []
    def respond(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Location": "https://elsewhere.example"},
                              text="synthetic-secret")

    original = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(respond), **kw))
    with pytest.raises(ai.ProviderError, match=f"^{code}$"):
        ai.request("POST", "https://provider.example/chat", "synthetic-key")
    assert calls == ["provider.example"]


def test_ask_selected_provider_failure_never_switches_to_another_model(synthetic_db, monkeypatch):
    from app.trade_ai.ask.orchestrator import ASKOrchestrator
    from app.trade_ai.ask.schemas import ASKRunRequest

    calls = []

    def fail_selected(*args):
        calls.append("selected")
        raise ai.ProviderError("timeout")

    class NoFallback:
        def __getattr__(self, name):
            pytest.fail(f"Unexpected fallback access: {name}")

    runner = ASKOrchestrator(ollama_client=NoFallback(), selected_completion=fail_selected)
    result = runner.run(ASKRunRequest(goal="Summarize the quantity in this document",
        local_evidence_only=True, document_context="Synthetic rice quantity: 10 tonnes.",
        selected_provider="ollama", selected_model="synthetic"))
    assert calls == ["selected"]
    assert result.degraded
    assert result.usage_summary["ai_provider_failures"] == 1
    assert any("timeout" in note and "no other model" in note.lower() for note in result.limitations)
