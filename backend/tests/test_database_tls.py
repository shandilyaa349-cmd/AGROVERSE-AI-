"""Database transport policy tests."""

import ssl

from app.core import database


def test_local_loopback_development_allows_documented_plaintext_cluster(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    monkeypatch.setenv("APP_ENV", "development")

    database._make_engine("postgresql+pg8000://user:pass@127.0.0.1:5439/app")

    assert captured["connect_args"] == {"ssl_context": False}


def test_non_local_runtime_requires_verified_tls(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    monkeypatch.setenv("APP_ENV", "production")

    database._make_engine("postgresql+pg8000://user:pass@db.example.com:5432/app")

    tls = captured["connect_args"]["ssl_context"]
    assert isinstance(tls, ssl.SSLContext)
    assert tls.verify_mode == ssl.CERT_REQUIRED
    assert tls.check_hostname is True


def test_admin_pool_is_bounded_separately(monkeypatch) -> None:
    captured = {}

    def fake_create_engine(url, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    database._make_engine("postgresql+pg8000://user:pass@127.0.0.1:5439/app", admin=True)
    settings = database.get_settings()
    assert captured["pool_size"] == settings.DB_ADMIN_POOL_SIZE
    assert captured["max_overflow"] == settings.DB_ADMIN_MAX_OVERFLOW
    assert captured["pool_timeout"] == settings.DB_POOL_TIMEOUT_SECONDS
