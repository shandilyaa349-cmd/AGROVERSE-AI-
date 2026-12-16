"""Regression tests for interrupted ASK execution and untrusted forwarding headers."""

from __future__ import annotations

import hashlib
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.security.middleware import client_identity_from_request
from app.security.rate_limit import DatabaseRateLimiter, RateLimitRule
from app.services import ask_dispatch


def test_edge_identity_ignores_spoofed_forwarding_header(monkeypatch):
    monkeypatch.setenv("AGROVERSE_WORKER_RUNTIME", "1")
    request = SimpleNamespace(
        state=SimpleNamespace(user_id=None),
        headers={"x-forwarded-for": "203.0.113.99", "cf-connecting-ip": "198.51.100.7"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert client_identity_from_request(request) == "ip:198.51.100.7"
    request.headers.pop("cf-connecting-ip")
    assert client_identity_from_request(request) == "ip:unknown"


@pytest.mark.integration
def test_database_rate_limit_is_shared_across_instances():
    """Two Worker isolates must consume one Neon window atomically."""
    from app.core.config import get_settings
    from app.core.database import SessionLocal, configure_engines

    get_settings.cache_clear()
    settings = get_settings()
    url = make_url(settings.DATABASE_URL)
    local = settings.APP_ENV in {"development", "test"} and url.host in {"localhost", "127.0.0.1", "::1"}
    if not local and not os.environ.get("DATABASE_URL"):
        pytest.skip("requires local PostgreSQL or an explicit integration DATABASE_URL")
    configure_engines()
    key = f"integration-isolate-{uuid.uuid4()}"
    bucket = f"integration_{uuid.uuid4().hex[:20]}"
    rule = RateLimitRule(name=bucket, limit=1, window_seconds=60)
    try:
        first = DatabaseRateLimiter({bucket: rule}).check(key, bucket)
        second = DatabaseRateLimiter({bucket: rule}).check(key, bucket)
        assert first.allowed is True
        assert second.allowed is False
    finally:
        with SessionLocal.begin() as db:
            db.execute(
                text("DELETE FROM api_rate_limit_windows WHERE bucket=:bucket AND identity_hash=:identity_hash"),
                {"bucket": bucket, "identity_hash": hashlib.sha256(key.encode()).hexdigest()},
            )


def test_claim_commits_recovered_job_before_running(monkeypatch):
    org_id, user_id, job_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    job = SimpleNamespace(
        id=job_id, organization_id=org_id, requested_by_user_id=user_id,
        status="running", cancel_requested=False, execution_attempts=1,
        lease_token=uuid.uuid4(), lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        started_at=None,
    )
    membership = SimpleNamespace(role="buyer")
    db = MagicMock()
    db.query.return_value.filter.return_value.order_by.return_value.with_for_update.return_value.limit.return_value.all.return_value = [job]
    db.query.return_value.filter.return_value.first.return_value = membership

    @contextmanager
    def admin_session():
        yield db

    monkeypatch.setattr(ask_dispatch, "get_admin_session", admin_session)
    claimed = ask_dispatch.claim_next_job()
    assert claimed is not None
    assert claimed[:4] == (job_id, org_id, user_id, "buyer")
    assert job.lease_token == claimed[4]
    assert job.execution_attempts == 2
    assert job.lease_expires_at > datetime.now(timezone.utc)
    db.commit.assert_called_once()


def test_failed_claim_is_requeued_with_backoff(monkeypatch):
    job_id, org_id, user_id, token = (uuid.uuid4() for _ in range(4))
    job = SimpleNamespace(
        id=job_id, organization_id=org_id, requested_by_user_id=user_id,
        status="running", execution_attempts=1, lease_token=token,
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=8),
        next_attempt_at=None,
    )
    monkeypatch.setattr(ask_dispatch, "claim_next_job", lambda: (job_id, org_id, user_id, "buyer", token))
    work_db = MagicMock()
    work_db.__enter__.return_value = work_db
    work_db.get.return_value = job
    monkeypatch.setattr(ask_dispatch, "SessionLocal", lambda: work_db)
    admin_db = MagicMock()
    admin_db.query.return_value.filter.return_value.with_for_update.return_value.first.return_value = job

    @contextmanager
    def admin_session():
        yield admin_db

    monkeypatch.setattr(ask_dispatch, "get_admin_session", admin_session)
    from app.services import tinyfish_research
    monkeypatch.setattr(tinyfish_research, "start_tinyfish_research_job", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("interrupted")))

    assert ask_dispatch.run_next_job() is True
    assert job.status == "queued"
    assert job.lease_token is None
    assert job.next_attempt_at > datetime.now(timezone.utc)
    admin_db.commit.assert_called_once()
