"""Integration tests for Section C: Sales & Outreach, Gmail OAuth, Drive Import, and Local Email Inbox."""

from __future__ import annotations

import secrets
import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models.ask import ContactObservation, DiscoveredCompany, EvidenceObservation
from app.models.intelligence import ResearchJob


@pytest.fixture(scope="module")
def client() -> TestClient:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, *, org_type: str = "supplier", country: str = "IN") -> dict:
    tag = secrets.token_hex(4)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"secc_{tag}@agrotest.example",
            "password": "StrongPassword#2026",
            "full_name": f"Section C Tester {tag}",
            "org_name": f"Section C Org {tag}",
            "org_type": org_type,
            "country_code": country,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_import_from_ask_pagination_opt_in_draft_lifecycle_and_local_inbox(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("OUTREACH_DELIVERY_ENABLED", "true")
    monkeypatch.setenv("EMAIL_BACKEND", "local_inbox")
    monkeypatch.setenv("LOCAL_EMAIL_INBOX_PATH", str(tmp_path / "inbox"))
    get_settings.cache_clear()
    try:
        user = _register(client)
        headers = {"Authorization": f"Bearer {user['access_token']}"}
        claims = decode_jwt_token(user["access_token"], expected_type="access")
        org_id = uuid.UUID(claims["org_id"])
        user_id = uuid.UUID(claims["sub"])

        # Seed a completed ASK research job with discovered companies + evidence + contacts.
        with db_session_with_rls(user_id=user_id, org_id=org_id, role=claims["role"]) as db:
            job = ResearchJob(
                organization_id=org_id,
                requested_by_user_id=user_id,
                job_type="ask_auto",
                mode="auto",
                depth="quick",
                query_params={"query": "UAE Basmati Rice buyers"},
                status="completed",
            )
            db.add(job)
            db.flush()

            comp_ae = DiscoveredCompany(
                job_id=job.id,
                organization_id=org_id,
                legal_name="Gulf Basmati Foods LLC",
                website="https://gulfbasmati.example",
                country_code="AE",
                company_type="buyer",
                categories_json=["grains-rice"],
                hs_codes_json=["100630"],
            )
            comp_us = DiscoveredCompany(
                job_id=job.id,
                organization_id=org_id,
                legal_name="Pacific Spice Imports Inc",
                website="https://pacificspice.example",
                country_code="US",
                company_type="buyer",
                categories_json=["spices"],
                hs_codes_json=["091030"],
            )
            db.add_all([comp_ae, comp_us])
            db.flush()

            db.add(
                ContactObservation(
                    organization_id=org_id,
                    discovered_company_id=comp_ae.id,
                    contact_type="email",
                    normalized_value="procurement@gulfbasmati.example",
                    label="procurement",
                    source_url="https://gulfbasmati.example/contact",
                )
            )
            db.add(EvidenceObservation(
                organization_id=org_id, discovered_company_id=comp_ae.id, job_id=job.id,
                field_name="business_email", field_value="procurement@gulfbasmati.example",
                source_url="https://gulfbasmati.example/contact", source_type="public_web", provider_name="synthetic_fixture",
                excerpt="Business procurement email: procurement@gulfbasmati.example",
            ))
            db.add(EvidenceObservation(
                organization_id=org_id, discovered_company_id=comp_ae.id, job_id=job.id,
                field_name="legal_name", field_value="Gulf Basmati Foods LLC",
                source_url="https://gulfbasmati.example/about", source_type="public_web",
                provider_name="synthetic_fixture", excerpt="Gulf Basmati Foods LLC",
            ))
            db.add(
                EvidenceObservation(
                    organization_id=org_id,
                    discovered_company_id=comp_ae.id,
                    job_id=job.id,
                    field_name="trade_activity",
                    field_value="Imports 400 MT/month of 1121 Sella Basmati rice.",
                    source_url="https://gulfbasmati.example/imports",
                    source_type="trade_directory",
                    provider_name="searxng",
                    excerpt="Regular basmati consignments at Jebel Ali Port.",
                )
            )
            db.commit()
            job_id = str(job.id)
            comp_ae_id = str(comp_ae.id)

        # 1. Import to Outreach from /ask preserves unknown/unverified compliance posture.
        imp = client.post(
            "/api/v1/outreach/import-from-ask",
            json={"job_id": job_id},
            headers=headers,
        )
        assert imp.status_code == 200, imp.text
        imp_data = imp.json()
        assert imp_data["imported_count"] == 2
        assert imp_data["skipped_count"] == 0
        gulf = next(p for p in imp_data["prospects"] if p["company_name"] == "Gulf Basmati Foods LLC")
        assert gulf["contact_status"] == "unknown"
        assert gulf["opt_in_verified"] is False
        assert gulf["source_job_id"] == job_id
        assert gulf["contact_email"] == "procurement@gulfbasmati.example"

        # Deduplication on repeat import of the same company
        imp2 = client.post(
            "/api/v1/outreach/import-from-ask",
            json={"job_id": job_id, "discovered_company_ids": [comp_ae_id]},
            headers=headers,
        )
        assert imp2.status_code == 200, imp2.text
        assert imp2.json()["imported_count"] == 0
        assert imp2.json()["skipped_count"] == 1

        # Copied ASK evidence must be present on OutreachProspect
        ev_list = client.get(f"/api/v1/outreach/prospects/{gulf['id']}/evidence", headers=headers)
        assert ev_list.status_code == 200, ev_list.text
        assert any("1121 Sella Basmati" in row["claim"] for row in ev_list.json())

        # 2. Pagination & country/role filters on /outreach/prospects/page
        page_ae = client.get(
            "/api/v1/outreach/prospects/page",
            params={"country": "AE", "role": "buyer", "limit": 10, "offset": 0},
            headers=headers,
        )
        assert page_ae.status_code == 200, page_ae.text
        assert page_ae.json()["total"] == 1
        assert page_ae.json()["items"][0]["company_name"] == "Gulf Basmati Foods LLC"

        page_slice = client.get(
            "/api/v1/outreach/prospects/page",
            params={"limit": 1, "offset": 1},
            headers=headers,
        )
        assert page_slice.status_code == 200, page_slice.text
        assert page_slice.json()["total"] == 2
        assert len(page_slice.json()["items"]) == 1

        # 3. Draft creation + inline edit + send blocked until verified & opted-in
        draft_res = client.post(
            "/api/v1/outreach/drafts",
            json={
                "prospect_id": gulf["id"],
                "subject": "Initial Basmati Rice Inquiry",
                "body": "Hello Tariq,\n\nSharing our 1121 Sella Basmati export spec sheet.",
                "evidence_ids": [ev_list.json()[0]["id"]],
            },
            headers=headers,
        )
        assert draft_res.status_code == 201, draft_res.text
        draft_id = draft_res.json()["id"]

        patch_res = client.patch(
            f"/api/v1/outreach/drafts/{draft_id}",
            json={
                "subject": "Updated: Basmati Export Quote",
                "body": "Hello Tariq,\n\nAttached FOB Mundra rates for 1121 Sella Basmati.",
            },
            headers=headers,
        )
        assert patch_res.status_code == 200, patch_res.text
        assert patch_res.json()["subject"] == "Updated: Basmati Export Quote"

        approve_res = client.post(
            f"/api/v1/outreach/drafts/{draft_id}/approve",
            json={"approval_confirmed": True, "content_hash": patch_res.json()["content_hash"]},
            headers=headers,
        )
        assert approve_res.status_code == 200, approve_res.text
        assert approve_res.json()["status"] == "approved"

        # Blocked before verified email & opt-in
        blocked_send = client.post(f"/api/v1/outreach/drafts/{draft_id}/send", headers=headers)
        assert blocked_send.status_code == 409

        # Verify email + mark opt-in
        ver_res = client.post(
            f"/api/v1/outreach/prospects/{gulf['id']}/verify-email",
            json={
                "verdict": "verified",
                "verification_source": "company-contact-page",
                "verification_url": "https://gulfbasmati.example/contact",
            },
            headers=headers,
        )
        assert ver_res.status_code == 200, ver_res.text
        assert ver_res.json()["contact_status"] == "verified"

        opt_res = client.patch(
            f"/api/v1/outreach/prospects/{gulf['id']}/opt-in",
            json={"opt_in_verified": True, "opt_in_basis": "Public procurement inquiry portal"},
            headers=headers,
        )
        assert opt_res.status_code == 200, opt_res.text
        assert opt_res.json()["opt_in_verified"] is True

        # Now send succeeds via local_inbox and appears in dev Local Email Inbox viewer!
        send_res = client.post(f"/api/v1/outreach/drafts/{draft_id}/send", headers=headers)
        assert send_res.status_code == 200, send_res.text
        assert send_res.json()["status"] == "sent"
        assert send_res.json()["provider_used"] == "local_inbox"

        inbox_res = client.get("/api/v1/outreach/local-inbox", headers=headers)
        assert inbox_res.status_code == 200, inbox_res.text
        msgs = inbox_res.json()["messages"]
        assert any(m["subject"] == "Updated: Basmati Export Quote" for m in msgs)

        # Reject workflow on a separate prospect + evidence row + draft
        p2 = client.post(
            "/api/v1/outreach/prospects",
            json={
                "company_name": "Red Sea Spice Co",
                "role": "buyer",
                "country": "SA",
                "contact_email": "buyer@redseaspice.example",
            },
            headers=headers,
        )
        assert p2.status_code == 201, p2.text
        p2_id = p2.json()["id"]
        ev2 = client.post(
            f"/api/v1/outreach/prospects/{p2_id}/evidence",
            json={
                "source_url": "https://redseaspice.example/about",
                "evidence_kind": "company_profile",
                "claim": "Wholesale cardamom and pepper importer in Jeddah.",
                "confidence": 80,
            },
            headers=headers,
        )
        assert ev2.status_code == 201, ev2.text
        draft2 = client.post(
            "/api/v1/outreach/drafts",
            json={
                "prospect_id": p2_id,
                "subject": "Follow-up draft to reject",
                "body": "Second follow-up body.",
                "evidence_ids": [ev2.json()["id"]],
            },
            headers=headers,
        )
        assert draft2.status_code == 201, draft2.text
        rej = client.post(f"/api/v1/outreach/drafts/{draft2.json()['id']}/reject", headers=headers)
        assert rej.status_code == 200, rej.text
        assert rej.json()["status"] == "rejected"

        # Local inbox blocked in production
        monkeypatch.setenv("APP_ENV", "production")
        get_settings.cache_clear()
        prod_inbox = client.get("/api/v1/outreach/local-inbox", headers=headers)
        assert prod_inbox.status_code == 403
    finally:
        get_settings.cache_clear()


def test_gmail_oauth_connect_flow_and_vault_storage(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _register(client)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    st0 = client.get("/api/v1/outreach/gmail/status", headers=headers)
    assert st0.status_code == 200, st0.text
    assert st0.json()["connected"] is False

    # Save OAuth client + refresh token via guided Vault credentials endpoint
    saved = client.post(
        "/api/v1/outreach/gmail/credentials",
        json={
            "client_id": "test-client-id.apps.googleusercontent.com",
            "client_secret": "test-client-secret-value",
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    saved_data = saved.json()
    assert saved_data["has_client_credentials"] is True
    assert "test-client-secret-value" not in saved.text

    # Start OAuth authorization URL
    oauth_start = client.post(
        "/api/v1/outreach/gmail/oauth/start",
        json={"redirect_uri": "http://localhost:8001/api/v1/outreach/gmail/oauth/callback"},
        headers=headers,
    )
    assert oauth_start.status_code == 200, oauth_start.text
    auth_url = oauth_start.json()["authorize_url"]
    assert auth_url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    state_val = parse_qs(urlparse(auth_url).query)["state"][0]

    # Mock Google token endpoint during callback
    monkeypatch.setattr(
        "app.services.gmail_oauth.httpx.post",
        lambda url, data, timeout: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "access_token": "ya29.mock-access-token",
                "refresh_token": "1//mock-refresh-token",
                "expires_in": 3600,
            },
        ),
    )

    cb = client.get(
        "/api/v1/outreach/gmail/oauth/callback",
        params={"code": "mock-auth-code", "state": state_val},
        follow_redirects=False,
    )
    assert cb.status_code == 302, cb.text
    assert cb.headers["location"].endswith("/outreach?gmail=connected")

    st1 = client.get("/api/v1/outreach/gmail/status", headers=headers)
    assert st1.status_code == 200, st1.text
    assert st1.json()["connected"] is True
    assert st1.json()["has_access_token"] is True
    assert st1.json()["has_refresh_token"] is True
    assert "ya29.mock-access-token" not in st1.text

    disc = client.delete("/api/v1/outreach/gmail/credentials", headers=headers)
    assert disc.status_code == 200, disc.text
    assert disc.json()["connected"] is False


def test_google_drive_listing_and_import_into_ask(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _register(client)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Gate closed by default
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "false")
    blocked = client.get("/api/ask/drive/files", headers=headers)
    assert blocked.status_code == 403

    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")
    monkeypatch.setattr("app.api.ask.embed_texts", lambda texts: None)

    inst = client.post("/api/v1/integrations/google-workspace-optional/install", headers=headers)
    assert inst.status_code == 201, inst.text
    inst_id = inst.json()["id"]

    cfg = client.post(
        f"/api/v1/integrations/{inst_id}/configure",
        json={"config_json": {}, "secret_value": "ya29.drive-secret-token"},
        headers=headers,
    )
    assert cfg.status_code == 403
    # Grant a synthetic administrator in this test organization before configuring a connector.
    from app.core.database import get_admin_session
    from app.models import Membership

    claims = decode_jwt_token(user["access_token"], expected_type="access")
    db = get_admin_session()
    try:
        membership = db.query(Membership).filter(Membership.user_id == uuid.UUID(claims["sub"]),
                                                  Membership.organization_id == uuid.UUID(claims["org_id"])).one()
        membership.role = "admin"
        db.commit()
    finally:
        db.close()
    cfg = client.post(
        f"/api/v1/integrations/{inst_id}/configure",
        json={"config_json": {}, "secret_value": "ya29.drive-secret-token"}, headers=headers,
    )
    assert cfg.status_code == 200, cfg.text

    en = client.post(f"/api/v1/integrations/{inst_id}/enable", headers=headers)
    assert en.status_code == 200, en.text

    def fake_drive_get(url: str, headers: dict, params: dict, timeout: float):
        assert headers["Authorization"] == "Bearer ya29.drive-secret-token"
        if url.endswith("/files"):
            return SimpleNamespace(
                raise_for_status=lambda: None,
                json=lambda: {
                    "files": [
                        {
                            "id": "drive-sheet-1",
                            "name": "Rice Export Contract Schedule",
                            "mimeType": "application/vnd.google-apps.spreadsheet",
                            "modifiedTime": "2026-12-01T10:00:00Z",
                        }
                    ]
                },
            )
        if url.endswith("/files/drive-sheet-1"):
            return SimpleNamespace(
                raise_for_status=lambda: None,
                json=lambda: {
                    "id": "drive-sheet-1",
                    "name": "Rice Export Contract Schedule",
                    "mimeType": "application/vnd.google-apps.spreadsheet",
                },
            )
        if url.endswith("/files/drive-sheet-1/export"):
            return SimpleNamespace(
                raise_for_status=lambda: None,
                content=b"Buyer,Commodity,VolumeMT,DeliveryDate\nGulf Basmati,1121 Sella,400,2026-12-30\n",
            )
        raise AssertionError(f"Unexpected Drive URL: {url}")

    monkeypatch.setattr("app.services.google_drive.httpx.get", fake_drive_get)

    listed = client.get("/api/ask/drive/files", headers=headers)
    assert listed.status_code == 200, listed.text
    files = listed.json()["files"]
    assert len(files) == 1
    assert files[0]["id"] == "drive-sheet-1"

    imported = client.post("/api/ask/drive/import", json={"file_id": "drive-sheet-1"}, headers=headers)
    assert imported.status_code == 201, imported.text
    doc = imported.json()
    assert doc["original_filename"] == "Rice_Export_Contract_Schedule.csv"
    assert doc["status"] == "ready"
    assert doc["size_bytes"] > 0
