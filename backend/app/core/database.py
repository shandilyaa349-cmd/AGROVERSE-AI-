"""Database engine, session factory, and PostgreSQL RLS session context helpers."""

import os
import ssl
import uuid
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str, *, hyperdrive: bool | None = None, admin: bool = False):
    # Neon connection strings commonly include libpq-only options such as
    # `sslmode=require`. pg8000 uses an SSL connection by default for the
    # `postgresql+pg8000` dialect but rejects that query parameter.
    parsed_url = make_url(url)
    if hyperdrive is None:
        # Compatibility for callers outside the Worker bridge. Worker engines
        # pass their binding state explicitly so app/admin TLS cannot bleed.
        hyperdrive = bool(os.environ.get("AGROVERSE_HYPERDRIVE"))
    worker_runtime = bool(os.environ.get("AGROVERSE_WORKER_RUNTIME"))
    if parsed_url.drivername == "postgresql+pg8000":
        unsupported_options = [
            option
            for option in ("sslmode", "channel_binding")
            if option in parsed_url.query
        ]
        if unsupported_options:
            url = parsed_url.difference_update_query(unsupported_options)
    connect_args = {}
    runtime_env = (os.environ.get("APP_ENV") or "development").strip().lower()
    local_loopback = (parsed_url.host or "").lower() in {"localhost", "127.0.0.1", "::1"}
    local_plaintext = runtime_env in {"development", "test"} and local_loopback
    if parsed_url.drivername == "postgresql+pg8000" and not hyperdrive and not local_plaintext:
        # Direct PostgreSQL connections must verify both the certificate chain
        # and hostname. If the runtime has no trusted CA roots, fail closed and
        # use Hyperdrive or configure a trusted CA bundle; never downgrade TLS.
        tls = ssl.create_default_context()
        tls.verify_mode = ssl.CERT_REQUIRED
        tls.check_hostname = True
        connect_args["ssl_context"] = tls
    elif parsed_url.drivername == "postgresql+pg8000" and local_plaintext:
        # The documented local PostgreSQL cluster is intentionally initialized
        # without SSL. Keep this exception limited to loopback development/test
        # connections; staging and production still require verified TLS.
        connect_args["ssl_context"] = False
    engine_options = {
        "connect_args": connect_args,
        "future": True,
    }
    if hyperdrive or worker_runtime:
        # Worker isolates cannot safely reuse Python DB sockets across requests.
        engine_options["poolclass"] = NullPool
    else:
        pool_settings = get_settings()
        engine_options.update({
            "pool_pre_ping": True,
            "pool_size": pool_settings.DB_ADMIN_POOL_SIZE if admin else pool_settings.DB_POOL_SIZE,
            "max_overflow": pool_settings.DB_ADMIN_MAX_OVERFLOW if admin else pool_settings.DB_MAX_OVERFLOW,
            "pool_timeout": pool_settings.DB_POOL_TIMEOUT_SECONDS,
            "pool_recycle": pool_settings.DB_POOL_RECYCLE_SECONDS,
        })
    return create_engine(url, **engine_options)


settings = get_settings()
engine = _make_engine(
    settings.DATABASE_URL,
    hyperdrive=os.environ.get("AGROVERSE_HYPERDRIVE_DATABASE_URL") == "1",
)
admin_engine = _make_engine(
    settings.DATABASE_ADMIN_URL,
    admin=True,
    hyperdrive=os.environ.get("AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL") == "1",
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
AdminSessionLocal = sessionmaker(bind=admin_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_engines() -> None:
    """Rebind sessions after Worker bindings become available."""
    global engine, admin_engine
    settings = get_settings()
    next_engine = _make_engine(
        settings.DATABASE_URL,
        hyperdrive=os.environ.get("AGROVERSE_HYPERDRIVE_DATABASE_URL") == "1",
    )
    next_admin_engine = _make_engine(
        settings.DATABASE_ADMIN_URL,
        admin=True,
        hyperdrive=os.environ.get("AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL") == "1",
    )
    previous_engine, previous_admin_engine = engine, admin_engine
    engine, admin_engine = next_engine, next_admin_engine
    SessionLocal.configure(bind=engine)
    AdminSessionLocal.configure(bind=admin_engine)
    previous_engine.dispose()
    previous_admin_engine.dispose()


def _apply_rls_to_connection(conn, ctx: dict[str, str]) -> None:
    # One round trip, including when a transaction is reopened after commit.
    conn.execute(
        text("SELECT set_config('app.current_user_id', :uid, true), "
             "set_config('app.current_org_id', :oid, true), "
             "set_config('app.current_role', :role, true), "
             "set_config('app.bypass_rls', :bypass, true)"),
        ctx,
    )


@event.listens_for(Session, "after_begin")
def _reapply_rls_on_new_tx(session: Session, _transaction, connection) -> None:
    ctx = session.info.get("rls_ctx")
    if ctx:
        _apply_rls_to_connection(connection, ctx)


def set_rls_context(
    db: Session,
    *,
    user_id: Optional[uuid.UUID | str] = None,
    org_id: Optional[uuid.UUID | str] = None,
    role: str = "anonymous",
    bypass: bool = False,
) -> None:
    """Bind PostgreSQL session-local GUC settings for Row-Level Security policies."""
    ctx = {
        "uid": str(user_id) if user_id else "",
        "oid": str(org_id) if org_id else "",
        "role": role or "anonymous",
        "bypass": "true" if bypass else "false",
    }
    db.info["rls_ctx"] = ctx
    if db.in_transaction():
        _apply_rls_to_connection(db, ctx)


def get_admin_session() -> Session:
    """Create an internal system session with transaction-scoped RLS bypass."""
    db = AdminSessionLocal()
    set_rls_context(db, role="system", bypass=True)
    return db


def get_db() -> Generator[Session, None, None]:
    """Default FastAPI dependency yielding a session with anonymous RLS defaults."""
    db = SessionLocal()
    try:
        set_rls_context(db, role="anonymous", bypass=False)
        yield db
    finally:
        db.close()


@contextmanager
def db_session_with_rls(
    *,
    user_id: Optional[uuid.UUID | str] = None,
    org_id: Optional[uuid.UUID | str] = None,
    role: str = "anonymous",
    bypass: bool = False,
) -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id=user_id, org_id=org_id, role=role, bypass=bypass)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
