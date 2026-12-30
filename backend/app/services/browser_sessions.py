"""Isolated Playwright Chromium browser session manager with SSRF & timeout guards."""

from __future__ import annotations

import http.client
import inspect
import re
import socket
import ssl
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlsplit

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_file_download_token
from app.models import BrowserProfileMetadata, BrowserSession, StoredFile
from app.security.ask_guards import (
    DEFAULT_MAX_FETCH_BYTES,
    AskBudgetExceededError,
    AskConcurrencyGuard,
    SSRFBlockedError,
    validate_browser_timeout,
    validate_public_url,
)
from app.services.storage import get_storage
from app.trade_ai.ask.schemas import FetchUrlResult

_HOP_HEADERS = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "proxy-connection",
})


def _profile_scope(value: str) -> str:
    try:
        scope = value.strip().rstrip(".").encode("idna").decode("ascii").lower()
    except (AttributeError, UnicodeError) as exc:
        raise ValueError("Invalid browser profile domain scope.") from exc
    if not scope or len(scope) > 253 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in scope.split(".")
    ):
        raise ValueError("Invalid browser profile domain scope.")
    return scope


def _check_scope(host: str, scope: str | None) -> None:
    if scope is None:
        return
    host = host.rstrip(".").encode("idna").decode("ascii").lower()
    if host != scope and not host.endswith("." + scope):
        raise ValueError("URL is outside the browser profile domain scope.")


