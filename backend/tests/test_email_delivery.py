from types import SimpleNamespace

from app.api.v1 import email as email_api
from app.core.config import get_settings
from app.services.email import UnavailableEmailAdapter, get_email_adapter, get_email_status


def _clear_settings() -> None:
    get_settings.cache_clear()


def test_development_email_uses_local_test_inbox(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EMAIL_BACKEND", "local_inbox")
    _clear_settings()
    try:
        status = get_email_status()
        assert status["mode"] == "local_test_inbox"
        assert status["send_ready"] is True
        assert status["local_inbox_enabled"] is True
    finally:
        _clear_settings()


def test_production_local_inbox_fails_closed(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_BACKEND", "local_inbox")
    _clear_settings()
    try:
        status = get_email_status()
        adapter = get_email_adapter()
        result = adapter.send_transactional(
            to_email="buyer@example.com",
            subject="Test",
            text_body="Test",
        )
        assert status["send_ready"] is False
        assert isinstance(adapter, UnavailableEmailAdapter)
        assert result.status == "failed"
        assert "local test inbox" in (result.error or "")
    finally:
        _clear_settings()


def test_resend_requires_provider_safety_configuration(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_BACKEND", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "notifications@agroverse.example")
    monkeypatch.setenv("EMAIL_DOMAIN_VERIFIED", "true")
    monkeypatch.setenv("EMAIL_WEBHOOK_SECRET", "webhook-test")
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_URL", "https://agroverse.example/unsubscribe")
    _clear_settings()
    try:
        status = get_email_status()
        assert status["send_ready"] is False
        assert "real verified sending domain" in str(status["reason"])
    finally:
        _clear_settings()


def test_resend_webhook_records_suppression(monkeypatch) -> None:
    calls = []

    class FakeDb:
        def close(self):
            pass

    monkeypatch.setattr(
        email_api,
        "get_settings",
        lambda: SimpleNamespace(EMAIL_WEBHOOK_SECRET="webhook-test"),
    )
    monkeypatch.setattr(email_api, "AdminSessionLocal", lambda: FakeDb())
    monkeypatch.setattr(
        email_api,
        "record_email_suppression",
        lambda db, **kwargs: calls.append(kwargs),
    )

    result = email_api.receive_resend_webhook(
        {"id": "evt_123", "type": "email.bounced", "data": {"to": ["Buyer@Example.com"]}},
        request=None,
        x_email_webhook_secret="webhook-test",
        x_webhook_secret=None,
    )
    assert result == {"accepted": True, "suppressed": 1, "event_type": "email.bounced"}
    assert calls[0]["email"] == "buyer@example.com"
    assert calls[0]["reason"] == "bounce"
