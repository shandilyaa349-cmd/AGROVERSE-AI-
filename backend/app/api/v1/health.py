"""Health and readiness endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, get_admin_session

router = APIRouter(tags=["health"])
logger = logging.getLogger("agroverse.health")


@router.get("/")
def api_root() -> dict[str, str]:
    """Describe the API when a client opens the version prefix directly."""
    settings = get_settings()
    return {
        "service": settings.APP_NAME,
        "version": "v1",
        "health": "/health",
        "status": "ok",
    }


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
        admin_db = get_admin_session()
        try:
            admin_context = admin_db.execute(
                text("SELECT current_setting('app.bypass_rls', true) = 'true'")
            ).scalar_one()
            if not admin_context:
                raise RuntimeError("Internal database session did not receive its RLS context")
        finally:
            admin_db.close()
        return {
            "status": "ready",
            "database": "connected",
            "admin_database": "connected",
        }
    except Exception as exc:
        logger.warning("Readiness check failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database readiness check failed",
        ) from exc
    finally:
        db.close()
