"""Opt-in, read-only checks for an isolated Neon staging branch.

These tests intentionally do not use DATABASE_URL. They only run when the
caller supplies explicit isolated-staging URLs and tenant identifiers.
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

EXPECTED_ALEMBIC_HEAD = "f4b5c6d7e8f9"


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
    return create_engine(value, pool_pre_ping=True)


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
            assert (
                conn.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")).scalar_one()
                is True
            )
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
                assert (
                    conn.execute(
                        text(
                            "SELECT has_table_privilege(current_user, :table_name, 'SELECT,INSERT,UPDATE,DELETE')"
                        ),
                        {"table_name": f"public.{table}"},
                    ).scalar_one()
                    is True
                ), f"Runtime role lacks CRUD grants on {table}"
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
            assert (
                conn.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")).scalar_one()
                is True
            )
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
                cross_tenant_rows = conn.execute(
                    text("SELECT count(*) FROM products WHERE organization_id = :other_org"),
                    {"other_org": other_org},
                ).scalar_one()
                assert cross_tenant_rows == 0, (
                    f"tenant {current_org} can read {cross_tenant_rows} product rows belonging to {other_org}"
                )
    finally:
        engine.dispose()
