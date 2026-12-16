"""Integration tests for V2.5 ASK (/api/ask/*) and Section 7 Integrations (/api/v1/integrations/*)."""

from __future__ import annotations

import secrets
import time
from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.database import get_admin_session
from app.main import app
from app.models.ask import ContactObservation, DiscoveredCompany, EvidenceObservation, RegistryCheck
from app.models.intelligence import ResearchJob


@pytest.fixture(scope="module")
def client() -> TestClient:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, *, org_type: str = "buyer", country: str = "AE") -> dict:
    tag = secrets.token_hex(4)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"ask_{org_type}_{tag}@agrotest.example",
            "password": "StrongPassword#2026",
            "full_name": f"ASK Tester {tag}",
            "org_name": f"ASK Org {tag}",
            "org_type": org_type,
            "country_code": country,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_ask_conversation_job_sse_and_tenant_isolation(client: TestClient) -> None:
    u1 = _register(client, org_type="buyer", country="AE")
    u2 = _register(client, org_type="buyer", country="US")
    h1 = {"Authorization": f"Bearer {u1['access_token']}"}
    h2 = {"Authorization": f"Bearer {u2['access_token']}"}

    # Anonymous denied
    assert client.get("/api/ask/conversations").status_code == 401

    conv = client.post(
        "/api/ask/conversations",
        json={"title": "UAE Basmati Buyer Discovery", "default_mode": "auto", "default_depth": "quick"},
        headers=h1,
    )
    assert conv.status_code == 201, conv.text
    conv_id = conv.json()["id"]

    # Sending commits the job before responding; the scheduler executes it later.
    message_payload = {
        "content": "UAE mein genuine basmati rice buyers dhundo",
        "mode": "auto",
        "depth": "quick",
        "filters": {"country": "AE", "commodity": "basmati rice", "hs_code": "100630"},
        "max_records": 5,
    }
    message_headers = {**h1, "Idempotency-Key": f"ask-test-{secrets.token_hex(8)}"}
    msg_resp = client.post(
        f"/api/ask/conversations/{conv_id}/messages",
        json=message_payload,
        headers=message_headers,
    )
    assert msg_resp.status_code == 201, msg_resp.text
    job_id = msg_resp.json()["job"]["id"]
    assert msg_resp.json()["job"]["status"] == "queued"
    # Simulate an interrupted client response followed by the same submission.
    replay = client.post(f"/api/ask/conversations/{conv_id}/messages",
                         json=message_payload, headers=message_headers)
    assert replay.status_code == 201
    assert replay.json()["job"]["id"] == job_id
    assert replay.json()["message"]["id"] == msg_resp.json()["message"]["id"]
    from app.services.ask_dispatch import run_next_job

    for _ in range(100):
        current = client.get(f"/api/ask/jobs/{job_id}", headers=h1)
        if current.json()["status"] in {"completed", "partial"}:
            break
        if current.json()["status"] == "queued":
            # Other committed jobs may be ahead in the durable queue; keep
            # driving the real worker until this specific job reaches a result.
            if not run_next_job():
                time.sleep(0.05)
        else:
            # A concurrently running scheduler may own this job's lease.
            time.sleep(0.05)
    else:
        pytest.fail("ASK job was not completed by the background worker")
    completed = client.get(f"/api/ask/jobs/{job_id}", headers=h1)
    assert completed.json()["status"] in {"completed", "partial"}

    # Conversation now has user + assistant messages
    msgs = client.get(f"/api/ask/conversations/{conv_id}/messages", headers=h1)
    assert msgs.status_code == 200
    assert len(msgs.json()) >= 2

    # SSE stream emits events with id: <seq>, and Last-Event-ID=1 replays only >1
    sse_all = client.get(f"/api/ask/jobs/{job_id}/events", headers=h1)
    assert sse_all.status_code == 200
    assert "text/event-stream" in sse_all.headers["content-type"]
    assert "id: 1\n" in sse_all.text

    sse_resume = client.get(f"/api/ask/jobs/{job_id}/events", headers={**h1, "Last-Event-ID": "1"})
    assert sse_resume.status_code == 200
    assert "id: 1\n" not in sse_resume.text

    # Results endpoint returns structured output
    res = client.get(f"/api/ask/jobs/{job_id}/results", headers=h1)
    assert res.status_code == 200
    assert "answer_markdown" in res.json()

    pdf = client.get(f"/api/ask/jobs/{job_id}/report.pdf", headers=h1)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-")

    # Cross-tenant Org 2 cannot see Org 1 conversation, job, or SSE
    assert client.get(f"/api/ask/conversations/{conv_id}/messages", headers=h2).status_code == 404
    assert client.get(f"/api/ask/jobs/{job_id}", headers=h2).status_code == 404
    assert client.get(f"/api/ask/jobs/{job_id}/events", headers=h2).status_code == 404
    assert client.get(f"/api/ask/jobs/{job_id}/report.pdf", headers=h2).status_code == 404


