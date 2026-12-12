from types import SimpleNamespace

from app.core.worker_bindings import load_database_bindings, validate_worker_bindings


def test_runtime_hyperdrive_is_reused_for_internal_admin_sessions_without_admin_binding():
    environ = {"DATABASE_ADMIN_URL": "postgresql+pg8000://admin:secret@db.example/neondb"}
    env = SimpleNamespace(
        HYPERDRIVE=SimpleNamespace(connectionString="postgresql://runtime:secret@pool.example/neondb")
    )

    load_database_bindings(env, environ)

    assert environ["DATABASE_URL"] == ("postgresql+pg8000://runtime:secret@pool.example/neondb")
    assert environ["DATABASE_ADMIN_URL"] == ("postgresql+pg8000://runtime:secret@pool.example/neondb")
    assert environ["AGROVERSE_HYPERDRIVE_DATABASE_URL"] == "1"
    assert environ["AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL"] == "1"


def test_admin_hyperdrive_uses_its_own_connection_string():
    environ = {"DATABASE_ADMIN_URL": "postgresql://admin-secret"}
    env = SimpleNamespace(
        HYPERDRIVE=SimpleNamespace(connectionString="postgresql://runtime:secret@pool.example/neondb"),
        HYPERDRIVE_ADMIN=SimpleNamespace(
            connectionString="postgres://admin:secret@admin-pool.example/neondb"
        ),
    )

    load_database_bindings(env, environ)

    assert environ["DATABASE_URL"].startswith("postgresql+pg8000://runtime:")
    assert environ["DATABASE_ADMIN_URL"].startswith("postgresql+pg8000://admin:")
    assert environ["AGROVERSE_HYPERDRIVE_DATABASE_URL"] == "1"
    assert environ["AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL"] == "1"


def test_admin_session_sets_system_rls_context(monkeypatch):
    from app.core import database

    session = object()
    calls = []
    monkeypatch.setattr(database, "AdminSessionLocal", lambda: session)
    monkeypatch.setattr(
        database,
        "set_rls_context",
        lambda db, **kwargs: calls.append((db, kwargs)),
    )

    assert database.get_admin_session() is session
    assert calls == [(session, {"role": "system", "bypass": True})]


def test_secure_worker_requires_explicit_environment_and_admin_binding():
    env = SimpleNamespace(APP_ENV="staging")
    try:
        validate_worker_bindings(env)
    except RuntimeError as exc:
        assert "secure bindings are incomplete" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected incomplete secure Worker bindings to fail closed")


def test_secure_worker_requires_distinct_admin_hyperdrive():
    values = {
        "APP_ENV": "staging",
        "FRONTEND_URL": "https://frontend-staging.example",
        "CORS_ORIGINS": "https://frontend-staging.example",
        "JWT_SECRET_KEY": "jwt-secret-value-that-is-longer-than-32-bytes",
        "VAULT_MASTER_KEY": "vault-secret-value-that-is-longer-than-32-bytes",
        "TURNSTILE_SITE_KEY": "site-key",
        "TURNSTILE_SECRET_KEY": "turnstile-secret",
        "RESEND_API_KEY": "resend-secret",
        "EMAIL_WEBHOOK_SECRET": "webhook-secret",
        "EMAIL_UNSUBSCRIBE_URL": "https://frontend-staging.example/unsubscribe",
        "OPENAI_COMPAT_BASE_URL": "https://api.example/v1",
        "OPENAI_COMPAT_MODEL": "model",
        "OPENAI_COMPAT_API_KEY": "provider-secret",
        "TURNSTILE_ENFORCE": "true",
        "AI_ALLOW_DETERMINISTIC_FALLBACK": "false",
        "EMAIL_BACKEND": "resend",
        "EMAIL_FROM": "notifications@staging.agroverse.ai",
        "EMAIL_DOMAIN_VERIFIED": "true",
        "STORAGE_BACKEND": "r2",
        "PRIVATE_STORAGE": object(),
        "HYPERDRIVE": SimpleNamespace(connectionString="postgresql://runtime"),
    }
    try:
        validate_worker_bindings(SimpleNamespace(**values))
    except RuntimeError as exc:
        assert "distinct HYPERDRIVE_ADMIN" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected missing admin Hyperdrive binding to fail closed")


