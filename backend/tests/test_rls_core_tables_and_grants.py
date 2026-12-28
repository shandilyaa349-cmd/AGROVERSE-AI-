"""RLS & least-privilege grants tests for core auth, org, membership, token, and audit tables."""

from __future__ import annotations

import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

os.environ.setdefault("APP_ENV", "test")

from app.core.database import AdminSessionLocal, SessionLocal, set_rls_context
from app.main import app
from app.models.compliance import AuditLog
from app.models.organization import Membership, Organization, PasswordResetToken, RefreshToken, User

CORE_RLS_TABLES = (
    "users",
    "organizations",
    "memberships",
    "refresh_tokens",
    "password_reset_tokens",
    "audit_logs",
)
ADMIN_ONLY_TABLES = (
    "alembic_version",
    "billing_webhooks",
    "email_suppressions",
    "webhook_receipts",
)


@pytest.fixture(autouse=True)
def _reset_runtime_limits() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient, *, prefix: str, org_type: str = "buyer") -> dict:
    suffix = uuid.uuid4().hex[:10]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{prefix}.{suffix}@rls-test.example",
            "password": "StrongRlsPassword#2026!",
            "full_name": f"RLS {prefix.title()} {suffix}",
            "org_name": f"RLS Org {prefix.title()} {suffix}",
            "org_type": org_type,
            "country_code": "IN" if org_type == "supplier" else "AE",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_core_rls_catalog_flags_policies_and_grants() -> None:
    db = SessionLocal()
    try:
        role_row = db.execute(
            text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).fetchone()
        assert role_row is not None
        runtime_role, is_super, bypass_rls = role_row
        assert is_super is False
        assert bypass_rls is False

        # All 6 core tables have ENABLE + FORCE RLS
        rows = db.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = ANY(:names)
                """
            ),
            {"names": list(CORE_RLS_TABLES)},
        ).fetchall()
        status_map = {name: (enabled, forced) for name, enabled, forced in rows}
        for tbl in CORE_RLS_TABLES:
            assert status_map.get(tbl) == (True, True), f"Expected ENABLE+FORCE RLS on {tbl}, got {status_map.get(tbl)}"

        # order_reviews_update_admin has explicit WITH CHECK
        wc = db.execute(
            text(
                """
                SELECT with_check FROM pg_policies
                WHERE schemaname = 'public' AND tablename = 'order_reviews' AND policyname = 'order_reviews_update_admin'
                """
            )
        ).scalar_one_or_none()
        assert wc is not None and wc.strip() != "", "order_reviews_update_admin must have explicit WITH CHECK"

        # Runtime role has zero privileges on admin-only tables (including alembic_version)
        for tbl in ADMIN_ONLY_TABLES:
            privs = db.execute(
                text(
                    """
                    SELECT privilege_type FROM information_schema.role_table_grants
                    WHERE table_schema = 'public' AND table_name = :tbl AND grantee = :role
                    """
                ),
                {"tbl": tbl, "role": runtime_role},
            ).fetchall()
            assert privs == [], f"Runtime role {runtime_role} should have zero grants on {tbl}, got {privs}"

        # Runtime role cannot DELETE users or organizations
        for tbl in ("users", "organizations"):
            can_del = db.execute(
                text("SELECT has_table_privilege(:role, :tbl, 'DELETE')"),
                {"role": runtime_role, "tbl": f"public.{tbl}"},
            ).scalar_one()
            assert can_del is False, f"Runtime role {runtime_role} must not hold DELETE on {tbl}"
    finally:
        db.close()


def test_anonymous_and_cross_tenant_sql_isolation(client: TestClient) -> None:
    user_a = _register(client, prefix="rlsa")
    user_b = _register(client, prefix="rlsb")
    uid_a, oid_a = uuid.UUID(user_a["user"]["id"]), uuid.UUID(user_a["org"]["id"])
    uid_b, oid_b = uuid.UUID(user_b["user"]["id"]), uuid.UUID(user_b["org"]["id"])

    # Seed one password reset token and one org-scoped audit log for User A via admin session
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        reset_tok = PasswordResetToken(
            user_id=uid_a,
            token_hash=secrets.token_hex(32),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        audit_a = AuditLog(
            actor_user_id=uid_a,
            actor_org_id=oid_a,
            action="rls_probe.org_a",
            resource_type="test",
            resource_id="a",
            metadata_json={},
        )
        admin.add_all([reset_tok, audit_a])
        admin.commit()
        reset_id, audit_id = reset_tok.id, audit_a.id
    finally:
        admin.close()

    db = SessionLocal()
    try:
        # 1. Anonymous session cannot read any core table rows
        set_rls_context(db, role="anonymous", bypass=False)
        assert db.query(User).filter(User.id == uid_a).all() == []
        assert db.query(Organization).filter(Organization.id == oid_a).all() == []
        assert db.query(Membership).filter(Membership.organization_id == oid_a).all() == []
        assert db.query(RefreshToken).filter(RefreshToken.user_id == uid_a).all() == []
        assert db.query(PasswordResetToken).filter(PasswordResetToken.id == reset_id).all() == []
        assert db.query(AuditLog).filter(AuditLog.id == audit_id).all() == []

        # Anonymous cannot spoof an audit log for Org A
        with pytest.raises(ProgrammingError):
            db.add(
                AuditLog(
                    actor_user_id=uid_a,
                    actor_org_id=oid_a,
                    action="spoofed",
                    resource_type="test",
                    metadata_json={},
                )
            )
            db.flush()
        db.rollback()

        # 2. User B / Org B cannot read User A / Org A records
        set_rls_context(db, user_id=uid_b, org_id=oid_b, role="buyer", bypass=False)
        assert db.query(User).filter(User.id == uid_a).all() == []
        assert db.query(Organization).filter(Organization.id == oid_a).all() == []
        assert db.query(Membership).filter(Membership.organization_id == oid_a).all() == []
        assert db.query(RefreshToken).filter(RefreshToken.user_id == uid_a).all() == []
        assert db.query(PasswordResetToken).filter(PasswordResetToken.id == reset_id).all() == []
        assert db.query(AuditLog).filter(AuditLog.id == audit_id).all() == []

        # User B can read its own user, org, and membership
        assert db.query(User).filter(User.id == uid_b).count() == 1
        assert db.query(Organization).filter(Organization.id == oid_b).count() == 1
        assert db.query(Membership).filter(Membership.organization_id == oid_b).count() == 1

        # User B cannot UPDATE User A's name or Org A's name (0 rows affected)
        updated_users = db.query(User).filter(User.id == uid_a).update({"full_name": "Hijacked"})
        updated_orgs = db.query(Organization).filter(Organization.id == oid_a).update({"name": "Hijacked Org"})
        assert updated_users == 0
        assert updated_orgs == 0
        db.rollback()

        # User B cannot re-assign its own membership to Org A (WITH CHECK denial)
        set_rls_context(db, user_id=uid_b, org_id=oid_b, role="buyer", bypass=False)
        with pytest.raises(ProgrammingError):
            db.query(Membership).filter(Membership.user_id == uid_b, Membership.organization_id == oid_b).update(
                {"organization_id": oid_a}
            )
            db.flush()
        db.rollback()

        # User B cannot INSERT a row into users, organizations, memberships, or password_reset_tokens
        set_rls_context(db, user_id=uid_b, org_id=oid_b, role="buyer", bypass=False)
        for factory in (
            lambda: User(
                email=f"forged-{uuid.uuid4().hex[:8]}@rls-test.example",
                password_hash="x",
                full_name="Forged",
            ),
            lambda: Organization(name="Forged Org", slug=f"forged-{uuid.uuid4().hex[:8]}", org_type="buyer", country="US"),
            lambda: Membership(user_id=uid_b, organization_id=oid_a, role="admin", workspace_role="owner"),
            lambda: PasswordResetToken(
                user_id=uid_b,
                token_hash=secrets.token_hex(32),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            ),
        ):
            with pytest.raises(ProgrammingError):
                db.add(factory())
                db.flush()
            db.rollback()
            set_rls_context(db, user_id=uid_b, org_id=oid_b, role="buyer", bypass=False)
    finally:
        db.close()


def test_legitimate_auth_seats_and_billing_flows_work_under_core_rls(client: TestClient) -> None:
    user_a = _register(client, prefix="rlsflow")
    uid_a, oid_a = uuid.UUID(user_a["user"]["id"]), uuid.UUID(user_a["org"]["id"])
    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}

    # Add a second teammate in Org A via admin session to confirm zero-recursion teammate SELECT in GET /billing/seats
    admin = AdminSessionLocal()
    try:
        set_rls_context(admin, bypass=True)
        teammate = User(
            email=f"mate-{uuid.uuid4().hex[:8]}@rls-test.example",
            password_hash="unused-hash",
            full_name="Teammate Two",
        )
        admin.add(teammate)
        admin.flush()
        admin.execute(
            text(
                """
                INSERT INTO billing_subscriptions
                    (organization_id, plan, status, interval, currency, period_start, period_end,
                     cancel_at_end, overrides, event_sequence, updated_at, payment_provider)
                VALUES
                    (:oid, 'free', 'active', 'monthly', 'INR', now(), now() + interval '1 month',
                     false, '{"seats": 5}'::jsonb, 0, now(), 'simulated')
                ON CONFLICT (organization_id)
                DO UPDATE SET status = 'active', overrides = jsonb_set(billing_subscriptions.overrides, '{seats}', '5')
                """
            ),
            {"oid": oid_a},
        )
        admin.add(
            Membership(
                user_id=teammate.id,
                organization_id=oid_a,
                role="buyer",
                workspace_role="team_member",
                is_primary=False,
            )
        )
        admin.commit()
    finally:
        admin.close()

    # GET /api/v1/billing/seats joins memberships + users under bypass=False
    seats_resp = client.get("/api/v1/billing/seats", headers=hdr_a)
    assert seats_resp.status_code == 200, seats_resp.text
    seat_names = {row["name"] for row in seats_resp.json()}
    assert user_a["user"]["full_name"] in seat_names
    assert "Teammate Two" in seat_names

    # GET /api/v1/billing/organizations and /ready succeed
    assert client.get("/api/v1/billing/organizations", headers=hdr_a).status_code == 200
    assert client.get("/ready").status_code == 200

    # Refresh & logout still work cleanly
    ref = client.post("/api/v1/auth/refresh", json={"refresh_token": user_a["refresh_token"]})
    assert ref.status_code == 200, ref.text
    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {ref.json()['access_token']}"},
        json={"refresh_token": ref.json()["refresh_token"]},
    )
    assert logout_resp.status_code == 200, logout_resp.text

    # Confirm user_a ID is preserved
    assert uid_a != uuid.UUID(int=0)
