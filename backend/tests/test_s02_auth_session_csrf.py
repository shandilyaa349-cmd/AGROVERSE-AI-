"""S02 verification: role revocation, expired sessions, token rotation, and CSRF/CORS protections.

Run on an isolated disposable PostgreSQL database via:
    backend/.venv/Scripts/python.exe scripts/test_backend_isolated.py tests/test_s02_auth_session_csrf.py
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("APP_ENV", "test")

from app.core.config import get_settings  # noqa: E402
from app.core.database import AdminSessionLocal, set_rls_context  # noqa: E402
from app.core.security import decode_jwt_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import BillingSubscription, Membership, RefreshToken, User  # noqa: E402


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


def _register(client: TestClient, *, org_type: str = "buyer", prefix: str = "s02") -> dict:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@synthetic.example",
            "password": "StrongPass#2026!",
            "full_name": f"S02 {prefix.title()} {suffix}",
            "org_name": f"S02 {prefix.title()} Org {suffix}",
            "org_type": org_type,
            "country_code": "AE" if org_type == "buyer" else "IN",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_s02_role_revocation_and_membership_removal_enforced_live(client: TestClient) -> None:
    """Downgrading or removing a member denies the SAME active access token at execution time."""
    owner = _register(client, org_type="buyer", prefix="s02own")
    owner_hdr = _hdr(owner["access_token"])
    org_id = uuid.UUID(owner["org"]["id"])

    # Create a second user in the same org with procurement_manager workspace_role
    member_email = f"s02mem.{uuid.uuid4().hex[:8]}@synthetic.example"
    member_password = "MemberPass#2026!"
    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        sub = admin_db.get(BillingSubscription, org_id)
        if sub is None:
            now = datetime.now(timezone.utc)
            admin_db.add(
                BillingSubscription(
                    organization_id=org_id,
                    plan="enterprise",
                    status="active",
                    overrides={"seats": 5},
                    period_start=now,
                    period_end=now + timedelta(days=30),
                )
            )
        else:
            sub.plan = "enterprise"
            sub.status = "active"
            sub.overrides = {**(sub.overrides or {}), "seats": 5}
        admin_db.flush()

        member_user = User(
            email=member_email,
            password_hash=hash_password(member_password),
            full_name="S02 Teammate",
            is_active=True,
            is_verified_email=True,
            is_demo=False,
        )
        admin_db.add(member_user)
        admin_db.flush()
        membership = Membership(
            user_id=member_user.id,
            organization_id=org_id,
            role="buyer",
            workspace_role="procurement_manager",
            is_primary=False,
        )
        admin_db.add(membership)
        admin_db.commit()
        membership_id = str(membership.id)
    finally:
        admin_db.close()

    # Member logs in and acquires an access token
    login = client.post("/api/v1/auth/login", json={"email": member_email, "password": member_password})
    assert login.status_code == 200, login.text
    member_token = login.json()["access_token"]
    member_hdr = _hdr(member_token)

    # Before revocation: member CAN create a research report
    created = client.post(
        "/api/v1/research-reports",
        headers=member_hdr,
        json={"title": "Pre-revocation Basmati Brief", "template": "market"},
    )
    assert created.status_code == 201, created.text

    # Owner downgrades member to team_member (no research.read / research.run / rfq.write)
    downgrade = client.patch(
        f"/api/v1/workspace/team/{membership_id}",
        headers=owner_hdr,
        json={"role": "team_member"},
    )
    assert downgrade.status_code == 200, downgrade.text

    # Using the SAME still-unexpired access token: server denies immediately at execution time
    assert (
        client.post(
            "/api/v1/research-reports",
            headers=member_hdr,
            json={"title": "Should Be Denied After Downgrade", "template": "market"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/research-reports", headers=member_hdr).status_code == 403
    assert (
        client.post(
            "/api/v1/rfqs",
            headers=member_hdr,
            json={
                "confirmed": True,
                "title": "Denied After Downgrade",
                "category_slug": "rice",
                "hs_code": "100630",
                "quantity": 10,
                "unit": "mt",
                "destination_country": "AE",
            },
        ).status_code
        == 403
    )

    # Owner removes member completely from the organization
    removed = client.delete(f"/api/v1/workspace/team/{membership_id}", headers=owner_hdr)
    assert removed.status_code == 200, removed.text

    # Same still-unexpired access token is now rejected with 401 on execution
    assert client.get("/api/v1/auth/me", headers=member_hdr).status_code == 401
    assert client.get("/api/v1/products", headers=member_hdr).status_code == 401


def test_s02_forged_jwt_role_claim_ignored(client: TestClient) -> None:
    """Server resolves role from live DB membership, ignoring an elevated role claim inside a JWT."""
    settings = get_settings()
    buyer = _register(client, org_type="buyer", prefix="s02forged")
    claims = decode_jwt_token(buyer["access_token"], expected_type="access")
    now = datetime.now(timezone.utc)
    forged_token = jwt.encode(
        {
            **claims,
            "role": "admin",
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/admin/audit-logs", headers=_hdr(forged_token)).status_code == 403
    assert client.get("/api/v1/admin/quotas", headers=_hdr(forged_token)).status_code == 403


def test_s02_expired_and_inactive_sessions_denied_server_side(client: TestClient) -> None:
    """Server denies expired JWTs, missing sid, expired DB sessions, revoked sessions, and inactive users."""
    settings = get_settings()
    reg = _register(client, org_type="buyer", prefix="s02exp")
    claims = decode_jwt_token(reg["access_token"], expected_type="access")
    now = datetime.now(timezone.utc)

    # 1. Expired JWT exp claim
    expired_jwt = jwt.encode(
        {
            **claims,
            "jti": str(uuid.uuid4()),
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(seconds=30)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=_hdr(expired_jwt)).status_code == 401

    # 2. Unexpired JWT missing sid claim (unbound session)
    no_sid_claims = {k: v for k, v in claims.items() if k != "sid"}
    no_sid_jwt = jwt.encode(
        {**no_sid_claims, "jti": str(uuid.uuid4())},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers=_hdr(no_sid_jwt)).status_code == 401

    # 3. Unexpired JWT whose DB RefreshToken row has expired
    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        rt = admin_db.query(RefreshToken).filter_by(session_id=claims["sid"]).first()
        assert rt is not None
        rt.expires_at = now - timedelta(minutes=1)
        admin_db.commit()
    finally:
        admin_db.close()

    assert client.get("/api/v1/auth/me", headers=_hdr(reg["access_token"])).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": reg["refresh_token"]}).status_code == 401

    # 4. Inactive user with otherwise valid session is denied immediately
    other = _register(client, org_type="buyer", prefix="s02inact")
    admin_db = AdminSessionLocal()
    try:
        set_rls_context(admin_db, bypass=True)
        user = admin_db.get(User, uuid.UUID(other["user"]["id"]))
        assert user is not None
        user.is_active = False
        admin_db.commit()
    finally:
        admin_db.close()

    assert client.get("/api/v1/auth/me", headers=_hdr(other["access_token"])).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": other["refresh_token"]}).status_code == 401


def test_s02_token_rotation_reuse_detection_and_logout(client: TestClient) -> None:
    """Refresh rotation replaces tokens; replay kills the entire session including active access JWTs."""
    reg = _register(client, org_type="buyer", prefix="s02rot")
    refresh_1 = reg["refresh_token"]

    # Wrong token types rejected on both boundaries
    assert client.get("/api/v1/auth/me", headers=_hdr(refresh_1)).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": reg["access_token"]}).status_code == 401

    # Normal rotation produces a new pair
    rot = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rot.status_code == 200, rot.text
    access_2 = rot.json()["access_token"]
    refresh_2 = rot.json()["refresh_token"]
    assert refresh_2 != refresh_1
    assert client.get("/api/v1/auth/me", headers=_hdr(access_2)).status_code == 200

    # Replaying revoked refresh_1 fails AND revokes the entire session family
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_hdr(access_2)).status_code == 401

    # Fresh login + logout invalidates both refresh AND still-unexpired access token
    logged = client.post(
        "/api/v1/auth/login",
        json={"email": reg["user"]["email"], "password": "StrongPass#2026!"},
    )
    assert logged.status_code == 200
    tok_a = logged.json()["access_token"]
    tok_r = logged.json()["refresh_token"]
    assert client.post("/api/v1/auth/logout", json={"refresh_token": tok_r}, headers=_hdr(tok_a)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_hdr(tok_a)).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tok_r}).status_code == 401


def test_s02_csrf_and_cors_protections(client: TestClient) -> None:
    """Refresh cookie is HttpOnly + path-scoped to /api/v1/auth; ambient cookies are rejected and CORS forbids untrusted origins."""
    reg = _register(client, org_type="buyer", prefix="s02csrf")
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": reg["user"]["email"], "password": "StrongPass#2026!"},
    )
    assert login_resp.status_code == 200
    set_cookie = login_resp.headers.get("set-cookie", "")
    assert "agroverse_refresh_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    assert login_resp.headers.get("x-content-type-options") == "nosniff"
    assert login_resp.headers.get("x-frame-options") == "DENY"

    # State-changing requests presenting only cookies (no Bearer token) are denied
    cookie_header = {
        "Cookie": (
            f"access_token={login_resp.json()['access_token']}; "
            f"refresh_token={login_resp.json()['refresh_token']}; "
            "session=forged-session"
        )
    }
    assert (
        client.post(
            "/api/v1/research-reports",
            headers=cookie_header,
            json={"title": "CSRF Cookie Attempt", "template": "market"},
        ).status_code
        == 401
    )
    assert (
        client.put(
            "/api/v1/agent-memory/preferences",
            headers=cookie_header,
            json={"enabled": True},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/logout",
            headers=cookie_header,
            json={"refresh_token": login_resp.json()["refresh_token"]},
        ).status_code
        == 401
    )

    # Untrusted Origin preflight is rejected without Access-Control-Allow-Origin or credentials
    evil_origin = "https://attacker.synthetic.example"
    preflight = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": evil_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in {k.lower() for k in preflight.headers}

    # Authenticated request from untrusted Origin must not reflect Access-Control-Allow-Origin
    cross_origin_resp = client.get(
        "/api/v1/auth/me",
        headers={**_hdr(login_resp.json()["access_token"]), "Origin": evil_origin},
    )
    assert "access-control-allow-origin" not in {k.lower() for k in cross_origin_resp.headers}

    # Trusted configured origin is allowed with credentials for HttpOnly refresh cookies
    trusted_origin = get_settings().cors_origin_list[0]
    trusted_preflight = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": trusted_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert trusted_preflight.status_code == 200
    assert trusted_preflight.headers.get("access-control-allow-origin") == trusted_origin
    assert trusted_preflight.headers.get("access-control-allow-credentials") == "true"


def test_s02_cookie_csrf_origin_and_referer_checks() -> None:
    """Cookie-authenticated auth helper enforces normalized Origin and Referer fallback."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.api.v1.auth import _verify_cookie_csrf_origin

    trusted = get_settings().cors_origin_list[0].rstrip("/")
    _verify_cookie_csrf_origin(SimpleNamespace(headers={"origin": trusted}))
    _verify_cookie_csrf_origin(SimpleNamespace(headers={"origin": f"{trusted}/"}))
    _verify_cookie_csrf_origin(SimpleNamespace(headers={"referer": f"{trusted}/auth/login"}))
    _verify_cookie_csrf_origin(SimpleNamespace(headers={}))

    for bad_headers in (
        {"origin": "https://attacker.synthetic.example"},
        {"referer": "https://attacker.synthetic.example/phish"},
        {"referer": "not-a-valid-url"},
    ):
        with pytest.raises(HTTPException) as exc:
            _verify_cookie_csrf_origin(SimpleNamespace(headers=bad_headers))
        assert exc.value.status_code == 403
