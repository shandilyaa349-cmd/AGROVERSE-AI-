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
            connectionString="postgresql://admin:secret@admin-pool.example/neondb"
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
