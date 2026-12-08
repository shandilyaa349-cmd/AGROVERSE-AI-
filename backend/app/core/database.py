"""Database engine, session factory, and PostgreSQL RLS session context helpers."""

import uuid
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        future=True,
    )


settings = get_settings()
engine = _make_engine(settings.DATABASE_URL)
admin_engine = _make_engine(settings.DATABASE_ADMIN_URL)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
AdminSessionLocal = sessionmaker(bind=admin_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _apply_rls_to_connection(conn, ctx: dict[str, str]) -> None:
    conn.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": ctx["uid"]})
    conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": ctx["oid"]})
    conn.execute(text("SELECT set_config('app.current_role', :role, true)"), {"role": ctx["role"]})
    conn.execute(text("SELECT set_config('app.bypass_rls', :bypass, true)"), {"bypass": ctx["bypass"]})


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
