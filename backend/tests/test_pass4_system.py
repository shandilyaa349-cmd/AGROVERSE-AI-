"""Pass 4 system integration tests: PostgreSQL Trade AI stores, ASK docs/memory, registry connectors, diagnostics."""

from __future__ import annotations

import os
import secrets
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models import Company, EmailSuppression, OutreachDraft, ResearchJob
from app.services.registry_connectors import BaseRegistryConnector


@pytest.fixture(scope="module")
def client() -> TestClient:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, *, org_type: str = "supplier", country: str = "IN") -> dict:
    tag = secrets.token_hex(4)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"pass4_{org_type}_{tag}@agrotest.example",
            "password": "StrongPassword#2026",
            "full_name": f"Pass4 {tag}",
            "org_name": f"Pass4 {org_type.title()} {tag}",
            "org_type": org_type,
            "country_code": country,
            "state_region": "Gujarat",
            "city": "Unjha",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _login_demo(client: TestClient, email: str) -> dict:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": os.environ["DEMO_SEED_PASSWORD"]},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_diagnostics_preserves_ready_contract_and_reports_runtime(client: TestClient) -> None:
    ready_resp = client.get("/ready")
    assert ready_resp.status_code == 200, ready_resp.text
    assert ready_resp.json() == {
        "status": "ready",
        "database": "connected",
        "admin_database": "connected",
    }

    assert client.get("/api/v1/diagnostics").status_code == 401
    admin = _headers(_login_demo(client, "admin.demo@agroverse.example")["access_token"])
    diag_resp = client.get("/api/v1/diagnostics", headers=admin)
    assert diag_resp.status_code == 200, diag_resp.text
    diag = diag_resp.json()
    assert diag["database"] == "connected"
    assert diag["admin_database"] == "connected"
    assert diag["ollama"]["status"] in {"connected", "unavailable", "disabled"}
    assert diag["ask_flags"]["tinyfish_status"] in {"configured_unverified", "unavailable"}
    connector_types = {c["verification_type"] for c in diag["verification_connectors"]}
    assert {"IEC_DGFT", "GSTIN", "APEDA_ERCMC"}.issubset(connector_types)


def test_trade_ai_research_jobs_and_outreach_drafts_persist_to_postgres(client: TestClient) -> None:
    tenant_a = _register(client, org_type="supplier", country="IN")
    tenant_b = _register(client, org_type="buyer", country="AE")
    h_a = _headers(tenant_a["access_token"])
    h_b = _headers(tenant_b["access_token"])

    # Create and run an agriculture research job; verify DB row exists in PostgreSQL.
    job_resp = client.post(
        "/api/v1/trade-ai/research-jobs",
        headers=h_a,
        json={
            "job_type": "hs_corridor_analysis",
            "title": "Basmati corridor check",
            "params": {"hs_code": "100630", "reporter_country": "IN", "partner_country": "AE"},
            "execute_immediately": True,
        },
    )
    assert job_resp.status_code == 201, job_resp.text
    job = job_resp.json()
    job_id = job["job_id"]
    assert job["status"] == "completed"

    list_a = client.get("/api/v1/trade-ai/research-jobs", headers=h_a)
    assert list_a.status_code == 200
    assert any(row["job_id"] == job_id for row in list_a.json())

    # Cross-tenant isolation check
    assert client.get(f"/api/v1/trade-ai/research-jobs/{job_id}", headers=h_b).status_code in {403, 404}

    with SessionLocal() as db:
        set_rls_context(db, user_id=uuid.UUID(tenant_a["user"]["id"]), org_id=uuid.UUID(tenant_a["org"]["id"]), role="admin", bypass=True)
        db_job = db.get(ResearchJob, uuid.UUID(job_id))
        assert db_job is not None
        assert db_job.status == "completed"

    # Outreach draft persisted in PostgreSQL + human approval gate + suppression check
    draft_resp = client.post(
        "/api/v1/trade-ai/outreach-drafts",
        headers=h_a,
        json={
            "recipient_company": "Gulf Foods",
            "recipient_contact": "buyer.lead@agrotest.example",
            "consent_basis": "Verified trade fair opt-in",
            "opt_in_verified": True,
            "product_name": "Basmati Rice 1121",
            "hs_code": "100630",
            "destination_country": "AE",
        },
    )
    assert draft_resp.status_code == 201, draft_resp.text
    draft = draft_resp.json()
    draft_id = draft["draft_id"]
    assert draft["status"] == "pending_approval"

    # Cannot send unapproved draft
    blocked_send = client.post(
        f"/api/v1/trade-ai/outreach-drafts/{draft_id}/send",
        headers=h_a,
    )
    assert blocked_send.status_code == 409

    # Approve and verify persistence in OutreachDraft table
    approve_resp = client.post(
        f"/api/v1/trade-ai/outreach-drafts/{draft_id}/approve",
        headers=h_a,
        json={"action": "approve", "approval_note": "Reviewed HS code and sender compliance"},
    )
    assert approve_resp.status_code == 200, approve_resp.text
    assert approve_resp.json()["status"] == "approved"

    with SessionLocal() as db:
        set_rls_context(db, user_id=uuid.UUID(tenant_a["user"]["id"]), org_id=uuid.UUID(tenant_a["org"]["id"]), role="admin", bypass=True)
        db_draft = db.get(OutreachDraft, uuid.UUID(draft_id))
        assert db_draft is not None
        assert db_draft.status == "approved"

    # Create and approve a draft, then suppress recipient in Postgres and verify send is blocked (409)
    sup_email = f"suppressed_{secrets.token_hex(4)}@agrotest.example"
    sup_draft = client.post(
        "/api/v1/trade-ai/outreach-drafts",
        headers=h_a,
        json={
            "recipient_company": "OptOut Corp",
            "recipient_contact": sup_email,
            "consent_basis": "Prior directory opt-in",
            "opt_in_verified": True,
            "product_name": "Basmati Rice 1121",
            "hs_code": "100630",
        },
    )
    assert sup_draft.status_code == 201, sup_draft.text
    sup_id = sup_draft.json()["draft_id"]
    assert (
        client.post(
            f"/api/v1/trade-ai/outreach-drafts/{sup_id}/approve",
            headers=h_a,
            json={"action": "approve"},
        ).status_code
        == 200
    )

    with get_admin_session() as admin_db:
        admin_db.add(
            EmailSuppression(
                normalized_email=sup_email,
                reason="unsubscribe",
                provider="pass4_test",
            )
        )
        admin_db.commit()

    sup_send = client.post(
        f"/api/v1/trade-ai/outreach-drafts/{sup_id}/send",
        headers=h_a,
    )
    assert sup_send.status_code == 409, sup_send.text

    # New draft creation for an already-suppressed recipient is also rejected (422)
    sup_blocked_create = client.post(
        "/api/v1/trade-ai/outreach-drafts",
        headers=h_a,
        json={
            "recipient_company": "OptOut Corp",
            "recipient_contact": sup_email,
            "consent_basis": "Prior directory opt-in",
            "opt_in_verified": True,
            "product_name": "Basmati Rice 1121",
            "hs_code": "100630",
        },
    )
    assert sup_blocked_create.status_code == 422, sup_blocked_create.text


