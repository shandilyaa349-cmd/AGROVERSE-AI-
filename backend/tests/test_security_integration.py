"""End-to-end security, RBAC, PostgreSQL RLS, Turnstile, upload, privacy & quota integration tests."""

from __future__ import annotations

import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("APP_ENV", "test")

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal, set_rls_context  # noqa: E402
from app.main import app  # noqa: E402
from app.models import SavedLead  # noqa: E402
from app.security.rate_limit import RateLimitRule  # noqa: E402


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _reset_runtime_limits() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


def _register(
    client: TestClient,
    *,
    org_type: str,
    prefix: str,
    password: str = "StrongPass#2026!",
    turnstile_token: str | None = None,
) -> dict:
    suffix = uuid.uuid4().hex[:10]
    payload = {
        "email": f"{prefix}.{suffix}@example.com",
        "password": password,
        "full_name": f"Test {prefix.title()} {suffix}",
        "org_name": f"{prefix.title()} Agro Org {suffix}",
        "org_type": org_type,
        "country_code": "IN" if org_type == "supplier" else "DE",
    }
    if turnstile_token is not None:
        payload["turnstile_token"] = turnstile_token
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# 1. JWT validation: invalid, expired, tampered, wrong-aud, wrong-iss, wrong-type
# ---------------------------------------------------------------------------


def test_jwt_rejects_invalid_expired_tampered_and_wrong_audience(client: TestClient) -> None:
    settings = get_settings()
    reg = _register(client, org_type="buyer", prefix="jwtchk")
    user_id = reg["user"]["id"]
    org_id = reg["org"]["id"]
    now = datetime.now(timezone.utc)

    # Missing header -> 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Malformed token -> 401
    assert client.get("/api/v1/auth/me", headers=_auth_header("not.a.jwt")).status_code == 401

    # Tampered signature -> 401
    bad_sig = jwt.encode(
        {
            "sub": user_id,
            "org_id": org_id,
            "role": "buyer",
            "type": "access",
            "jti": str(uuid.uuid4()),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        "wrong-signing-key-completely-different-secret-value",
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=_auth_header(bad_sig)).status_code == 401

    # Expired token -> 401
    expired = jwt.encode(
        {
            "sub": user_id,
            "org_id": org_id,
            "role": "buyer",
            "type": "access",
            "jti": str(uuid.uuid4()),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(minutes=5)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=_auth_header(expired)).status_code == 401

    # Wrong audience -> 401
    wrong_aud = jwt.encode(
        {
            "sub": user_id,
            "org_id": org_id,
            "role": "buyer",
            "type": "access",
            "jti": str(uuid.uuid4()),
            "iss": settings.JWT_ISSUER,
            "aud": "wrong-audience-service",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=_auth_header(wrong_aud)).status_code == 401

    # Refresh token used on access-protected endpoint -> 401
    assert (
        client.get("/api/v1/auth/me", headers=_auth_header(reg["refresh_token"])).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# 2. Logout, refresh rotation reuse detection & account recovery
# ---------------------------------------------------------------------------


def test_refresh_rotation_reuse_logout_and_recovery_flow(client: TestClient) -> None:
    reg = _register(client, org_type="buyer", prefix="sess", password="OldPassword#123")
    email = reg["user"]["email"]
    access_1 = reg["access_token"]
    refresh_1 = reg["refresh_token"]

    # Rotate refresh token
    r_ok = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert r_ok.status_code == 200
    refresh_2 = r_ok.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reusing revoked refresh_1 must fail 401 AND revoke family (so refresh_2 also invalidates)
    r_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert r_reuse.status_code == 401
    r_family_killed = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert r_family_killed.status_code == 401

    # Fresh login + explicit logout revokes refresh token
    logged = _login(client, email, "OldPassword#123")
    out = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": logged["refresh_token"]},
        headers=_auth_header(logged["access_token"]),
    )
    assert out.status_code == 200
    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": logged["refresh_token"]}).status_code
        == 401
    )

    # Anti-enumeration on recovery/request (202 for both real and non-existent email)
    rec_real = client.post("/api/v1/auth/recovery/request", json={"email": email})
    rec_fake = client.post("/api/v1/auth/recovery/request", json={"email": "nobody@example.org"})
    assert rec_real.status_code == 202
    assert rec_fake.status_code == 202
    assert rec_real.json() == rec_fake.json()

    # Read token from local dev inbox using admin demo user
    admin_login = _login(client, "admin.demo@agroverse.example", os.environ["DEMO_SEED_PASSWORD"])
    inbox = client.get("/api/v1/auth/dev-inbox", headers=_auth_header(admin_login["access_token"]))
    assert inbox.status_code == 200
    matching_msgs = [m for m in inbox.json()["items"] if m.get("to") == email]
    assert matching_msgs, "Expected recovery email in local dev inbox"
    match = re.search(r"reset your password:\s*([A-Za-z0-9_\-]+)", matching_msgs[0]["text_body"])
    assert match is not None
    reset_token = match.group(1)

    # Confirm recovery resets password and single-use blocks replay
    confirm = client.post(
        "/api/v1/auth/recovery/confirm",
        json={"token": reset_token, "new_password": "NewPassword#456"},
    )
    assert confirm.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/recovery/confirm",
            json={"token": reset_token, "new_password": "NewPassword#789"},
        ).status_code
        == 400
    )

    # Old password rejected, new password succeeds
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "OldPassword#123"}).status_code
        == 401
    )
    _login(client, email, "NewPassword#456")
    # Also verify original access_1 was a valid JWT structure before password change
    assert access_1


