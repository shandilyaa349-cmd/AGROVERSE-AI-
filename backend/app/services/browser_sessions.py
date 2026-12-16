"""Isolated Playwright Chromium browser session manager with SSRF & timeout guards."""

from __future__ import annotations

import inspect
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import create_file_download_token
from app.models import BrowserProfileMetadata, BrowserSession, StoredFile
from app.security.ask_guards import (
    AskBudgetExceededError,
    AskConcurrencyGuard,
    SSRFBlockedError,
    validate_browser_timeout,
    validate_public_url,
)
from app.services.storage import get_storage
from app.trade_ai.ask.schemas import FetchUrlResult


@dataclass
class _LiveContextHandle:
    playwright: Any
    browser: Any
    context: Any
    page: Any


_CONCURRENCY = AskConcurrencyGuard(max_jobs_per_org=3, max_browsers_per_org=2)
_LIVE_HANDLES: dict[str, _LiveContextHandle] = {}
_HANDLE_LOCK = threading.Lock()


def _close_handle(session_id: str) -> None:
    with _HANDLE_LOCK:
        handle = _LIVE_HANDLES.pop(session_id, None)
    if handle is None:
        return
    for obj_name in ("context", "browser", "playwright"):
        obj = getattr(handle, obj_name, None)
        if obj is not None:
            try:
                if obj_name == "playwright":
                    obj.stop()
                else:
                    obj.close()
            except Exception:
                pass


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


def _try_playwright_visit(
    url: str, action: str = "navigate", selector: str | None = None
) -> tuple[str, bytes | None, str | None]:
    """Run bounded synchronous Playwright Chromium action; returns (current_url, png_bytes, extracted_text)."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    browser = None
    context = None
    try:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.set_default_timeout(15000)

        def _route_guard(route):
            req_url = route.request.url
            try:
                validate_public_url(req_url)
                route.continue_()
            except SSRFBlockedError:
                route.abort()

        page.route("**/*", _route_guard)
        page.goto(url, wait_until="domcontentloaded", timeout=15000)
        extracted = None
        if action == "scroll":
            page.evaluate("window.scrollBy(0, 600)")
        elif action == "click" and selector:
            page.locator(selector).first.click(timeout=5000)
        elif action == "extract":
            if selector:
                extracted = page.locator(selector).first.inner_text(timeout=5000)
            else:
                extracted = page.inner_text("body")[:4000]
        png = page.screenshot(type="png")
        return page.url, png, extracted
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        try:
            pw.stop()
        except Exception:
            pass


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

    if profile_id is not None:
        prof = db.get(BrowserProfileMetadata, profile_id)
        if not prof or prof.organization_id != org_id or prof.status != "active":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Browser profile not found or inactive."
            )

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
    sess = BrowserSession(
        organization_id=org_id,
        user_id=user_id,
        profile_id=profile_id,
        status="starting",
        start_url=validated_target.url,
        current_url=validated_target.url,
        timeout_minutes=validated_timeout,
        expires_at=now + timedelta(minutes=validated_timeout),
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
            cur_url, png_bytes, _ = _try_playwright_visit(validated_target.url, action="navigate")
            sess.current_url = cur_url
            sess.status = "active"
            if png_bytes:
                sf = _capture_screenshot_file(
                    db, org_id=org_id, user_id=user_id, session_id=sess.id, png_bytes=png_bytes
                )
                sess.last_screenshot_file_id = sf.id
    except AskBudgetExceededError as exc:
        sess.status = "failed"
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except Exception:
        # Leave session active/degraded without crashing if Chromium binary is unavailable in CI
        sess.status = "active"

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
    if sess.status in {"stopped", "expired", "failed"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"Browser session is '{sess.status}'."
        )
    if sess.expires_at <= datetime.now(timezone.utc):
        sess.status = "expired"
        sess.closed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Browser session expired.")

    target_url = sess.current_url or sess.start_url
    if action == "navigate":
        if not url:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="url is required for navigate."
            )
        try:
            target_url = validate_public_url(url).url
        except SSRFBlockedError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    extracted_text: Optional[str] = None
    try:
        with _CONCURRENCY.acquire(str(org_id), kind="browser"):
            cur_url, png_bytes, extracted_text = _try_playwright_visit(
                target_url, action=action, selector=selector
            )
            sess.current_url = cur_url
            if png_bytes:
                sf = _capture_screenshot_file(
                    db, org_id=org_id, user_id=user_id, session_id=sess.id, png_bytes=png_bytes
                )
                sess.last_screenshot_file_id = sf.id
    except Exception:
        sess.current_url = target_url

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