def test_ask_datasets_monitors_vault_and_browser_ssrf(client: TestClient) -> None:
    u1 = _register(client, org_type="supplier", country="IN")
    u2 = _register(client, org_type="buyer", country="DE")
    h1 = {"Authorization": f"Bearer {u1['access_token']}"}
    h2 = {"Authorization": f"Bearer {u2['access_token']}"}

    # Provider status reports feature flags OFF
    prov = client.get("/api/ask/providers/status", headers=h1)
    assert prov.status_code == 200
    flags = prov.json()["feature_flags"]
    assert flags["ASK_OPTIONAL_INTEGRATIONS_ENABLED"] is False
    assert flags["ASK_MCP_CLIENT_ENABLED"] is False
    assert flags["ASK_MCP_SERVER_ENABLED"] is False

    # Browser SSRF blocks metadata endpoint
    ssrf = client.post(
        "/api/ask/browser/sessions",
        json={"start_url": "http://169.254.169.254/latest/meta-data", "timeout_minutes": 15},
        headers=h1,
    )
    assert ssrf.status_code == 422

    # Browser profile CRUD
    prof = client.post(
        "/api/ask/browser/profiles",
        json={"name": "APEDA Public Profile", "domain_scope": "apeda.gov.in", "consent_confirmed": True},
        headers=h1,
    )
    assert prof.status_code == 201
    prof_id = prof.json()["id"]
    assert len(client.get("/api/ask/browser/profiles", headers=h1).json()) == 1
    assert client.delete(f"/api/ask/browser/profiles/{prof_id}", headers=h2).status_code == 404

    # Vault stores secret encrypted and never exposes plaintext
    v = client.post(
        "/api/ask/vault",
        json={"name": "my_test_key", "domain_scope": "example.com", "secret_value": "sk-super-secret-value-999"},
        headers=h1,
    )
    assert v.status_code == 201
    assert "sk-super-secret-value-999" not in v.text
    v_list = client.get("/api/ask/vault", headers=h1).json()
    assert len(v_list) == 1
    assert "sk-super-secret-value-999" not in str(v_list)
    assert client.get("/api/ask/vault", headers=h2).json() == []

    # Monitor CRUD & run
    mon = client.post(
        "/api/ask/monitors",
        json={
            "name": "Rice Tender Watch",
            "target_type": "topic",
            "target_value": "HS 100630 UAE Rice Tenders",
            "condition_prompt": "Alert on new tender updates",
            "cadence_minutes": 60,
            "notify_in_app": True,
        },
        headers=h1,
    )
    assert mon.status_code == 201
    mon_id = mon.json()["id"]
    run1 = client.post(f"/api/ask/monitors/{mon_id}/run", headers=h1)
    assert run1.status_code == 200
    assert run1.json()["status"] == "unchanged"
    assert client.patch(f"/api/ask/monitors/{mon_id}", json={"status": "paused"}, headers=h1).json()["status"] == "paused"

    # Dataset create + CSV/XLSX/JSON export + approval submit
    ds = client.post(
        "/api/ask/datasets",
        json={
            "name": "India Rice Exporters",
            "prompt": "Find Indian rice exporters",
            "schema_json": [{"name": "company_name", "type": "string"}, {"name": "country", "type": "string"}],
            "filters_json": {"country": "IN", "commodity": "rice"},
            "target_count": 3,
        },
        headers=h1,
    )
    assert ds.status_code == 201, ds.text
    ds_id = ds.json()["id"]

    csv_exp = client.get(f"/api/ask/datasets/{ds_id}/export?format=csv", headers=h1)
    assert csv_exp.status_code == 200
    assert "text/csv" in csv_exp.headers["content-type"]

    xlsx_exp = client.get(f"/api/ask/datasets/{ds_id}/export?format=xlsx", headers=h1)
    assert xlsx_exp.status_code == 200
    assert xlsx_exp.content[:2] == b"PK"  # XLSX zip header

    json_exp = client.get(f"/api/ask/datasets/{ds_id}/export?format=json", headers=h1)
    assert json_exp.status_code == 200


