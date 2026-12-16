"""Opt-in, read-only checks for an isolated Neon staging branch.

These tests intentionally do not use DATABASE_URL. They only run when the
caller supplies explicit isolated-staging URLs and tenant identifiers.
"""

from __future__ import annotations

import os
import ssl
import uuid
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

EXPECTED_ALEMBIC_HEAD = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "alembic")).get_current_head()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        pytest.skip(f"{name} is not configured; read-only isolated Neon checks were not run")
    return value


def _isolated_engine(name: str):
    value = _required(name)
    parsed = make_url(value)
    if (parsed.host or "").lower() in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail(f"{name} must point to an isolated managed staging branch, not loopback")
    if parsed.drivername == "postgresql+pg8000":
        # Neon supplies libpq flags. pg8000 takes an SSLContext instead.
        url = parsed.difference_update_query(["sslmode", "channel_binding"])
        return create_engine(url, connect_args={"ssl_context": ssl.create_default_context()}, pool_pre_ping=True)
    return create_engine(value, pool_pre_ping=True)


def _assert_tls(conn):
    # pg_stat_ssl reports the database side of a proxy. Verify the actual
    # application connection to Neon, including its certificate and hostname.
    host = conn.engine.url.host or ""
    if host.endswith(".neon.tech") and conn.dialect.driver == "pg8000":
        sock = conn.connection.driver_connection._usock
        assert isinstance(sock, ssl.SSLSocket)
        assert sock.context.verify_mode == ssl.CERT_REQUIRED
        assert sock.context.check_hostname and sock.server_hostname == host
        assert sock.version() in {"TLSv1.2", "TLSv1.3"}
        assert sock.getpeercert()
    else:
        assert conn.scalar(text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")) is True


@pytest.mark.integration
def test_isolated_neon_schema_roles_tls_and_rls_contract():
    runtime_engine = _isolated_engine("AGROVERSE_ISOLATED_STAGING_DATABASE_URL")
    admin_engine = _isolated_engine("AGROVERSE_ISOLATED_STAGING_ADMIN_DATABASE_URL")
    try:
        with runtime_engine.connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == EXPECTED_ALEMBIC_HEAD
            )
            _assert_tls(conn)
            role = conn.execute(
                text("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).one()
            assert role.rolsuper is False
            assert role.rolbypassrls is False
            assert (
                conn.execute(
                    text("SELECT has_table_privilege(current_user, 'public.products', 'SELECT')")
                ).scalar_one()
                is True
            )

            for table in ("ask_documents", "ask_document_chunks", "agent_memories"):
                # PostgreSQL treats a comma-separated privilege list as ANY.
                assert conn.execute(
                    text(
                        "SELECT bool_and(has_table_privilege(current_user, :table_name, permission)) "
                        "FROM unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) AS perms(permission)"
                    ),
                    {"table_name": f"public.{table}"},
                ).scalar_one() is True, f"Runtime role lacks CRUD grants on {table}"
            assert (
                conn.execute(
                    text("SELECT has_type_privilege(current_user, 'public.vector', 'USAGE')")
                ).scalar_one()
                is True
            )

            for table in (
                "products",
                "companies",
                "rfqs",
                "ask_documents",
                "ask_document_chunks",
                "agent_memories",
            ):
                protected = conn.execute(
                    text("SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(:table_name)"),
                    {"table_name": f"public.{table}"},
                ).scalar_one()
                assert protected is True, f"RLS is not enabled for {table}"

        with admin_engine.connect() as conn:
            _assert_tls(conn)
            assert (
                conn.execute(
                    text("SELECT has_table_privilege(current_user, 'public.organizations', 'SELECT')")
                ).scalar_one()
                is True
            )
    finally:
        runtime_engine.dispose()
        admin_engine.dispose()


@pytest.mark.integration
def test_isolated_neon_two_tenant_read_isolation():
    org_a = _required("AGROVERSE_ISOLATED_TENANT_A")
    org_b = _required("AGROVERSE_ISOLATED_TENANT_B")
    try:
        uuid.UUID(org_a)
        uuid.UUID(org_b)
    except ValueError:
        pytest.fail("isolated tenant identifiers must be UUIDs")
    if org_a == org_b:
        pytest.fail("isolated tenant identifiers must be distinct")

    engine = _isolated_engine("AGROVERSE_ISOLATED_STAGING_DATABASE_URL")
    try:
        with engine.connect() as conn:
            for current_org, other_org in ((org_a, org_b), (org_b, org_a)):
                conn.execute(
                    text("SELECT set_config('app.current_org_id', :org, false)"), {"org": current_org}
                )
                conn.execute(text("SELECT set_config('app.bypass_rls', 'false', false)"))
                own_rows = conn.execute(
                    text("SELECT count(*) FROM products WHERE organization_id = :org AND moderation_status = 'pending'"),
                    {"org": current_org},
                ).scalar_one()
                assert own_rows > 0, "Each staging tenant needs a private pending product to verify isolation"
                cross_tenant_rows = conn.execute(
                    text("SELECT count(*) FROM products WHERE organization_id = :other_org"),
                    {"other_org": other_org},
                ).scalar_one()
                assert cross_tenant_rows == 0, (
                    f"tenant {current_org} can read {cross_tenant_rows} product rows belonging to {other_org}"
                )
    finally:
        engine.dispose()
