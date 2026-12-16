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
from sqlalchemy.engine import Connection, make_url

EXPECTED_ALEMBIC_HEAD = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "alembic")).get_current_head()
PRIVATE_TABLES = ("ask_documents", "ask_document_chunks", "agent_memories")
CRUD_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")


def _assert_runtime_crud(conn: Connection) -> None:
    for table in PRIVATE_TABLES:
        for privilege in CRUD_PRIVILEGES:
            granted = conn.execute(
                text("SELECT has_table_privilege(current_user, :table_name, :privilege)"),
                {"table_name": f"public.{table}", "privilege": privilege},
            ).scalar_one()
            assert granted is True, f"Runtime role lacks {privilege} on {table}"


def _assert_distinct_identities(runtime: tuple[str, str], admin: tuple[str, str]) -> None:
    assert set(runtime).isdisjoint(admin), "Runtime and admin must use distinct database identities"


def _assert_private_documents(
    conn: Connection, tenants: tuple[tuple[str, str], tuple[str, str]]
) -> None:
    # Run one read-only transaction per tenant. The transaction-local context
    # must never leak into a subsequent request on a pooled connection.
    for (org, document), (_, other_document) in (tenants, tenants[::-1]):
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(
                text(
                    "SELECT set_config('app.current_org_id', :org, true), "
                    "set_config('app.current_role', 'buyer', true), "
                    "set_config('app.bypass_rls', 'false', true)"
                ),
                {"org": org},
            )
            visible = conn.execute(
                text(
                    "SELECT id::text, organization_id::text FROM public.ask_documents "
                    "WHERE id IN (CAST(:document AS uuid), CAST(:other_document AS uuid))"
                ),
                {"document": document, "other_document": other_document},
            ).tuples().all()
            assert (document, org) in visible, "Tenant cannot read its expected private test document"
            assert visible == [(document, org)], "Tenant can read a private test document it does not own"


def _required_uuid(name: str) -> str:
    try:
        return str(uuid.UUID(_required(name)))
    except ValueError:
        pytest.fail(f"{name} must be a UUID")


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
            conn.execute(text("SET TRANSACTION READ ONLY"))
            runtime_login, runtime_user = conn.execute(text("SELECT session_user, current_user")).one()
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

            _assert_runtime_crud(conn)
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
            conn.execute(text("SET TRANSACTION READ ONLY"))
            admin_login, admin_user = conn.execute(text("SELECT session_user, current_user")).one()
            _assert_distinct_identities((runtime_login, runtime_user), (admin_login, admin_user))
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
    org_a = _required_uuid("AGROVERSE_ISOLATED_TENANT_A")
    org_b = _required_uuid("AGROVERSE_ISOLATED_TENANT_B")
    doc_a = _required_uuid("AGROVERSE_ISOLATED_ASK_DOCUMENT_A")
    doc_b = _required_uuid("AGROVERSE_ISOLATED_ASK_DOCUMENT_B")
    assert org_a != org_b, "isolated tenants must be distinct"
    assert doc_a != doc_b, "isolated private document fixtures must be distinct"

    engine = _isolated_engine("AGROVERSE_ISOLATED_STAGING_DATABASE_URL")
    try:
        with engine.connect() as conn:
            _assert_private_documents(conn, ((org_a, doc_a), (org_b, doc_b)))
    finally:
        engine.dispose()