def test_rfq_watch_runs_research_and_creates_customer_dataset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _register(client, org_type="buyer", country="AE")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    def fake_execute_ask_job(db, *, job, org_id, user_id, role, dataset_id=None):
        job.status = "completed"
        job.provider_used = "deterministic"
        job.result_summary = {"answer_markdown": "Scheduled research completed."}
        db.commit()
        return job

    monkeypatch.setattr("app.services.ask_store.execute_ask_job", fake_execute_ask_job)
    monitor = client.post(
        "/api/ask/monitors",
        json={
            "name": "Wheat Buyer Research",
            "target_type": "rfq_watch",
            "target_value": "Find 12 wheat buyers in UAE",
            "condition_prompt": "Prioritize active procurement requirements",
            "cadence_minutes": 60,
            "notify_in_app": True,
        },
        headers=headers,
    )
    assert monitor.status_code == 201, monitor.text

    run = client.post(f"/api/ask/monitors/{monitor.json()['id']}/run", headers=headers)
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "unchanged"
    assert "customer dataset baseline" in run.json()["diff_summary"].lower()

    datasets = client.get("/api/ask/datasets", headers=headers)
    assert datasets.status_code == 200
    assert any(item["name"] == "Monitor customers — Wheat Buyer Research" for item in datasets.json())

    jobs = client.get("/api/ask/jobs", headers=headers)
    assert jobs.status_code == 200
    assert any(item["job_type"] == "ask_research" for item in jobs.json())


def test_section7_integrations_catalog_lifecycle_and_default_off(client: TestClient) -> None:
    u1 = _register(client, org_type="supplier", country="IN")
    h1 = {"Authorization": f"Bearer {u1['access_token']}"}

    cat = client.get("/api/v1/integrations/catalog", headers=h1)
    assert cat.status_code == 200
    slugs = {c["slug"] for c in cat.json()}
    assert "ag-source-apeda-local" in slugs

    # Install built-in read-only plugin, test, enable, disable, rollback, uninstall
    inst = client.post("/api/v1/integrations/ag-source-apeda-local/install", headers=h1)
    assert inst.status_code == 201
    inst_id = inst.json()["id"]
    assert inst.json()["is_enabled"] is False

    test_res = client.post(f"/api/v1/integrations/{inst_id}/test", headers=h1)
    assert test_res.status_code == 200
    assert test_res.json()["status"] == "connected"

    en = client.post(f"/api/v1/integrations/{inst_id}/enable", headers=h1)
    assert en.status_code == 200
    assert en.json()["is_enabled"] is True

    tools = client.get(f"/api/v1/integrations/{inst_id}/tools", headers=h1)
    assert tools.status_code == 200
    assert len(tools.json()) >= 1

    dis = client.post(f"/api/v1/integrations/{inst_id}/disable", headers=h1)
    assert dis.status_code == 200
    assert dis.json()["is_enabled"] is False

    rb = client.post(f"/api/v1/integrations/{inst_id}/rollback", headers=h1)
    assert rb.status_code == 200

    un = client.post(f"/api/v1/integrations/{inst_id}/uninstall", headers=h1)
    assert un.status_code == 204