def test_secure_worker_r2_requires_native_bucket_binding():
    values = {
        "APP_ENV": "staging",
        "FRONTEND_URL": "https://frontend-staging.example",
        "CORS_ORIGINS": "https://frontend-staging.example",
        "JWT_SECRET_KEY": "jwt-secret-value-that-is-longer-than-32-bytes",
        "VAULT_MASTER_KEY": "vault-secret-value-that-is-longer-than-32-bytes",
        "TURNSTILE_SITE_KEY": "site-key",
        "TURNSTILE_SECRET_KEY": "turnstile-secret",
        "RESEND_API_KEY": "resend-secret",
        "EMAIL_WEBHOOK_SECRET": "webhook-secret",
        "EMAIL_UNSUBSCRIBE_URL": "https://frontend-staging.example/unsubscribe",
        "OPENAI_COMPAT_BASE_URL": "https://api.example/v1",
        "OPENAI_COMPAT_MODEL": "model",
        "OPENAI_COMPAT_API_KEY": "provider-secret",
        "TURNSTILE_ENFORCE": "true",
        "AI_ALLOW_DETERMINISTIC_FALLBACK": "false",
        "EMAIL_BACKEND": "resend",
        "EMAIL_FROM": "notifications@staging.agroverse.ai",
        "EMAIL_DOMAIN_VERIFIED": "true",
        "STORAGE_BACKEND": "r2",
        "HYPERDRIVE": SimpleNamespace(connectionString="postgresql://runtime"),
        "HYPERDRIVE_ADMIN": SimpleNamespace(connectionString="postgresql://admin"),
    }
    try:
        validate_worker_bindings(SimpleNamespace(**values))
    except RuntimeError as exc:
        assert "PRIVATE_STORAGE R2 binding" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected missing R2 binding to fail closed")

    import pytest

    values["PRIVATE_STORAGE"] = SimpleNamespace(put=lambda: None, get=lambda: None, delete=lambda: None)
    values["HYPERDRIVE"] = SimpleNamespace(connectionString="postgresql://runtime@pool/db")
    values["HYPERDRIVE_ADMIN"] = SimpleNamespace(connectionString="postgresql://admin@pool/db")
    validate_worker_bindings(SimpleNamespace(**values))
    for bad in ("", "postgresql://runtime@pool/db", "postgresql://runtime@other/db"):
        values["HYPERDRIVE_ADMIN"] = SimpleNamespace(connectionString=bad)
        with pytest.raises(RuntimeError, match="HYPERDRIVE_ADMIN"):
            validate_worker_bindings(SimpleNamespace(**values))


def test_cron_checks_secure_configuration_and_obeys_switch(monkeypatch):
    import asyncio
    import runpy
    import sys
    from pathlib import Path
    from unittest.mock import Mock

    import pytest

    from app.core import config, database, worker_bindings
    from app.services import scheduler_tick

    env = SimpleNamespace()
    monkeypatch.setitem(sys.modules, "app.main", SimpleNamespace(app=object()))
    monkeypatch.setitem(sys.modules, "workers", SimpleNamespace(WorkerEntrypoint=object, env=env, asgi=None))
    for key in ("MONITOR_SCHEDULER_ENABLED", "AGROVERSE_SKIP_DEMO_SEED", "AGROVERSE_WORKER_RUNTIME"):
        monkeypatch.setenv(key, "1")
    monkeypatch.setattr(worker_bindings, "validate_worker_bindings", lambda env: None)
    monkeypatch.setattr(worker_bindings, "load_database_bindings", lambda env: None)
    settings = SimpleNamespace(
        MONITOR_SCHEDULER_ENABLED=False, SCHEDULER_MAX_JOBS_PER_TICK=3, SCHEDULER_MAX_MONITOR_RULES_PER_TICK=2
    )
    validate = Mock(side_effect=RuntimeError("invalid configuration"))
    engines = Mock()
    tick = Mock(return_value={"jobs_processed": 0, "monitor_rules_processed": 0})
    monkeypatch.setattr(config, "get_settings", Mock(return_value=settings))
    monkeypatch.setattr(config, "validate_production_configuration", validate)
    monkeypatch.setattr(database, "configure_engines", engines)
    monkeypatch.setattr(scheduler_tick, "run_scheduler_tick", tick)
    worker = runpy.run_path(str(Path(__file__).parents[1] / "worker.py"))["Default"]()
    worker.env = env
    with pytest.raises(RuntimeError, match="invalid configuration"):
        asyncio.run(worker.scheduled())
    engines.assert_not_called()
    validate.side_effect = None
    asyncio.run(worker.scheduled())
    tick.assert_called_once_with(max_jobs=3, max_monitor_rules=0)
    tick.reset_mock()
    settings.MONITOR_SCHEDULER_ENABLED = True
    asyncio.run(worker.scheduled())
    tick.assert_called_once_with(max_jobs=3, max_monitor_rules=2)
