"""Optional FastAPI security diagnostics, Turnstile preview, and non-prod error simulation routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .logging import get_request_id

logger = logging.getLogger("agroverse.security.router")
router = APIRouter(tags=["security"])


class TurnstilePreviewIn(BaseModel):
    """Request payload for verifying a Turnstile challenge token."""

    token: str | None = None


@router.get("/posture")
def get_security_posture(request: Request) -> dict[str, Any]:
    """Return non-sensitive security posture metadata for health and readiness checks."""
    runtime = getattr(request.app.state, "security_runtime", None)
    if runtime is None:
        return {"configured": False}
    return {
        "configured": True,
        "environment": runtime.settings.environment,
        "rate_limit_enabled": runtime.settings.rate_limit_enabled,
        "turnstile_mode": runtime.settings.turnstile_mode,
        "turnstile_enforce": runtime.settings.turnstile_enforce
        or runtime.settings.environment.lower() == "production",
        "turnstile_fail_closed": runtime.settings.turnstile_fail_closed,
        "max_upload_bytes": runtime.settings.max_upload_bytes,
        "max_concurrent_requests_per_client": runtime.settings.max_concurrent_requests_per_client,
        "request_id": get_request_id(),
    }


@router.post("/turnstile/verify")
def verify_turnstile_endpoint(payload: TurnstilePreviewIn, request: Request) -> dict[str, Any]:
    """Validate a Turnstile token using the configured SecurityRuntime verifier."""
    runtime = getattr(request.app.state, "security_runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="Security runtime is not initialized.")
    remote_ip = request.client.host if request.client else None
    result = runtime.turnstile.require(payload.token, remote_ip=remote_ip)
    return {
        "success": result.success,
        "reason": result.reason,
        "mode": result.mode,
        "degraded": result.degraded,
        "request_id": get_request_id(),
    }


@router.post("/monitoring/test-error")
def trigger_harmless_test_error(request: Request) -> dict[str, Any]:
    """Trigger a controlled, redacted staging error to verify crash/log monitoring (non-prod only)."""
    runtime = getattr(request.app.state, "security_runtime", None)
    env = runtime.settings.environment if runtime else "development"
    if env.lower() == "production":
        raise HTTPException(status_code=403, detail="Disabled in production environment.")

    req_id = get_request_id()
    logger.error(
        "Harmless staging monitoring probe triggered",
        extra={"extra_fields": {"probe": "check_20", "secret": "should-be-redacted"}},
    )
    raise HTTPException(
        status_code=500,
        detail={
            "code": "MONITORING_TEST_ERROR",
            "message": "Controlled staging error for log and alert verification.",
            "request_id": req_id,
        },
    )
