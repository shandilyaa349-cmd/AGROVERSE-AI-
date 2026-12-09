from types import SimpleNamespace

import pytest

from app.api.v1 import auth
from app.core.config import get_settings
from app.security import SecuritySettings, TurnstileVerificationError


def test_production_security_settings_force_live_and_fail_closed(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("TURNSTILE_MODE", "local_test")
    monkeypatch.setenv("TURNSTILE_FAIL_CLOSED", "false")
    get_settings.cache_clear()
    try:
        settings = SecuritySettings.from_env()
        assert settings.environment == "production"
        assert settings.turnstile_mode == "live"
        assert settings.turnstile_enforce is True
        assert settings.turnstile_fail_closed is True
    finally:
        get_settings.cache_clear()


def test_production_turnstile_missing_keys_fails_closed_before_auth(monkeypatch) -> None:
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(
            APP_ENV="production",
            TURNSTILE_SITE_KEY="",
            TURNSTILE_SECRET_KEY="",
            TURNSTILE_ENFORCE=False,
        ),
    )
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(security_runtime=object())),
        headers={},
        client=None,
    )

    with pytest.raises(TurnstileVerificationError) as exc_info:
        auth.check_turnstile_if_applicable(request, None)

    assert exc_info.value.status_code == 503
    assert exc_info.value.result.reason == "missing_configuration"
    assert "missing-turnstile_site_key" in exc_info.value.result.error_codes
    assert "missing-turnstile_secret_key" in exc_info.value.result.error_codes