@pytest.mark.parametrize("enabled", [True, False])
def test_upload_persists_chunk_embeddings(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    import uuid

    from app.core.database import db_session_with_rls
    from app.core.security import decode_jwt_token
    from app.models.ask import AskDocumentChunk

    token = _register(client)["access_token"]
    auth = decode_jwt_token(token, expected_type="access")
    monkeypatch.setattr(
        "app.api.ask.embed_texts",
        lambda texts: [[float(i + 1)] + [0.0] * 767 for i in range(len(texts))] if enabled else None,
    )
    response = client.post(
        "/api/ask/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("test.txt", b"Test shipment reference. " * 250, "text/plain")},
    )
    assert response.status_code == 201
    with db_session_with_rls(user_id=auth["sub"], org_id=auth["org_id"], role=auth["role"]) as db:
        rows = (
            db.query(AskDocumentChunk)
            .filter_by(document_id=uuid.UUID(response.json()["id"]))
            .order_by(AskDocumentChunk.chunk_index)
            .all()
        )
        assert len(rows) > 1
        for index, row in enumerate(rows):
            if not enabled:
                assert row.embedding is None
                continue
            assert row.embedding is not None
            assert len(row.embedding) == 768
            assert row.embedding[0] == index + 1


def test_upload_provider_failure_leaves_no_document(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.database import db_session_with_rls
    from app.core.security import decode_jwt_token
    from app.models.ask import AskDocument
    from app.services.ask_embeddings import EmbeddingProviderError

    def unavailable(texts):
        raise EmbeddingProviderError("Test provider unavailable")

    token = _register(client)["access_token"]
    auth = decode_jwt_token(token, expected_type="access")
    monkeypatch.setattr("app.api.ask.embed_texts", unavailable)
    response = client.post(
        "/api/ask/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("failed.txt", b"Synthetic document.", "text/plain")},
    )
    assert response.status_code == 503
    with db_session_with_rls(user_id=auth["sub"], org_id=auth["org_id"], role=auth["role"]) as db:
        assert db.query(AskDocument).filter_by(organization_id=auth["org_id"]).count() == 0


def test_ask_pdf_preserves_structured_evidence_and_tenant_scope(client: TestClient) -> None:
    # Other cases share this module client and may have used its signup budget.
    app.state.security_runtime.rate_limiter.reset()
    owner = _register(client, country="AE")
    peer = _register(client, country="IN")
    org_id = UUID(owner["org"]["id"])
    user_id = UUID(owner["user"]["id"])
    grade_url = "https://rfq.example/listing/1121-steam/" + "long-reference-" * 15
    registry_url = "https://registry.example/records/fixture-supplier"
    contact_url = "https://supplier.example/contact/export-team"
    citation_url = "https://research.example/docs/fixture-route"
    other_url = "https://peer.example/private-listing"
    dated = datetime(2026, 12, 2, 8, 30, tzinfo=timezone.utc)
    narrative = "100 MT of 1121 Steam to Jebel Ali (CIF)."
    with get_admin_session() as db:
        job = ResearchJob(
            organization_id=org_id, requested_by_user_id=user_id, job_type="ask_research",
            status="completed", query_params={"goal": "Synthetic 1121 Steam research"},
            result_summary={
                "answer_markdown": narrative,
                "limitations": ["Legal buyer identity and request expiry were not verified."],
                "citations": [
                    {"title": "Route background", "url": citation_url},
                    {"title": "Non-web reference", "url": "mailto:fixture@example.invalid"},
                ],
            },
        )
        db.add(job)
        db.flush()
        company = DiscoveredCompany(
            organization_id=org_id, job_id=job.id, legal_name="Synthetic supplier",
            website="https://supplier.example", country_code="IN", company_type="supplier",
        )
        db.add(company)
        db.flush()
        db.add_all([
            EvidenceObservation(
                organization_id=org_id, job_id=job.id, field_name="rice grade",
                field_value="1121 Steam", source_url=grade_url, source_type="marketplace listing",
                provider_name="Synthetic marketplace", retrieved_at=dated,
                limitations="Posting date and expiry are not listed.",
            ),
            RegistryCheck(
                organization_id=org_id, discovered_company_id=company.id,
                registry_type="IEC", jurisdiction="IN", status="restricted_manual",
                source_url=registry_url, checked_at=dated,
            ),
            ContactObservation(
                organization_id=org_id, discovered_company_id=company.id, contact_type="email",
                normalized_value="export@supplier.example", source_url=contact_url, retrieved_at=dated,
            ),
            EvidenceObservation(
                organization_id=UUID(peer["org"]["id"]), job_id=job.id, field_name="peer private evidence",
                source_url=other_url, source_type="listing", provider_name="Synthetic",
            ),
        ])
        db.commit()

    endpoint = f"/api/ask/jobs/{job.id}/report.pdf"
    response = client.get(endpoint, headers={"Authorization": f"Bearer {owner['access_token']}"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    reader = PdfReader(BytesIO(response.content))
    rendered = "\n".join(page.extract_text() for page in reader.pages)
    assert narrative in rendered
    for field in (
        "Source evidence", "rice grade", "Registry source - IEC", "Contact source - email",
        "Route background", "2026-12-02", "Legal buyer identity and request expiry were not verified.",
        "Posting date and expiry are not listed.", "Capacity: not confirmed",
    ):
        assert field in rendered
    compact = "".join(rendered.split())
    links = {
        str(annot.get_object()["/A"]["/URI"])
        for page in reader.pages
        for annot in page.get("/Annots", [])
    }
    assert links == {grade_url, registry_url, contact_url, citation_url}
    assert all(url in compact for url in links)
    assert other_url not in compact
    assert client.get(endpoint, headers={"Authorization": f"Bearer {peer['access_token']}"}).status_code == 404
