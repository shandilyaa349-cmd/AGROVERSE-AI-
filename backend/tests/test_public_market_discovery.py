from datetime import UTC, datetime

from app.services.public_market_discovery import _notice
from app.trade_ai.ask.schemas import FetchUrlResult


def notice(status="Active", deadline="20-Dec-2026", url="https://www.ungm.org/Public/Notice/123"):
    return FetchUrlResult(url=url, ok=True, retrieved_at=datetime(2026, 12, 10, tzinfo=UTC),
        metadata={"title": "Rice supply invitation - UNGM"}, content=(
        f"Published on: 01-Dec-2026\nDeadline on: {deadline} 13:00 (GMT 1.00)\n{status}\nDescription\nRice supply"))


def test_notice_requires_original_source_open_status_and_future_deadline():
    now = datetime(2026, 12, 10, tzinfo=UTC)
    result = _notice(notice(), now)
    assert result and result["deadline"] == "2026-12-20"
    assert _notice(notice(status="Expired"), now) is None
    assert _notice(notice(deadline="09-Dec-2026"), now) is None
    assert _notice(notice(url="https://example.org/Public/Notice/123"), now) is None
    assert _notice(notice(deadline="11-Dec-2026"), now) is None


def test_notice_requires_explicit_status_same_notice_and_recent_fetch():
    now = datetime(2026, 12, 10, tzinfo=UTC)
    assert _notice(notice(status=""), now) is None
    description_only = notice(status="")
    description_only.content += "\nOpen"
    assert _notice(description_only, now) is None
    assert _notice(notice(status="Status: Open\nStatus: Closed"), now) is None
    redirected = notice()
    redirected.final_url = "https://www.ungm.org/Public/Notice/456"
    assert _notice(redirected, now) is None
    cached = notice()
    cached.from_cache = True
    assert _notice(cached, now) is None
    stale = notice()
    stale.retrieved_at = datetime(2026, 12, 8, tzinfo=UTC)
    assert _notice(stale, now) is None
    assert _notice(notice(url="https://user@www.ungm.org/Public/Notice/123"), now) is None


def test_preview_disabled_even_when_internal_loader_called(monkeypatch):
    from app.services import public_market_discovery as sidecar

    settings = sidecar.get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", False)
    monkeypatch.setattr(sidecar, "FetchProvider", lambda **kwargs: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(sidecar, "SearchProvider", lambda **kwargs: (_ for _ in ()).throw(AssertionError()))
    assert sidecar._load_preview()["status"] == "disabled"
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", True)
    assert sidecar._load_preview()["status"] == "disabled"