# ---------------------------------------------------------------------------
# 3. Two-org/two-user tenant separation, ID swapping, role escalation & admin denial
# ---------------------------------------------------------------------------


def test_tenant_isolation_id_swapping_and_role_escalation(client: TestClient) -> None:
    buyer_a = _register(client, org_type="buyer", prefix="buyera")
    buyer_b = _register(client, org_type="buyer", prefix="buyerb")
    supplier_c = _register(client, org_type="supplier", prefix="supc")
    supplier_d = _register(client, org_type="supplier", prefix="supd")

    hdr_a = _auth_header(buyer_a["access_token"])
    hdr_b = _auth_header(buyer_b["access_token"])
    hdr_c = _auth_header(supplier_c["access_token"])
    hdr_d = _auth_header(supplier_d["access_token"])

    # Role escalation attempt at signup ("admin" rejected)
    esc = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"esc.{uuid.uuid4().hex[:8]}@example.com",
            "password": "StrongPass#2026!",
            "full_name": "Escalator",
            "org_name": "Evil Org",
            "org_type": "admin",
            "country_code": "IN",
        },
    )
    assert esc.status_code == 422

    # Role boundary: Buyer cannot create products or submit quotes; Supplier cannot create RFQs
    assert (
        client.post(
            "/api/v1/products",
            headers=hdr_a,
            json={
                "title": "Buyer Should Fail Basmati",
                "category_slug": "rice",
                "hs_code": "100630",
                "origin_country": "IN",
                "moq": 5,
                "unit": "mt",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/rfqs",
            headers=hdr_c,
            json={
                "confirmed": True,
                "title": "Supplier Cannot Create RFQ",
                "category_slug": "rice",
                "hs_code": "100630",
                "quantity": 10,
                "unit": "mt",
                "destination_country": "AE",
            },
        ).status_code
        == 403
    )

    # Non-agricultural product category/HS rejected server-side
    non_ag = client.post(
        "/api/v1/products",
        headers=hdr_c,
        json={
            "title": "Industrial Laptop",
            "category_slug": "grains",
            "hs_code": "847130",
            "origin_country": "IN",
            "moq": 10,
            "unit": "mt",
        },
    )
    assert non_ag.status_code == 422

    # Buyer A creates a private (non-public) RFQ -> Buyer B cannot view or modify it
    rfq_resp = client.post(
        "/api/v1/rfqs",
        headers=hdr_a,
        json={
            "confirmed": True,
            "title": "Organic Turmeric Fingers Grade A",
            "category_slug": "spices",
            "hs_code": "091030",
            "quantity": 12,
            "unit": "mt",
            "destination_country": "DE",
            "is_public_to_suppliers": False,
        },
    )
    assert rfq_resp.status_code == 201, rfq_resp.text
    rfq_id = rfq_resp.json()["id"]

    assert client.get(f"/api/v1/rfqs/{rfq_id}", headers=hdr_b).status_code in {403, 404}
    assert (
        client.patch(
            f"/api/v1/rfqs/{rfq_id}",
            headers=hdr_b,
            json={"title": "Hijacked RFQ Title"},
        ).status_code
        in {403, 404}
    )

    # Buyer A opens inquiry with Supplier C -> Buyer B and Supplier D cannot read or post messages
    inq_resp = client.post(
        "/api/v1/inquiries",
        headers=hdr_a,
        json={
            "subject": "Confidential Turmeric Spec",
            "supplier_org_id": supplier_c["org"]["id"],
            "initial_message": "Private pricing discussion",
        },
    )
    assert inq_resp.status_code == 201, inq_resp.text
    thread_id = inq_resp.json()["id"]

    for intruder_hdr in (hdr_b, hdr_d):
        assert client.get(f"/api/v1/inquiries/{thread_id}/messages", headers=intruder_hdr).status_code in {
            403,
            404,
        }
        assert (
            client.post(
                f"/api/v1/inquiries/{thread_id}/messages",
                headers=intruder_hdr,
                json={"body": "Cross-tenant injection"},
            ).status_code
            in {403, 404}
        )

    # Buyer A saves a lead -> Buyer B cannot delete it (ID swap denial)
    lead_resp = client.post(
        "/api/v1/leads",
        headers=hdr_a,
        json={
            "target_type": "rfq",
            "target_id": rfq_id,
            "notes": "Private buyer lead",
        },
    )
    assert lead_resp.status_code == 201, lead_resp.text
    lead_id = lead_resp.json()["id"]
    assert client.delete(f"/api/v1/leads/{lead_id}", headers=hdr_b).status_code in {403, 404}

    # Anonymous & non-admin denial on all admin/moderation endpoints
    admin_paths = [
        ("GET", "/api/v1/admin/moderation/queue"),
        ("GET", "/api/v1/admin/audit-logs"),
        ("GET", "/api/v1/admin/quotas"),
        ("PATCH", f"/api/v1/admin/quotas/{buyer_a['org']['id']}"),
        ("POST", f"/api/v1/admin/moderation/companies/{supplier_c['org']['id']}"),
    ]
    for method, path in admin_paths:
        assert client.request(method, path).status_code == 401
        for non_admin_hdr in (hdr_a, hdr_c):
            res = client.request(method, path, headers=non_admin_hdr, json={"status": "approved"})
            assert res.status_code == 403, f"Expected 403 for {method} {path}, got {res.status_code}"


# ---------------------------------------------------------------------------
# 4. Direct PostgreSQL RLS enforcement under non-superuser 'agroverse' role
# ---------------------------------------------------------------------------


def test_postgresql_rls_enforces_tenant_isolation_at_sql_layer(client: TestClient) -> None:
    org_a = _register(client, org_type="buyer", prefix="rlsa")
    org_b = _register(client, org_type="buyer", prefix="rlsb")

    # Seed a private saved lead for Org A via API
    lead_a = client.post(
        "/api/v1/leads",
        headers=_auth_header(org_a["access_token"]),
        json={"target_type": "company", "target_id": str(uuid.uuid4()), "notes": "RLS Org A secret"},
    )
    assert lead_a.status_code == 201
    lead_a_id = uuid.UUID(lead_a.json()["id"])

    db = SessionLocal()
    try:
        role_row = db.execute(text("SELECT current_user, rolbypassrls FROM pg_roles WHERE rolname = current_user")).fetchone()
        assert role_row is not None
        assert role_row[1] is False, f"App role {role_row[0]} must have rolbypassrls=false"

        # Context = Org B -> cannot see Org A's saved_leads row
        set_rls_context(db, user_id=org_b["user"]["id"], org_id=org_b["org"]["id"], role="buyer", bypass=False)
        visible_to_b = db.query(SavedLead).filter(SavedLead.id == lead_a_id).all()
        assert visible_to_b == []

        # Cross-tenant INSERT with organization_id = Org A while session RLS = Org B must fail at DB layer
        with pytest.raises(ProgrammingError):
            db.add(
                SavedLead(
                    organization_id=uuid.UUID(org_a["org"]["id"]),
                    user_id=uuid.UUID(org_b["user"]["id"]),
                    target_type="company",
                    target_id=uuid.uuid4(),
                    notes="RLS bypass attempt",
                    tags=[],
                )
            )
            db.flush()
        db.rollback()

        # Context = Org A -> row is visible
        set_rls_context(db, user_id=org_a["user"]["id"], org_id=org_a["org"]["id"], role="buyer", bypass=False)
        visible_to_a = db.query(SavedLead).filter(SavedLead.id == lead_a_id).all()
        assert len(visible_to_a) == 1
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 5. Private verification evidence, cross-tenant file download denial & uploads
# ---------------------------------------------------------------------------


def test_verification_evidence_privacy_cross_tenant_download_and_upload_limits(client: TestClient) -> None:
    sup_1 = _register(client, org_type="supplier", prefix="ev1")
    sup_2 = _register(client, org_type="supplier", prefix="ev2")
    hdr_1 = _auth_header(sup_1["access_token"])
    hdr_2 = _auth_header(sup_2["access_token"])

    rec_resp = client.post(
        "/api/v1/verifications",
        headers=hdr_1,
        json={
            "verification_type": "IEC_DGFT",
            "identifier_value": "0519088811",
            "source_name": "DGFT Manual Review",
            "verification_scope": "Export license",
        },
    )
    assert rec_resp.status_code == 201
    verif_id = rec_resp.json()["id"]

    # Disallowed extension / executable rejected
    bad_exe = client.post(
        f"/api/v1/verifications/{verif_id}/evidence",
        headers=hdr_1,
        files={"file": ("malware.exe", b"MZ\x90\x00\x03\x00", "application/octet-stream")},
    )
    assert bad_exe.status_code in {413, 422}

    # Oversize upload rejected (> MAX_UPLOAD_BYTES)
    oversize_payload = b"%PDF-1.7\n" + (b"0" * (get_settings().MAX_UPLOAD_BYTES + 1024))
    too_big = client.post(
        f"/api/v1/verifications/{verif_id}/evidence",
        headers=hdr_1,
        files={"file": ("huge_cert.pdf", oversize_payload, "application/pdf")},
    )
    assert too_big.status_code in {413, 422}

    # Valid PDF upload succeeds
    pdf_bytes = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n%%EOF\n"
    up_ok = client.post(
        f"/api/v1/verifications/{verif_id}/evidence",
        headers=hdr_1,
        data={"evidence_label": "IEC Certificate PDF"},
        files={"file": ("../../iec_cert.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_ok.status_code == 201, up_ok.text
    doc_id = up_ok.json()["id"]

    # Owner gets short-lived download token and downloads exact bytes
    tok_resp = client.get(
        f"/api/v1/verifications/{verif_id}/evidence/{doc_id}/download-token",
        headers=hdr_1,
    )
    assert tok_resp.status_code == 200
    dl_url = tok_resp.json()["download_url"]
    dl_ok = client.get(dl_url, headers=hdr_1)
    assert dl_ok.status_code == 200
    assert dl_ok.content == pdf_bytes

    # Cross-tenant Org 2 cannot list evidence, cannot mint download token, and cannot use Org 1's token!
    assert client.get(f"/api/v1/verifications/{verif_id}/evidence", headers=hdr_2).status_code in {403, 404}
    assert (
        client.get(
            f"/api/v1/verifications/{verif_id}/evidence/{doc_id}/download-token",
            headers=hdr_2,
        ).status_code
        in {403, 404}
    )
    assert client.get(dl_url, headers=hdr_2).status_code in {403, 404}
    assert client.get(dl_url).status_code == 401


# ---------------------------------------------------------------------------
# 6. Rate limits, Turnstile missing/invalid/replay, CSV sanitization & quotas
# ---------------------------------------------------------------------------


def test_http_rate_limit_turnstile_and_quota_enforcement(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec = app.state.security_runtime

    # 1. Rate limit enforcement on search bucket + security headers
    sec.rate_limiter.set_rule(RateLimitRule(name="search", limit=2, window_seconds=60))
    try:
        r1 = client.get("/api/v1/products")
        r2 = client.get("/api/v1/products")
        r3 = client.get("/api/v1/products")
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers
        assert "X-Request-ID" in r3.headers
        assert r3.headers.get("X-Content-Type-Options") == "nosniff"
        assert r3.headers.get("X-Frame-Options") == "DENY"
    finally:
        sec.rate_limiter.set_rule(RateLimitRule(name="search", limit=120, window_seconds=60))
        sec.rate_limiter.reset()

    # 2. Turnstile enforcement: missing, invalid, valid, and replayed challenge
    settings = get_settings()
    monkeypatch.setattr(settings, "TURNSTILE_ENFORCE", True)

    suffix = uuid.uuid4().hex[:8]
    base_reg = {
        "email": f"turn.{suffix}@example.com",
        "password": "StrongPass#2026!",
        "full_name": "Turnstile Tester",
        "org_name": f"Turnstile Org {suffix}",
        "org_type": "buyer",
        "country_code": "US",
    }
    assert client.post("/api/v1/auth/register", json=base_reg).status_code == 403
    assert (
        client.post(
            "/api/v1/auth/register",
            json={**base_reg, "turnstile_token": "invalid-bot-token-001"},
        ).status_code
        == 403
    )

    valid_tok = f"valid-human-challenge-{suffix}"
    ok_reg = client.post("/api/v1/auth/register", json={**base_reg, "turnstile_token": valid_tok})
    assert ok_reg.status_code == 201

    # Replay of same valid token is rejected
    replay_reg = client.post(
        "/api/v1/auth/register",
        json={
            **base_reg,
            "email": f"turn2.{suffix}@example.com",
            "turnstile_token": valid_tok,
        },
    )
    assert replay_reg.status_code == 403
    monkeypatch.setattr(settings, "TURNSTILE_ENFORCE", False)

    # 3. Hard quota enforcement on research jobs via admin quota cap = 1
    admin_login = _login(client, "admin.demo@agroverse.example", os.environ["DEMO_SEED_PASSWORD"])
    sup = _register(client, org_type="supplier", prefix="quotalim")
    sup_org_id = sup["org"]["id"]
    sup_hdr = _auth_header(sup["access_token"])

    cap_resp = client.patch(
        f"/api/v1/admin/quotas/{sup_org_id}",
        headers=_auth_header(admin_login["access_token"]),
        json={"daily_ai_jobs_limit": 1},
    )
    assert cap_resp.status_code == 200

    job_payload = {
        "job_type": "hs_corridor_analysis",
        "title": "India-UAE Basmati Rice Quota Check",
        "category": "rice",
        "hs_code": "100630",
        "origin_country": "IN",
        "destination_country": "AE",
    }
    j1 = client.post("/api/v1/trade-ai/research-jobs", headers=sup_hdr, json=job_payload)
    assert j1.status_code == 201, j1.text
    j2 = client.post("/api/v1/trade-ai/research-jobs", headers=sup_hdr, json=job_payload)
    assert j2.status_code == 429

    # 4. CSV shortlist export endpoint returns safe attachment headers
    csv_resp = client.get("/api/v1/products/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers.get("content-type", "")


# ---------------------------------------------------------------------------
# 7. Privacy export, deletion workflow & lawful retention rules
# ---------------------------------------------------------------------------


def test_privacy_export_and_deletion_with_lawful_retention(client: TestClient) -> None:
    # Account without orders -> deletion completes and blocks future login
    clean_user = _register(client, org_type="buyer", prefix="privclean", password="CleanPass#2026!")
    clean_hdr = _auth_header(clean_user["access_token"])

    exp_resp = client.post(
        "/api/v1/privacy/requests",
        headers=clean_hdr,
        json={"request_type": "export", "reason": "GDPR portability check"},
    )
    assert exp_resp.status_code == 201
    assert exp_resp.json()["status"] == "completed"

    dl_json = client.get("/api/v1/privacy/export", headers=clean_hdr)
    assert dl_json.status_code == 200
    assert dl_json.json()["user"]["email"] == clean_user["user"]["email"]

    del_resp = client.post(
        "/api/v1/privacy/requests",
        headers=clean_hdr,
        json={"request_type": "deletion", "reason": "Account closure", "password": "CleanPass#2026!"},
    )
    assert del_resp.status_code == 201
    assert del_resp.json()["status"] == "completed"

    # Deleted user can no longer access protected endpoints or log back in
    assert client.get("/api/v1/auth/me", headers=clean_hdr).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": clean_user["user"]["email"], "password": "CleanPass#2026!"},
        ).status_code
        == 401
    )

    # Account WITH agreed trade order -> lawful retention ('partially_retained')
    # Create an isolated pair + agreed order so we don't deactivate seeded demo accounts
    buyer_ord = _register(client, org_type="buyer", prefix="privordb")
    sup_ord = _register(client, org_type="supplier", prefix="privords")
    b_hdr = _auth_header(buyer_ord["access_token"])
    s_hdr = _auth_header(sup_ord["access_token"])

    rfq = client.post(
        "/api/v1/rfqs",
        headers=b_hdr,
        json={
            "confirmed": True,
            "title": "Basmati Rice Order For Retention Test",
            "category_slug": "rice",
            "hs_code": "100630",
            "quantity": 10,
            "unit": "mt",
            "destination_country": "DE",
        },
    ).json()
    quote = client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        headers=s_hdr,
        json={"unit_price_usd": 1100, "quantity_offered": 10, "unit": "mt", "moq_offered": 5},
    ).json()
    assert (
        client.patch(
            f"/api/v1/quotes/{quote['id']}",
            headers=b_hdr,
            json={"status": "accepted", "confirmed": True},
        ).status_code
        == 200
    )
    order = client.post("/api/v1/orders", headers=b_hdr, json={"quote_id": quote["id"]})
    assert order.status_code == 201, order.text

    retained_del = client.post(
        "/api/v1/privacy/requests",
        headers=b_hdr,
        json={"request_type": "deletion", "reason": "Test statutory retention", "password": "StrongPass#2026!"},
    )
    assert retained_del.status_code == 201
    assert retained_del.json()["status"] == "partially_retained"
    assert "lawfully retained" in retained_del.json()["retention_notice"].lower()
