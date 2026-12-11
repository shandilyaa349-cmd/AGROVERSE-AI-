from types import SimpleNamespace

from app.core.worker_bindings import load_database_bindings


def test_runtime_hyperdrive_is_reused_for_internal_admin_sessions_without_admin_binding():
    environ = {
        "DATABASE_ADMIN_URL": "postgresql+pg8000://admin:secret@db.example/neondb"
    }
    env = SimpleNamespace(
        HYPERDRIVE=SimpleNamespace(
            connectionString="postgresql://runtime:secret@pool.example/neondb"
        )
    )

    load_database_bindings(env, environ)

    assert environ["DATABASE_URL"] == (
        "postgresql+pg8000://runtime:secret@pool.example/neondb"
    )
    assert environ["DATABASE_ADMIN_URL"] == (
        "postgresql+pg8000://runtime:secret@pool.example/neondb"
    )
    assert environ["AGROVERSE_HYPERDRIVE_DATABASE_URL"] == "1"
    assert environ["AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL"] == "1"


def test_admin_hyperdrive_uses_its_own_connection_string():
    environ = {"DATABASE_ADMIN_URL": "postgresql://admin-secret"}
    env = SimpleNamespace(
        HYPERDRIVE=SimpleNamespace(
            connectionString="postgresql://runtime:secret@pool.example/neondb"
        ),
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
