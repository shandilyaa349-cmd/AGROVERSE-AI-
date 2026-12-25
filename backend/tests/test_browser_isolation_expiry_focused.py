"""Local synthetic tests for browser isolation and expiry."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import browser_sessions as browser


def test_old_expiry_cannot_close_replacement(monkeypatch):
    timers = []

    def timer(_delay, callback):
        item = Mock()
        item.callback = callback
        timers.append(item)
        return item

    workers = []

    def worker(_expiry):
        item = Mock()
        item.run.return_value = ("https://example.org", None, "fixture")
        workers.append(item)
        return item

    monkeypatch.setattr(browser.threading, "Timer", timer)
    monkeypatch.setattr(browser, "_BrowserWorker", worker)
    monkeypatch.setattr(browser, "_LIVE_HANDLES", {})
    sess = SimpleNamespace(id=uuid4(), expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))
    browser._session_visit(sess, "https://example.org", "extract")
    browser._close_handle(str(sess.id))
    browser._session_visit(sess, "https://example.org", "extract")
    timers[0].callback()
    assert browser._LIVE_HANDLES[str(sess.id)] is workers[1]
    workers[1].close.assert_not_called()
    timers[1].callback()
    assert not browser._LIVE_HANDLES


def test_expired_session_cannot_create_worker(monkeypatch):
    monkeypatch.setattr(browser, "_LIVE_HANDLES", {})
    factory = Mock()
    monkeypatch.setattr(browser, "_BrowserWorker", factory)
    sess = SimpleNamespace(id=uuid4(), expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    with pytest.raises(browser._BrowserExpiredError):
        browser._session_visit(sess, "https://example.org", "extract")
    factory.assert_not_called()


def test_action_rejects_other_tenant_before_work(monkeypatch):
    visit = Mock()
    monkeypatch.setattr(browser, "_session_visit", visit)
    sess = SimpleNamespace(organization_id=uuid4())
    with pytest.raises(HTTPException) as exc:
        browser.run_browser_action(Mock(), sess=sess, org_id=uuid4(), user_id=uuid4(), action="extract")
    assert exc.value.status_code == 404
    visit.assert_not_called()


def test_expired_stop_preserves_expiry():
    sess = SimpleNamespace(id=uuid4(), status="active", expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    browser.stop_browser_session(Mock(), sess)
    assert sess.status == "expired"
    assert sess.closed_at is not None


@pytest.mark.parametrize("method,status,expired,allowed", [
    ("GET", 200, False, True),
    ("HEAD", 302, False, False),
    ("GET", 307, False, False),
    ("POST", 200, False, False),
    ("GET", 200, True, False),
])
def test_request_guard_blocks_redirects_and_expired_requests(monkeypatch, method, status, expired, allowed):
    validate = Mock()
    monkeypatch.setattr(browser, "validate_public_url", validate)
    def fetch(request, target, expires_at):
        if 300 <= status < 400:
            raise ValueError("redirect blocked")
        return status, {}, b"fixture"
    fetch_mock = Mock(side_effect=fetch)
    monkeypatch.setattr(browser, "_fetch_pinned", fetch_mock)
    worker = browser._BrowserWorker.__new__(browser._BrowserWorker)
    worker.domain_scope = None
    worker.expires_at = datetime.now(timezone.utc) + timedelta(seconds=-1 if expired else 60)
    route = Mock()
    route.request.method = method
    route.request.url = "https://example.org/"
    worker._guard_request(route)
    if allowed:
        route.fulfill.assert_called_once_with(status=status, headers={}, body=b"fixture")
    else:
        route.abort.assert_called_once()
        route.fulfill.assert_not_called()
    if method == "POST" or expired:
        fetch_mock.assert_not_called()
    else:
        fetch_mock.assert_called_once_with(route.request, validate.return_value, worker.expires_at)


def test_request_guard_never_fetches_blocked_address(monkeypatch):
    monkeypatch.setattr(browser, "validate_public_url", Mock(side_effect=browser.SSRFBlockedError("blocked", "blocked")))
    fetch = Mock()
    monkeypatch.setattr(browser, "_fetch_pinned", fetch)
    worker = browser._BrowserWorker.__new__(browser._BrowserWorker)
    worker.domain_scope = None
    worker.expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    route = Mock()
    route.request.method = "GET"
    route.request.url = "http://127.0.0.1/"
    worker._guard_request(route)
    fetch.assert_not_called()
    route.abort.assert_called_once()


def test_request_expiring_during_fetch_is_discarded(monkeypatch):
    worker = browser._BrowserWorker.__new__(browser._BrowserWorker)
    worker.domain_scope = None
    worker.expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    monkeypatch.setattr(browser, "validate_public_url", Mock())

    def fetch(*_args):
        worker.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        return 200, {}, b"fixture"

    monkeypatch.setattr(browser, "_fetch_pinned", fetch)
    route = Mock()
    route.request.method = "GET"
    worker._guard_request(route)
    route.abort.assert_called_once()
    route.fulfill.assert_not_called()


@pytest.mark.parametrize("status", [101, 301, 302, 307, 308])
def test_pinned_fetch_rejects_redirects_and_upgrades(monkeypatch, status):
    conn = Mock()
    conn.getresponse.return_value.status = status
    monkeypatch.setattr(browser, "_PinnedConnection", Mock(return_value=conn))
    target = SimpleNamespace(url="https://example.org/a", host="example.org", scheme="https", port=443)
    request = SimpleNamespace(method="GET", headers={})
    with pytest.raises(ValueError):
        browser._fetch_pinned(request, target, datetime.now(timezone.utc) + timedelta(minutes=1))
    conn.getresponse.return_value.read1.assert_not_called()
    conn.close.assert_called_once()


def test_pinned_fetch_limits_body_and_strips_credentials(monkeypatch):
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheaders.return_value = [("Content-Type", "text/plain"), ("Set-Cookie", "fixture=1")]
    response.read1.side_effect = [b"fixture", b""]
    monkeypatch.setattr(browser, "_PinnedConnection", Mock(return_value=conn))
    target = SimpleNamespace(url="https://example.org/a?q=1", host="example.org", scheme="https", port=443)
    request = SimpleNamespace(method="GET", headers={"Cookie": "fixture", "Authorization": "fixture"})
    expiry = datetime.now(timezone.utc) + timedelta(minutes=1)
    assert browser._fetch_pinned(request, target, expiry) == (200, {"Content-Type": "text/plain"}, b"fixture")
    conn.request.assert_called_once_with("GET", "/a?q=1", headers={"Host": "example.org", "Accept-Encoding": "identity"})
    assert response.read1.call_count == 2
    response.read1.side_effect = [b"x" * 65536] * (browser.DEFAULT_MAX_FETCH_BYTES // 65536 + 1)
    with pytest.raises(ValueError):
        browser._fetch_pinned(request, target, expiry)


def test_connection_uses_validated_ip_and_tls_hostname(monkeypatch):
    sock = Mock()
    connect = Mock(return_value=sock)
    tls = Mock()
    monkeypatch.setattr(browser.socket, "create_connection", connect)
    monkeypatch.setattr(browser.ssl, "create_default_context", Mock(return_value=tls))
    target = SimpleNamespace(host="example.org", port=443, scheme="https", resolved_ips=("93.184.216.34",))
    conn = browser._PinnedConnection(target)
    conn.connect()
    connect.assert_called_once_with(("93.184.216.34", 443), 10)
    tls.wrap_socket.assert_called_once_with(sock, server_hostname="example.org")
    conn.close()


def test_profile_revocation_closes_session(monkeypatch):
    org = uuid4()
    sess = SimpleNamespace(id=uuid4(), organization_id=org, profile_id=uuid4(), status="active",
                           expires_at=datetime.now(timezone.utc) + timedelta(minutes=1))
    db = Mock()
    db.get.return_value = SimpleNamespace(organization_id=org, status="revoked", consent_confirmed=True,
                                          expires_at=None)
    monkeypatch.setattr(browser, "get_settings", lambda: SimpleNamespace(
        ASK_PUBLIC_WEB_ENABLED=True, STAGING_OFFLINE_PROVIDERS=False))
    close = Mock()
    visit = Mock()
    monkeypatch.setattr(browser, "_close_handle", close)
    monkeypatch.setattr(browser, "_session_visit", visit)
    with pytest.raises(HTTPException) as exc:
        browser.run_browser_action(db, sess=sess, org_id=org, user_id=uuid4(), action="extract")
    assert exc.value.status_code == 409
    assert sess.status == "failed" and sess.closed_at is not None
    close.assert_called_once_with(str(sess.id))
    visit.assert_not_called()


def test_profile_expiry_caps_new_session(monkeypatch):
    org = uuid4()
    expiry = datetime.now(timezone.utc) + timedelta(minutes=1)
    db = Mock()
    db.get.return_value = SimpleNamespace(organization_id=org, status="active", consent_confirmed=True,
                                          expires_at=expiry, domain_scope="example.org")
    db.query.return_value.filter.return_value.count.return_value = 0
    monkeypatch.setattr(browser, "validate_public_url", Mock(return_value=SimpleNamespace(
        url="https://example.org/", host="example.org")))
    monkeypatch.setattr(browser, "get_settings", lambda: SimpleNamespace(
        ASK_PUBLIC_WEB_ENABLED=True, STAGING_OFFLINE_PROVIDERS=False))
    sess = browser.start_browser_session(db, org_id=org, user_id=uuid4(), profile_id=uuid4(),
                                         start_url="https://example.org/", navigate_on_start=False)
    assert sess.expires_at == expiry
    assert sess.status == "active"


def test_expiry_during_validation_prevents_fetch(monkeypatch):
    worker = browser._BrowserWorker.__new__(browser._BrowserWorker)
    worker.domain_scope = None
    worker.expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)

    def validate(_url):
        worker.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        return object()

    monkeypatch.setattr(browser, "validate_public_url", validate)
    fetch = Mock()
    monkeypatch.setattr(browser, "_fetch_pinned", fetch)
    route = Mock()
    route.request.method = "GET"
    worker._guard_request(route)
    route.abort.assert_called_once()
    fetch.assert_not_called()


@pytest.mark.parametrize("host,allowed", [("example.org", True), ("a.example.org", True),
                                         ("example.org.evil.test", False), ("notexample.org", False)])
def test_profile_scope_blocks_unrelated_subresources(monkeypatch, host, allowed):
    worker = browser._BrowserWorker.__new__(browser._BrowserWorker)
    worker.domain_scope = "example.org"
    worker.expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    monkeypatch.setattr(browser, "validate_public_url", Mock(return_value=SimpleNamespace(host=host)))
    fetch = Mock(return_value=(200, {}, b"fixture"))
    monkeypatch.setattr(browser, "_fetch_pinned", fetch)
    route = Mock()
    route.request.method = "GET"
    worker._guard_request(route)
    assert fetch.called == allowed
    assert route.fulfill.called == allowed
    assert route.abort.called != allowed


def test_profile_deletion_revokes_active_sessions_before_foreign_key_is_cleared(monkeypatch):
    active = SimpleNamespace(id=uuid4(), status="active", closed_at=None)
    stopped = SimpleNamespace(id=uuid4(), status="stopped", closed_at=None)
    db = Mock()
    db.query.return_value.filter_by.return_value.with_for_update.return_value.all.return_value = [active, stopped]
    close = Mock()
    monkeypatch.setattr(browser, "_close_handle", close)
    org, profile = uuid4(), uuid4()
    browser.revoke_profile_sessions(db, org_id=org, profile_id=profile)
    db.query.return_value.filter_by.assert_called_once_with(organization_id=org, profile_id=profile)
    assert active.status == "failed" and active.closed_at is not None
    assert stopped.status == "stopped"
    close.assert_called_once_with(str(active.id))