def test_ask_documents_list_agent_memory_and_tinyfish_status(client: TestClient) -> None:
    user_a = _register(client, org_type="buyer", country="DE")
    user_b = _register(client, org_type="supplier", country="IN")
    h_a = _headers(user_a["access_token"])
    h_b = _headers(user_b["access_token"])

    # Empty list initially for tenant A
    initial_docs = client.get("/api/ask/documents", headers=h_a)
    assert initial_docs.status_code == 200, initial_docs.text
    assert initial_docs.json() == []

    # Upload a private ASK document and confirm GET /api/ask/documents lists it cleanly & tenant-scoped
    upload = client.post(
        "/api/ask/documents",
        headers=h_a,
        files={"file": ("rice-specs.txt", b"HS 100630 Basmati Rice 1121 specification sheet", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]

    docs_a = client.get("/api/ask/documents", headers=h_a)
    assert docs_a.status_code == 200
    assert [d["id"] for d in docs_a.json()] == [doc_id]
    assert client.get("/api/ask/documents", headers=h_b).json() == []

    # Agent memory CRUD with namespace filter & cross-tenant isolation
    assert client.put("/api/v1/agent-memory/preferences", headers=h_a,
                      json={"enabled": True}).status_code == 200
    put_a1 = client.put(
        "/api/v1/agent-memory",
        headers=h_a,
        json={"namespace": "ask", "memory_key": "corridor", "content": "IN -> DE organic turmeric"},
    )
    assert put_a1.status_code == 200, put_a1.text
    put_a2 = client.put(
        "/api/v1/agent-memory",
        headers=h_a,
        json={"namespace": "outreach", "memory_key": "tone", "content": "Concise compliance-first emails"},
    )
    assert put_a2.status_code == 200, put_a2.text

    ask_mem = client.get("/api/v1/agent-memory?namespace=ask", headers=h_a)
    assert ask_mem.status_code == 200
    assert len(ask_mem.json()) == 1
    assert ask_mem.json()[0]["memory_key"] == "corridor"
    assert client.get("/api/v1/agent-memory", headers=h_b).json() == []

    mem_id = put_a2.json()["id"]
    assert client.delete(f"/api/v1/agent-memory/{mem_id}", headers=h_b).status_code == 404
    assert client.delete(f"/api/v1/agent-memory/{mem_id}", headers=h_a).status_code == 204

    # Providers status reports TinyFish status cleanly without crashing when disabled
    prov = client.get("/api/ask/providers/status", headers=h_a)
    assert prov.status_code == 200, prov.text
    tiny = prov.json()["local_runtime"]["tinyfish"]
    assert tiny["status"] in {"disabled", "not_configured", "connected", "configured_unverified"}


def test_verification_connectors_unavailable_verified_and_unverified(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    BaseRegistryConnector.clear_cache()
    sup = _register(client, org_type="supplier", country="IN")
    h_sup = _headers(sup["access_token"])

    # Connector status list includes IEC / GSTIN / APEDA even when keys are unset
    status_resp = client.get("/api/v1/verifications/connectors/status", headers=h_sup)
    assert status_resp.status_code == 200, status_resp.text
    statuses = {row["verification_type"]: row for row in status_resp.json()}
    assert statuses["IEC_DGFT"]["status"] in {"available", "unavailable"}
    assert statuses["GSTIN"]["status"] in {"available", "unavailable"}
    assert statuses["APEDA_ERCMC"]["status"] in {"available", "unavailable"}

    # Submit an IEC verification record
    rec_resp = client.post(
        "/api/v1/verifications",
        headers=h_sup,
        json={
            "verification_type": "IEC_DGFT",
            "identifier_value": "ABCDE1234F",
            "source_name": "DGFT Official IEC Portal",
            "verification_scope": "Importer Exporter Code check",
        },
    )
    assert rec_resp.status_code == 201, rec_resp.text
    rec_id = rec_resp.json()["id"]

    # 1) Unconfigured connector -> explicitly returns "unavailable", keeps record "pending" (never fabricated)
    monkeypatch.delenv("DGFT_REGISTRY_API_BASE_URL", raising=False)
    monkeypatch.delenv("DGFT_REGISTRY_API_KEY", raising=False)
    monkeypatch.delenv("DGFT_REGISTRY_API_PATH", raising=False)
    monkeypatch.delenv("REGISTRY_API_BASE_URL", raising=False)
    monkeypatch.delenv("REGISTRY_API_KEY", raising=False)
    monkeypatch.delenv("REGISTRY_API_PATH", raising=False)
    unavail = client.post(f"/api/v1/verifications/{rec_id}/check", headers=h_sup)
    assert unavail.status_code == 200, unavail.text
    unavail_data = unavail.json()
    assert unavail_data["connector_status"] == "unavailable"
    assert unavail_data["connector_configured"] is False
    assert unavail_data["verification"]["status"] == "pending"
    assert unavail_data["verification"]["external_status"] == "unavailable"
    assert unavail_data["verification"]["checked_at"] is not None

    # A connector result stores evidence for human review without granting a badge.
    class _FakeResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                import httpx

                raise httpx.HTTPStatusError("err", request=None, response=self)

        def json(self) -> dict:
            return self._payload

    monkeypatch.setenv("DGFT_REGISTRY_API_BASE_URL", "https://registry.example.com")
    monkeypatch.setenv("DGFT_REGISTRY_API_KEY", "test-key")
    monkeypatch.setenv("DGFT_REGISTRY_API_PATH", "/iec/verify")
    monkeypatch.setattr(
        "app.services.registry_connectors.validate_public_url",
        lambda url: url,
    )
    monkeypatch.setattr(
        "app.services.registry_connectors.httpx.get",
        lambda *args, **kwargs: _FakeResp(
            200,
            {"verified": True, "entityName": "Unjha Spices Export Pvt Ltd", "status": "ACTIVE"},
        ),
    )
    BaseRegistryConnector.clear_cache()

    ok_check = client.post(f"/api/v1/verifications/{rec_id}/check", headers=h_sup)
    assert ok_check.status_code == 200, ok_check.text
    ok_data = ok_check.json()
    assert ok_data["connector_status"] == "verified"
    assert ok_data["connector_configured"] is True
    assert ok_data["verification"]["status"] == "pending"
    assert ok_data["verification"]["external_status"] == "verified"
    assert ok_data["verification"]["verified_at"] is None
    assert ok_data["evidence_file_id"] is not None

    with SessionLocal() as db:
        set_rls_context(db, user_id=uuid.UUID(sup["user"]["id"]), org_id=uuid.UUID(sup["org"]["id"]), role="admin", bypass=True)
        comp = db.query(Company).filter(Company.organization_id == uuid.UUID(sup["org"]["id"])).first()
        assert comp is not None
        assert comp.verification_status != "verified"
        assert comp.iec_number != "ABCDE1234F"

    # 3) Configured GSTIN connector returning 404 -> explicitly unverified & rejected
    gst_rec = client.post(
        "/api/v1/verifications",
        headers=h_sup,
        json={
            "verification_type": "GSTIN",
            "identifier_value": "24ABCDE1234F1Z5",
            "source_name": "GST Portal",
            "verification_scope": "GSTIN check",
        },
    ).json()
    monkeypatch.setenv("GSTIN_REGISTRY_API_BASE_URL", "https://registry.example.com")
    monkeypatch.setenv("GSTIN_REGISTRY_API_KEY", "gst-key")
    monkeypatch.setenv("GSTIN_REGISTRY_API_PATH", "/gstin/verify")
    monkeypatch.setattr(
        "app.services.registry_connectors.httpx.get",
        lambda *args, **kwargs: _FakeResp(404, {"detail": "not found"}),
    )
    BaseRegistryConnector.clear_cache()

    unverified_check = client.post(f"/api/v1/verifications/{gst_rec['id']}/check", headers=h_sup)
    assert unverified_check.status_code == 200, unverified_check.text
    uv_data = unverified_check.json()
    assert uv_data["connector_status"] == "unverified"
    assert uv_data["verification"]["status"] == "pending"
    assert uv_data["verification"]["external_status"] == "unverified"

    # Cross-tenant verification check forbidden/hidden by RLS for non-admin
    other = _register(client, org_type="buyer", country="US")
    assert (
        client.post(f"/api/v1/verifications/{rec_id}/check", headers=_headers(other["access_token"])).status_code
        in {403, 404}
    )

    # Admin can still read verifications list
    admin = _login_demo(client, "admin.demo@agroverse.example")
    admin_list = client.get("/api/v1/verifications", headers=_headers(admin["access_token"]))
    assert admin_list.status_code == 200


def test_tinyfish_status_connected_contract_and_diagnostics_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.trade_ai.ask.tinyfish_client import TinyFishClient

    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")
    monkeypatch.setenv("TINYFISH_ENABLED", "true")
    monkeypatch.setenv("TINYFISH_API_KEY", "")
    assert TinyFishClient().status()["status"] == "not_configured"
    admin = _headers(_login_demo(client, "admin.demo@agroverse.example")["access_token"])
    diag_missing = client.get("/api/v1/diagnostics", headers=admin)
    assert diag_missing.status_code == 200
    assert diag_missing.json()["ask_flags"]["tinyfish_status"] == "unavailable"

    monkeypatch.setenv("TINYFISH_API_KEY", "tf-test-key")
    assert TinyFishClient().status()["status"] == "configured_unverified"
    diag_ok = client.get("/api/v1/diagnostics", headers=admin)
    assert diag_ok.status_code == 200
    assert diag_ok.json()["ask_flags"]["tinyfish_status"] == "configured_unverified"


def test_trade_ai_stores_and_verification_record_work_on_sqlite() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models import Organization, User, VerificationRecord
    from app.services.trade_ai_store import SQLAlchemyOutreachDraftStore, SQLAlchemyResearchJobStore
    from app.trade_ai.schemas import (
        OutreachChannel,
        OutreachDraftRecord,
        ResearchJobRecord,
        ResearchJobStatus,
        ResearchJobType,
    )

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    for table in (
        Organization.__table__,
        User.__table__,
        ResearchJob.__table__,
        OutreachDraft.__table__,
        EmailSuppression.__table__,
        VerificationRecord.__table__,
    ):
        table.create(engine)

    sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    org_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    job_store = SQLAlchemyResearchJobStore(session_factory=sessions, admin_session_factory=sessions)
    draft_store = SQLAlchemyOutreachDraftStore(session_factory=sessions, admin_session_factory=sessions)

    saved_job = job_store.save(
        ResearchJobRecord(
            org_id=org_id,
            created_by_user_id=user_id,
            job_type=ResearchJobType.HS_CORRIDOR_ANALYSIS,
            title="SQLite corridor job",
            params={"hs_code": "100630"},
            status=ResearchJobStatus.QUEUED,
        )
    )
    assert job_store.count_active_for_org(org_id) == 1
    assert job_store.get(saved_job.job_id) is not None

    saved_draft = draft_store.save(
        OutreachDraftRecord(
            org_id=org_id,
            created_by_user_id=user_id,
            recipient_company="SQLite Buyer",
            recipient_contact="buyer@sqlite.example",
            channel=OutreachChannel.EMAIL,
            consent_basis="Verified opt-in",
            opt_in_verified=True,
            product_name="Basmati Rice",
            hs_code="100630",
            subject="Subject",
            body="Body",
        )
    )
    assert draft_store.get(saved_draft.draft_id) is not None
    draft_store.add_opt_out("buyer@sqlite.example")
    assert draft_store.is_opted_out("buyer@sqlite.example") is True
    engine.dispose()
