"""AGROVERSE AI FastAPI application entrypoint and extension router mounts."""

from __future__ import annotations

import logging
import os
import threading
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.ask import router as ask_router
from app.api.v1 import (
    admin,
    agent_memory,
    auth,
    catalog,
    email,
    health,
    integrations,
    leads,
    messaging,
    orders,
    outreach,
    platform,
    rfqs,
    verification,
)
from app.core.config import get_settings, validate_production_configuration
from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.core.security import AuthContext, get_current_auth
from app.crm_campaigns.router import router as crm_campaigns_router
from app.models import Company, OrgQuota, Product
from app.outreach_crm.research_router import router as outreach_research_router
from app.services.email import get_email_adapter
from app.services.seed import seed_demo_data
from app.trade_ai.ai_adapter import AIProviderUnavailableError

try:
    from app.security import (
        configure_structured_logging,
        register_security_middleware,
        security_router,
    )
except ImportError:  # pragma: no cover
    configure_structured_logging = None
    register_security_middleware = None
    security_router = None

logger = logging.getLogger("agroverse.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    validate_production_configuration(settings)
    if configure_structured_logging is not None:
        configure_structured_logging()
    if (
        settings.APP_ENV in {"development", "test", "staging"}
        and not getattr(app.state, "demo_seeded", False)
        and not __import__("os").environ.get("AGROVERSE_SKIP_DEMO_SEED")
    ):
        db = SessionLocal()
        try:
            seed_demo_data(db)
            app.state.demo_seeded = True
        except Exception as exc:
            logger.warning("Demo seed skipped or failed on startup: %s", exc)
            db.rollback()
        finally:
            db.close()
    scheduler_stop = threading.Event()
    scheduler_thread = None
    if (
        settings.MONITOR_SCHEDULER_ENABLED
        and settings.APP_ENV.strip().lower() != "test"
        and not os.environ.get("AGROVERSE_WORKER_RUNTIME")
    ):
        from app.services.monitor_scheduler import start_monitor_scheduler

        scheduler_thread = start_monitor_scheduler(
            stop_event=scheduler_stop,
            interval_seconds=max(15, settings.MONITOR_SCHEDULER_INTERVAL_SECONDS),
        )
        app.state.monitor_scheduler_thread = scheduler_thread
    try:
        yield
    finally:
        scheduler_stop.set()
        if scheduler_thread is not None:
            scheduler_thread.join(timeout=2)


def _build_trade_ai_router(app: FastAPI):
    from app.trade_ai import OutreachDraftService, TradeAIContext, TradeAIDependencies, create_trade_ai_router
    from app.trade_ai.ingestion import persist_aggregate_flows
    from app.trade_ai.schemas import MatchCandidate

    def trade_ai_auth(auth: AuthContext = Depends(get_current_auth)) -> TradeAIContext:
        return TradeAIContext(
            user_id=str(auth.user_id),
            org_id=str(auth.org_id),
            role=auth.role,
        )

    def candidate_provider() -> list[MatchCandidate]:
        db = SessionLocal()
        try:
            set_rls_context(db, role="anonymous", bypass=False)
            products = (
                db.query(Product)
                .join(Company, Product.company_id == Company.id)
                .filter(
                    Product.moderation_status == "approved",
                    Company.moderation_status == "approved",
                )
                .all()
            )
            items: list[MatchCandidate] = []
            for p in products:
                comp = p.company
                tier = (
                    "verified_registry"
                    if (comp and comp.verification_status == "verified")
                    else "unverified"
                )
                items.append(
                    MatchCandidate(
                        candidate_id=str(p.id),
                        company_id=str(p.company_id),
                        org_id=str(p.organization_id),
                        company_name=comp.display_name if comp else "Supplier",
                        role="supplier",
                        country=p.origin_country,
                        category=p.category_slug,
                        hs_codes=[p.hs_code],
                        product_title=p.title,
                        moq=float(p.moq),
                        unit=p.unit,
                        destination_markets=list(p.destination_markets or []),
                        verification_tier=tier,
                        availability_status=p.availability_status,
                        is_demo=p.is_demo,
                    )
                )
            return items
        finally:
            db.close()

    def quota_check(ctx: TradeAIContext, operation: str) -> None:
        sec = getattr(app.state, "security_runtime", None)
        if sec is not None and operation in {"research_job", "matching", "trade_data_live_fetch"}:
            sec.quotas.consume(ctx.org_id, "ai_jobs", 1)

        if operation == "research_job":
            db = SessionLocal()
            try:
                org_uuid = uuid.UUID(ctx.org_id)
                set_rls_context(db, org_id=org_uuid, role=ctx.role, bypass=False)
                quota = db.query(OrgQuota).filter(OrgQuota.organization_id == org_uuid).first()
                if quota:
                    if quota.daily_ai_jobs_used >= quota.daily_ai_jobs_limit:
                        raise HTTPException(
                            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Daily AI research job quota exceeded for organization.",
                        )
                    quota.daily_ai_jobs_used += 1
                    db.commit()
            finally:
                db.close()

    def persist_trade_observations(flows: list) -> int:
        db = get_admin_session()
        try:
            result = persist_aggregate_flows(db, flows)
            return result.written
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    class _BackendEmailTransport:
        def send_single(
            self,
            *,
            recipient_email: str,
            subject: str,
            body: str,
            metadata: dict | None = None,
        ) -> str:
            res = get_email_adapter().send_transactional(
                to_email=recipient_email,
                subject=subject,
                text_body=body,
                dedupe_key=(metadata or {}).get("draft_id"),
            )
            return res.message_id

    deps = TradeAIDependencies(
        auth_dependency=trade_ai_auth,
        candidate_provider=candidate_provider,
        quota_check=quota_check,
        observation_persister=persist_trade_observations,
        outreach_service=OutreachDraftService(transport=_BackendEmailTransport()),
    )
    return create_trade_ai_router(deps, prefix="/api/v1/trade-ai")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="International agriculture-only B2B bulk trade marketplace API",
        lifespan=lifespan,
    )

    if register_security_middleware is not None:
        register_security_middleware(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        req_id = getattr(getattr(request, "state", None), "request_id", None)
        if isinstance(exc.detail, dict):
            code = str(exc.detail.get("code", f"HTTP_{exc.status_code}"))
            message = str(exc.detail.get("message", "Request failed"))
            details = {k: v for k, v in exc.detail.items() if k not in {"code", "message"}}
        else:
            code = f"HTTP_{exc.status_code}"
            message = str(exc.detail)
            details = {}
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail,
                "error": {
                    "code": code,
                    "message": message,
                    "details": details,
                    "request_id": req_id,
                },
            },
            headers=getattr(exc, "headers", None) or {},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = getattr(getattr(request, "state", None), "request_id", None)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": exc.errors(),
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": {"errors": exc.errors()},
                    "request_id": req_id,
                },
            },
        )

    @app.exception_handler(AIProviderUnavailableError)
    async def _ai_provider_unavailable_handler(
        request: Request, exc: AIProviderUnavailableError
    ) -> JSONResponse:
        req_id = getattr(getattr(request, "state", None), "request_id", None)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": str(exc),
                "error": {
                    "code": "ai_provider_unavailable",
                    "message": "The configured AI provider is unavailable.",
                    "details": {},
                    "request_id": req_id,
                },
            },
            headers={"Retry-After": "30"},
        )

    # Root health & readiness
    app.include_router(health.router)

    # Core v1 routes
    prefix = settings.API_V1_PREFIX
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(catalog.router, prefix=prefix)
    app.include_router(email.router, prefix=prefix)
    app.include_router(rfqs.router, prefix=prefix)
    app.include_router(messaging.router, prefix=prefix)
    app.include_router(orders.router, prefix=prefix)
    app.include_router(outreach.router, prefix=prefix)
    app.include_router(verification.router, prefix=prefix)
    app.include_router(leads.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(agent_memory.router, prefix=prefix)
    app.include_router(platform.router, prefix=prefix)
    app.include_router(integrations.router, prefix=prefix)
    if security_router is not None:
        app.include_router(security_router, prefix=f"{prefix}/security")
    app.include_router(ask_router)
    app.include_router(crm_campaigns_router, prefix=prefix)
    app.include_router(outreach_research_router, prefix=prefix)

    # Mount @trade-ai extension router
    app.include_router(_build_trade_ai_router(app))

    return app


app = create_app()
