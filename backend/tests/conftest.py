"""Private test fixture configuration; never used by production processes."""

import os
import secrets

import pytest

os.environ.setdefault("DEMO_SEED_PASSWORD", f"pytest-{secrets.token_urlsafe(24)}")


@pytest.fixture
def mocked_public_web(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable the retrieval path for tests that supply fake web providers."""
    import dns.resolver

    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    def no_dns(*args, **kwargs):
        raise OSError("DNS disabled in ASK tests")

    monkeypatch.setattr(dns.resolver, "resolve", no_dns)