class _PinnedConnection(http.client.HTTPConnection):
    """Connect to a validated IP while retaining the original HTTP/TLS hostname."""

    def __init__(self, target, expires_at=None):
        super().__init__(target.host, target.port, timeout=10)
        self.target = target
        self.expires_at = expires_at

    def _remaining_timeout(self):
        if self.expires_at is None:
            return 10
        remaining = (self.expires_at - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            raise _BrowserExpiredError()
        return min(10, remaining)

    def connect(self):
        sock = socket.create_connection((self.target.resolved_ips[0], self.target.port), self._remaining_timeout())
        try:
            if self.target.scheme == "https":
                sock.settimeout(self._remaining_timeout())
                tls_context = ssl.create_default_context()
                tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
                sock = tls_context.wrap_socket(sock, server_hostname=self.target.host)
            self._remaining_timeout()
            self.sock = sock
        except Exception:
            sock.close()
            raise


def _fetch_pinned(request, target, expires_at):
    """Fetch one response without proxies, redirects or a second DNS lookup."""
    parsed = urlsplit(target.url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    headers = {key: value for key, value in request.headers.items()}
    connection_tokens = {
        token.strip().lower() for key, value in headers.items() if key.lower() == "connection"
        for token in value.split(",")
    }
    excluded = _HOP_HEADERS | connection_tokens | {"host", "accept-encoding", "authorization", "cookie"}
    headers = {key: value for key, value in headers.items() if key.lower() not in excluded}
    host = f"[{target.host}]" if ":" in target.host else target.host
    default_port = 443 if target.scheme == "https" else 80
    headers["Host"] = host if target.port == default_port else f"{host}:{target.port}"
    headers["Accept-Encoding"] = "identity"
    conn = _PinnedConnection(target, expires_at)
    try:
        conn._remaining_timeout()
        conn.request(request.method, path, headers=headers)
        response = conn.getresponse()
        if 300 <= response.status < 400 or response.status == 101:
            raise ValueError("Browser redirects and protocol upgrades are disabled.")
        raw_headers = response.getheaders()
        if any(key.lower() == "content-encoding" and value.lower().strip() != "identity"
               for key, value in raw_headers):
            raise ValueError("Encoded browser responses are disabled.")
        connection_tokens = {
            token.strip().lower() for key, value in raw_headers if key.lower() == "connection"
            for token in value.split(",")
        }
        excluded = _HOP_HEADERS | connection_tokens | {"content-length", "set-cookie"}
        result_headers = {key: value for key, value in raw_headers if key.lower() not in excluded}
        body = bytearray()
        while True:
            remaining = conn._remaining_timeout()
            if conn.sock is not None:
                conn.sock.settimeout(remaining)
            chunk = response.read1(min(65536, DEFAULT_MAX_FETCH_BYTES + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > DEFAULT_MAX_FETCH_BYTES:
                raise ValueError("Browser response exceeds size limit.")
        return response.status, result_headers, bytes(body)
    finally:
        conn.close()


class _BrowserWorker:
    """Keep Playwright objects on their owning thread for the session lifetime."""

    def __init__(self, expires_at: datetime, domain_scope: str | None = None):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ask-browser")
        self.expires_at = expires_at
        self.domain_scope = domain_scope
        self.cleanup_timer: Optional[threading.Timer] = None
        self.playwright: Any = None
        self.browser: Any = None
        self.context: Any = None
        self.page: Any = None
        self.closed = False
        self.lock = threading.Lock()

    def _guard_request(self, route):
        try:
            if (datetime.now(timezone.utc) >= self.expires_at
                    or route.request.method not in {"GET", "HEAD"}):
                route.abort()
                return
            target = validate_public_url(route.request.url)
            _check_scope(target.host, self.domain_scope)
            if datetime.now(timezone.utc) >= self.expires_at:
                route.abort()
                return
            # Playwright does not route subsequent requests in a redirect
            # chain. Never hand a redirect back to Chromium unchecked.
            status_code, headers, body = _fetch_pinned(route.request, target, self.expires_at)
            if datetime.now(timezone.utc) >= self.expires_at:
                route.abort()
                return
            route.fulfill(status=status_code, headers=headers, body=body)
        except Exception:
            route.abort()

    def visit(self, url: str, action: str, selector: str | None):
        if datetime.now(timezone.utc) >= self.expires_at:
            raise _BrowserExpiredError()
        if self.page is None:
            from playwright.sync_api import sync_playwright
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(headless=True, args=[
                "--disable-background-networking",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            ])
            self.context = self.browser.new_context(
                viewport={"width": 1280, "height": 800}, service_workers="block",
                accept_downloads=False,
            )
            self.context.route("**/*", self._guard_request)
            self.context.route_web_socket("**/*", lambda socket: socket.close())
            self.page = self.context.new_page()
            self.page.set_default_timeout(5000)
            response = self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
            if response and response.status >= 400:
                raise RuntimeError("Public page returned an error.")
        elif action == "navigate":
            response = self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
            if response and response.status >= 400:
                raise RuntimeError("Public page returned an error.")
        extracted = None
        if action == "scroll":
            self.page.evaluate("window.scrollBy(0, 600)")
        elif action == "click":
            if not selector:
                raise ValueError("A selector is required.")
            self.page.locator(selector).first.click(timeout=5000)
        elif action == "extract":
            extracted = (self.page.locator(selector).first.inner_text(timeout=5000)
                         if selector else self.page.inner_text("body"))[:12000]
        validate_public_url(self.page.url)
        return self.page.url, self.page.screenshot(type="png", timeout=5000), extracted

    def run(self, url: str, action: str, selector: str | None):
        with self.lock:
            if self.closed:
                raise RuntimeError("Browser session closed.")
            future = self.executor.submit(self.visit, url, action, selector)
        return future.result(timeout=40)

    def _dispose(self):
        for obj, method in ((self.context, "close"), (self.browser, "close"), (self.playwright, "stop")):
            if obj is not None:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.cleanup_timer is not None:
                self.cleanup_timer.cancel()
            self.executor.submit(self._dispose)
            self.executor.shutdown(wait=False)


_CONCURRENCY = AskConcurrencyGuard(max_jobs_per_org=3, max_browsers_per_org=2)
_LIVE_HANDLES: dict[str, _BrowserWorker] = {}
_HANDLE_LOCK = threading.Lock()


class _BrowserExpiredError(RuntimeError):
    pass


def _close_handle(session_id: str, expected: _BrowserWorker | None = None) -> None:
    with _HANDLE_LOCK:
        if expected is not None and _LIVE_HANDLES.get(session_id) is not expected:
            return
        handle = _LIVE_HANDLES.pop(session_id, None)
    if handle:
        handle.close()


def revoke_profile_sessions(db: Session, *, org_id: uuid.UUID, profile_id: uuid.UUID) -> None:
    """Stop sessions before deleting their profile removes the foreign key."""
    sessions = (db.query(BrowserSession)
                .filter_by(organization_id=org_id, profile_id=profile_id)
                .with_for_update().all())
    now = datetime.now(timezone.utc)
    for sess in sessions:
        if sess.status in {"starting", "active", "paused"}:
            sess.status = "failed"
            sess.closed_at = now
            _close_handle(str(sess.id))


def _session_visit(sess: BrowserSession, url: str, action: str, selector: str | None = None,
                   domain_scope: str | None = None):
    key = str(sess.id)
    with _HANDLE_LOCK:
        if sess.expires_at <= datetime.now(timezone.utc):
            raise _BrowserExpiredError()
        handle = _LIVE_HANDLES.get(key)
        if handle is not None and domain_scope is not None and handle.domain_scope != domain_scope:
            raise ValueError("Browser profile scope changed. Start a new session.")
        if handle is None:
            lifetime = (sess.expires_at - datetime.now(timezone.utc)).total_seconds()
            handle = _BrowserWorker(sess.expires_at, domain_scope) if domain_scope else _BrowserWorker(sess.expires_at)
            _LIVE_HANDLES[key] = handle
            # Remove the registry entry as well as closing the browser at expiry.
            def expire():
                _close_handle(key, expected=handle)
            cleanup = threading.Timer(max(0, lifetime), expire)
            handle.cleanup_timer = cleanup
            cleanup.daemon = True
            cleanup.start()
    try:
        result = handle.run(url, action, selector)
        if sess.expires_at <= datetime.now(timezone.utc):
            raise _BrowserExpiredError()
        return result
    except Exception as exc:
        _close_handle(key, expected=handle)
        if sess.expires_at <= datetime.now(timezone.utc) and not isinstance(exc, _BrowserExpiredError):
            raise _BrowserExpiredError() from exc
        raise


def _capture_screenshot_file(
    db: Session,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    png_bytes: bytes,
) -> StoredFile:
    storage = get_storage()
    # Browser sessions are synchronous and optional in the Python Worker
    # runtime; never leave an async R2 upload coroutine un-awaited.
    if inspect.iscoroutinefunction(storage.save_private_upload):
        raise RuntimeError("Synchronous browser screenshots are unavailable with async object storage.")
    stored = storage.save_private_upload(
        org_id=org_id,
        purpose="product_spec",
        filename=f"browser_{session_id}.png",
        content_type="image/png",
        data=png_bytes,
    )
    sf = StoredFile(
        organization_id=org_id,
        uploaded_by_user_id=user_id,
        purpose="product_spec",
        original_filename=stored.safe_filename,
        content_type="image/png",
        size_bytes=stored.size_bytes,
        sha256_hex=stored.sha256_hex,
        storage_key=stored.storage_key,
        quarantine_status="clean",
        is_private=True,
    )
    db.add(sf)
    db.flush()
    return sf


def start_browser_session(
    db: Session,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    start_url: str,
    timeout_minutes: int = 15,
    profile_id: Optional[uuid.UUID] = None,
    navigate_on_start: bool = True,
) -> BrowserSession:
    try:
        validated_timeout = validate_browser_timeout(timeout_minutes)
        validated_target = validate_public_url(start_url)
    except (SSRFBlockedError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    settings = get_settings()
    if not settings.ASK_PUBLIC_WEB_ENABLED or settings.STAGING_OFFLINE_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Public browser access is disabled by configuration.")

    prof = None
    domain_scope = None
    if profile_id is not None:
        prof = db.get(BrowserProfileMetadata, profile_id)
        if (not prof or prof.organization_id != org_id or prof.status != "active"
                or not prof.consent_confirmed
                or (prof.expires_at is not None and prof.expires_at <= datetime.now(timezone.utc))):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Browser profile not found or inactive."
            )
        try:
            domain_scope = _profile_scope(prof.domain_scope)
            _check_scope(validated_target.host, domain_scope)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    # Enforce per-tenant active browser session cap
    active_count = (
        db.query(BrowserSession)
        .filter(
            BrowserSession.organization_id == org_id,
            BrowserSession.status.in_(["starting", "active", "paused"]),
            BrowserSession.expires_at > datetime.now(timezone.utc),
        )
        .count()
    )
    if active_count >= 2:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum concurrent active browser sessions (2) reached for organization.",
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=validated_timeout)
    if prof and prof.expires_at is not None:
        expires_at = min(expires_at, prof.expires_at)
    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser profile has expired.")
    sess = BrowserSession(
        organization_id=org_id,
        user_id=user_id,
        profile_id=profile_id,
        status="starting",
        start_url=validated_target.url,
        current_url=validated_target.url,
        timeout_minutes=validated_timeout,
        expires_at=expires_at,
    )
    db.add(sess)
    db.flush()

    if not navigate_on_start:
        # Research immediately extracts this URL in the next action. Avoid a
        # second browser launch, navigation and screenshot for the same page.
        sess.status = "active"
        db.commit()
        return sess

    try:
        with _CONCURRENCY.acquire(str(org_id), kind="browser"):
            cur_url, png_bytes, _ = _session_visit(sess, validated_target.url, action="navigate",
                                                   domain_scope=domain_scope)
            sess.current_url = cur_url
            sess.status = "active"
            if png_bytes:
                sf = _capture_screenshot_file(
                    db, org_id=org_id, user_id=user_id, session_id=sess.id, png_bytes=png_bytes
                )
                sess.last_screenshot_file_id = sf.id
    except _BrowserExpiredError as exc:
        _close_handle(str(sess.id))
        sess.status = "expired"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser session expired.") from exc
    except AskBudgetExceededError as exc:
        sess.status = "failed"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except Exception as exc:
        _close_handle(str(sess.id))
        sess.status = "failed"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Browser could not open the public page. Check Chromium installation and network access.") from exc

    db.commit()
    return sess


def run_browser_action(
    db: Session,
    *,
    sess: BrowserSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    action: str,
    url: Optional[str] = None,
    selector: Optional[str] = None,
) -> tuple[BrowserSession, Optional[str]]:
    if sess.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser session not found.")
    if sess.status in {"stopped", "expired", "failed"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"Browser session is '{sess.status}'."
        )
    if sess.expires_at <= datetime.now(timezone.utc):
        sess.status = "expired"
        sess.closed_at = datetime.now(timezone.utc)
        _close_handle(str(sess.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser session expired.")

    settings = get_settings()
    if not settings.ASK_PUBLIC_WEB_ENABLED or settings.STAGING_OFFLINE_PROVIDERS:
        _close_handle(str(sess.id))
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Public browser access is disabled by configuration.")

    domain_scope = None
    if sess.profile_id is not None:
        prof = db.get(BrowserProfileMetadata, sess.profile_id)
        if (not prof or prof.organization_id != org_id or prof.status != "active"
                or not prof.consent_confirmed
                or (prof.expires_at is not None and prof.expires_at <= datetime.now(timezone.utc))):
            _close_handle(str(sess.id))
            sess.status = "failed"
            sess.closed_at = datetime.now(timezone.utc)
            db.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser profile is inactive.")
        try:
            domain_scope = _profile_scope(prof.domain_scope)
        except ValueError as exc:
            _close_handle(str(sess.id))
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    target_url = sess.current_url or sess.start_url
    if action == "navigate":
        if not url:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="url is required for navigate."
            )
        try:
            target = validate_public_url(url)
            _check_scope(target.host, domain_scope)
            target_url = target.url
        except (SSRFBlockedError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    extracted_text: Optional[str] = None
    try:
        with _CONCURRENCY.acquire(str(org_id), kind="browser"):
            cur_url, png_bytes, extracted_text = _session_visit(
                sess, target_url, action=action, selector=selector, domain_scope=domain_scope
            )
            sess.current_url = cur_url
            if png_bytes:
                sf = _capture_screenshot_file(
                    db, org_id=org_id, user_id=user_id, session_id=sess.id, png_bytes=png_bytes
                )
                sess.last_screenshot_file_id = sf.id
    except _BrowserExpiredError as exc:
        _close_handle(str(sess.id))
        sess.status = "expired"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser session expired.") from exc
    except AskBudgetExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except Exception as exc:
        _close_handle(str(sess.id))
        sess.status = "failed"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Browser action failed. Start a new session or check the public URL and Chromium installation.") from exc

    db.commit()
    return sess, extracted_text


def browser_research_fetch(
    db: Session,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    urls: list[str],
    timeout_minutes: int = 5,
    profile_id: Optional[uuid.UUID] = None,
) -> list[FetchUrlResult]:
    """Use the isolated browser as a bounded Research enrichment step.

    Each URL gets a short-lived tenant-owned browser session so the research
    run leaves an auditable browser trail. Failed/empty browser extractions are
    returned to the orchestrator as failed results, which then fall back to the
    normal HTTP fetch provider rather than fabricating company evidence.
    """
    results: list[FetchUrlResult] = []
    for raw_url in urls:
        url = raw_url.strip()
        if not url:
            continue
        session: BrowserSession | None = None
        try:
            session = start_browser_session(
                db,
                org_id=org_id,
                user_id=user_id,
                start_url=url,
                timeout_minutes=timeout_minutes,
                profile_id=profile_id,
                navigate_on_start=False,
            )
            session, extracted = run_browser_action(
                db,
                sess=session,
                org_id=org_id,
                user_id=user_id,
                action="extract",
            )
            content = (extracted or "").strip()
            results.append(
                FetchUrlResult(
                    url=url,
                    final_url=session.current_url or url,
                    ok=bool(content),
                    format="text",
                    content=content[:12000],
                    metadata={
                        "browser_enrichment": True,
                        "browser_session_id": str(session.id),
                    },
                    error=None if content else "Browser extraction returned no usable page text.",
                )
            )
        except Exception as exc:
            results.append(
                FetchUrlResult(
                    url=url,
                    ok=False,
                    format="text",
                    metadata={"browser_enrichment": True},
                    error=f"Browser enrichment failed safely: {type(exc).__name__}",
                )
            )
        finally:
            if session is not None and session.status not in {"stopped", "expired", "failed"}:
                try:
                    stop_browser_session(db, session)
                except Exception:
                    # Cleanup must never hide the research result.
                    pass
    return results


def stop_browser_session(db: Session, sess: BrowserSession) -> BrowserSession:
    _close_handle(str(sess.id))
    if sess.status in {"stopped", "expired", "failed"}:
        return sess
    if sess.expires_at <= datetime.now(timezone.utc):
        sess.status = "expired"
    else:
        sess.status = "stopped"
    sess.closed_at = datetime.now(timezone.utc)
    db.commit()
    return sess


def serialize_browser_session(
    sess: BrowserSession,
    *,
    user_id: uuid.UUID,
    role: str,
    extracted_text: Optional[str] = None,
) -> dict:
    screenshot_url = None
    if sess.last_screenshot_file_id is not None:
        tok, _ = create_file_download_token(
            file_id=sess.last_screenshot_file_id,
            org_id=sess.organization_id,
            user_id=user_id,
            role=role,
            expires_seconds=120,
        )
        screenshot_url = f"/api/v1/files/download/{tok}"
    return {
        "id": str(sess.id),
        "status": sess.status,
        "start_url": sess.start_url,
        "current_url": sess.current_url,
        "timeout_minutes": sess.timeout_minutes,
        "screenshot_url": screenshot_url,
        "extracted_text": extracted_text,
        "expires_at": sess.expires_at.isoformat(),
        "created_at": sess.created_at.isoformat(),
        "closed_at": sess.closed_at.isoformat() if sess.closed_at else None,
    }
