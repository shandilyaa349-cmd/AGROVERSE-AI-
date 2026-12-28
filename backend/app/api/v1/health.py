"""Health and readiness endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, get_admin_session
from app.core.security import AuthContext, require_roles
from app.services.cache import cache_status
from app.services.registry_connectors import list_registry_connector_statuses
from app.trade_ai.ask.ollama_client import OllamaChatClient
from app.trade_ai.ask.tinyfish_client import TinyFishClient

router = APIRouter(tags=["health"])
logger = logging.getLogger("agroverse.health")

# Keep this in sync with the Alembic head. The release check verifies it.
EXPECTED_SCHEMA_REVISION = "g1a2b3c4d5e6"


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
            revision: str = admin_db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            if revision != EXPECTED_SCHEMA_REVISION:
                raise RuntimeError("Database migrations are not at the expected revision")
        finally:
            admin_db.close()
        return {
            "status": "ready",
            "database": "connected",
            "admin_database": "connected",
        }
    except Exception as exc:
        logger.warning("Readiness database check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database readiness check failed",
        ) from exc
    finally:
        db.close()


@router.get("/status")
def public_status() -> dict[str, Any]:
    """Public, non-secret service status summary for the /status page and uptime monitors."""
    from datetime import datetime, timezone

    settings = get_settings()
    db_ok = False
    schema_current = False
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
        admin_db = get_admin_session()
        try:
            rev: str = admin_db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            schema_current = rev == EXPECTED_SCHEMA_REVISION
        finally:
            admin_db.close()
    except Exception:
        logger.warning("Public status database probe failed")
    finally:
        db.close()
    c_status = cache_status()
    overall = "operational" if (db_ok and schema_current) else "degraded"
    return {
        "status": overall,
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "components": {
            "api": "operational",
            "database": "operational" if db_ok else "unavailable",
            "schema": "current" if schema_current else "outdated",
            "cache": c_status,
        },
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/diagnostics")
def diagnostics(auth: AuthContext = Depends(require_roles("admin", "moderator"))) -> dict[str, Any]:
    """Non-secret operational diagnostics for DB, Ollama, TinyFish flags, and registry connectors."""
    settings = get_settings()
    db_status = "unavailable"
    admin_db_status = "unavailable"
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
        admin_db = get_admin_session()
        try:
            admin_context = admin_db.execute(
                text("SELECT current_setting('app.bypass_rls', true) = 'true'")
            ).scalar_one()
            admin_db_status = "connected" if admin_context else "misconfigured"
        finally:
            admin_db.close()
    except Exception:
        logger.warning("Diagnostics database probe failed")
    finally:
        db.close()

    ollama = OllamaChatClient()
    if ollama.is_disabled():
        ollama_info: dict[str, Any] = {
            "status": "disabled",
            "default_model": ollama.default_model,
            "installed_models": [],
            "reason": "Ollama disabled via AGROVERSE_DISABLE_OLLAMA",
        }
    else:
        reachable, models, _ = ollama.list_installed_models()
        model_names = [
            str(m.get("name"))
            for m in models
            if isinstance(m, dict) and m.get("name")
        ]
        ollama_info = {
            "status": "connected" if reachable else "unavailable",
            "default_model": ollama.default_model,
            "installed_models": model_names,
            "reason": None if reachable else "Local model service could not be reached.",
        }

    connectors = [
        {
            "verification_type": item.verification_type,
            "label": item.label,
            "configured": item.configured,
            "status": item.status,
            "official_portal_url": item.official_portal_url,
            "reason": item.reason,
            "checked_at": item.checked_at.isoformat(),
        }
        for item in list_registry_connector_statuses()
    ]

    tinyfish = TinyFishClient()
    return {
        "status": "ok" if db_status == "connected" and admin_db_status == "connected" else "degraded",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": db_status,
        "admin_database": admin_db_status,
        "cache": cache_status(),
        "ollama": ollama_info,
        "ask_flags": {
            "optional_integrations_enabled": settings.ASK_OPTIONAL_INTEGRATIONS_ENABLED,
            "tinyfish_enabled": settings.TINYFISH_ENABLED,
            "tinyfish_status": "configured_unverified" if tinyfish.configured else "unavailable",
        },
        "verification_connectors": connectors,
    }
