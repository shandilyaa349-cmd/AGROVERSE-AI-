"""Health and readiness endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal

router = APIRouter(tags=["health"])
logger = logging.getLogger("agroverse.health")


@router.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }


@router.get("/ready")
def ready() -> dict[str, str]:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        role = db.execute(
            text(
                """
                SELECT rolsuper AS is_superuser, rolbypassrls AS bypasses_rls
                FROM pg_roles
                WHERE rolname = current_user
                """
            )
        ).mappings().one_or_none()
        if role is None or role["is_superuser"] or role["bypasses_rls"]:
            raise RuntimeError("Database runtime role must be a non-superuser with NOBYPASSRLS")
        return {"status": "ready", "database": "connected"}
    except Exception as exc:
        logger.warning("Readiness check failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database readiness check failed",
        ) from exc
    finally:
        db.close()
