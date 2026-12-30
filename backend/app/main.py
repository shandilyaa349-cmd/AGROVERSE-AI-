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
    account_workspace,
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
from app.api.v1.agent_approvals import router as agent_approvals_router
from app.api.v1.agri_data import router as agri_data_router
from app.api.v1.ai_providers import router as ai_providers_router
from app.api.v1.ai_routing import router as ai_routing_router
from app.api.v1.billing import router as billing_router
from app.api.v1.business_intelligence import router as business_intelligence_router
from app.api.v1.developer import management as developer_management
from app.api.v1.developer import partner as partner_api
from app.api.v1.enterprise import router as enterprise_router
from app.api.v1.localization import router as localization_router
from app.api.v1.market_workspace import router as market_workspace_router
from app.api.v1.sourcing import router as sourcing_router
from app.api.v1.support import router as support_router
from app.api.v1.trade_operations import router as trade_operations_router
from app.api.v1.trade_opportunities import router as trade_opportunities_router
from app.core.config import get_settings, validate_production_configuration
from app.core.database import SessionLocal, engine, get_admin_session, set_rls_context
from app.core.observability import init_observability, register_slow_query_logger
from app.core.security import AuthContext, get_current_auth
from app.crm_campaigns.router import router as crm_campaigns_router
from app.models import Company, OrgQuota, Product
from app.outreach_crm.research_router import router as outreach_research_router
from app.security import (
    SecuritySettings,
    configure_structured_logging,
    register_security_middleware,
    security_router,
)
from app.security.body_limit import RequestBodyLimitMiddleware
from app.services.email import get_email_adapter
from app.services.localization import validation_message
from app.services.seed import seed_demo_data
from app.trade_ai.ai_adapter import AIProviderUnavailableError

logger = logging.getLogger("agroverse.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    validate_production_configuration(settings)
    init_observability()
    register_slow_query_logger(engine)
    if configure_structured_logging is not None:
        sec_settings = SecuritySettings.from_env()
        configure_structured_logging(
            level=sec_settings.log_level,
            redact_pii=sec_settings.redact_pii_in_logs,
        )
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
    from app.services.trade_ai_routing import ScopedTradeAIManager
    from app.services.trade_ai_store import SQLAlchemyOutreachDraftStore, SQLAlchemyResearchJobStore
    from app.trade_ai import OutreachDraftService, TradeAIContext, TradeAIDependencies, create_trade_ai_router
    from app.trade_ai.adapters import TradeDataAdapterRegistry
    from app.trade_ai.ingestion import persist_aggregate_flows, read_aggregate_flows
    from app.trade_ai.matching import MatchingEngine
    from app.trade_ai.research_runner import ResearchJobRunner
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
            from app.services.marketplace_quality import public_trust
            set_rls_context(db, bypass=True)
            try:
                trust = public_trust(db, list({p.company_id for p in products}))
            finally:
                set_rls_context(db, role="anonymous", bypass=False)
            items: list[MatchCandidate] = []
            for p in products:
                comp = p.company
                tier = (
                    "verified_registry"
                    if trust.get(p.company_id, {}).get("status") == "verified"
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

    def read_trade_observations(
        *,
        hs_code: str | None = None,
        reporter_country: str | None = None,
        partner_country: str | None = None,
        include_demo: bool = True,
    ) -> list:
        db = SessionLocal()
        try:
            return read_aggregate_flows(
                db,
                hs_code=hs_code,
                reporter_country=reporter_country,
                partner_country=partner_country,
                include_demo=include_demo,
            )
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

    registry = TradeDataAdapterRegistry()
    ai_manager = ScopedTradeAIManager()
    matching_engine = MatchingEngine()
    deps = TradeAIDependencies(
        registry=registry,
        matching_engine=matching_engine,
        ai_manager=ai_manager,
        auth_dependency=trade_ai_auth,
        candidate_provider=candidate_provider,
        quota_check=quota_check,
        observation_persister=persist_trade_observations,
        observation_reader=read_trade_observations,
        research_runner=ResearchJobRunner(
            registry=registry,
            matching_engine=matching_engine,
            ai_manager=ai_manager,
            store=SQLAlchemyResearchJobStore(),
            candidate_provider=candidate_provider,
            observation_reader=read_trade_observations,
        ),
        outreach_service=OutreachDraftService(
            ai_manager=ai_manager,
            transport=_BackendEmailTransport(),
            store=SQLAlchemyOutreachDraftStore(),
        ),
    )
    return create_trade_ai_router(deps, prefix="/api/v1/trade-ai")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="International agriculture-only B2B bulk trade marketplace API",
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.APP_ENV in {"development", "test"} else None,
        docs_url="/docs" if settings.APP_ENV in {"development", "test"} else None,
        redoc_url="/redoc" if settings.APP_ENV in {"development", "test"} else None,
    )

    app.add_middleware(RequestBodyLimitMiddleware, max_upload_bytes=settings.MAX_UPLOAD_BYTES)
    if register_security_middleware is not None:
        register_security_middleware(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Turnstile-Token", "Last-Event-ID", "Idempotency-Key", "X-API-Key"],
        expose_headers=["X-Request-ID", "Retry-After"],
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
        # Pydantic context may contain exception objects and input may contain credentials.
        errors = [{key: error[key] for key in ("loc", "msg", "type") if key in error} for error in exc.errors()]
        language = request.headers.get("accept-language", "en")
        for error in errors:
            error["msg"] = validation_message(language, error.get("type", ""), error.get("msg", ""))
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": errors,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed. " + (errors[0]["msg"] if errors else ""),
                    "details": {"errors": errors},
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

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        req_id = getattr(getattr(request, "state", None), "request_id", None)
        logger.exception("Unhandled exception on %s %s (request_id=%s)", request.method, request.url.path, req_id)
        headers: dict[str, str] = {}
        origin = request.headers.get("origin")
        if origin and origin in settings.cors_origin_list:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Access-Control-Allow-Credentials"] = "true"
            headers["Vary"] = "Origin"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "Internal server error.",
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected server error occurred. Please retry.",
                    "details": {},
                    "request_id": req_id,
                },
            },
            headers=headers,
        )

    # Root health & readiness
    app.include_router(health.router)

    # Core v1 routes
    prefix = settings.API_V1_PREFIX
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(account_workspace.router, prefix=prefix)
    app.include_router(catalog.router, prefix=prefix)
    app.include_router(email.router, prefix=prefix)
    app.include_router(rfqs.router, prefix=prefix)
    app.include_router(messaging.router, prefix=prefix)
    app.include_router(orders.router, prefix=prefix)
    app.include_router(outreach.router, prefix=prefix)
    app.include_router(verification.router, prefix=prefix)
    app.include_router(leads.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    from app.api.v1.admin_operations import router as admin_operations_router
    app.include_router(admin_operations_router, prefix=prefix)
    app.include_router(agent_memory.router, prefix=prefix)
    app.include_router(agent_approvals_router, prefix=prefix)
    app.include_router(platform.router, prefix=prefix)
    app.include_router(support_router, prefix=prefix)
    app.include_router(integrations.router, prefix=prefix)
    if security_router is not None:
        app.include_router(security_router, prefix=f"{prefix}/security")
    app.include_router(ask_router)
    app.include_router(market_workspace_router, prefix=prefix)
    app.include_router(trade_opportunities_router, prefix=prefix)
    app.include_router(sourcing_router, prefix=prefix)
    app.include_router(trade_operations_router, prefix=prefix)
    app.include_router(agri_data_router, prefix=prefix)
    app.include_router(billing_router, prefix=prefix)
    app.include_router(enterprise_router, prefix=prefix)
    app.include_router(developer_management, prefix=prefix)
    app.include_router(ai_providers_router, prefix=prefix)
    app.include_router(ai_routing_router, prefix=prefix)
    from app.api.v1.ai_workspace import router as ai_workspace_router
    app.include_router(ai_workspace_router, prefix=prefix)
    from app.api.v1.research_reports import router as research_reports_router
    app.include_router(research_reports_router, prefix=prefix)
    from app.api.v1.document_intelligence import router as document_intelligence_router
    app.include_router(document_intelligence_router, prefix=prefix)
    from app.api.v1.marketplace_trust import router as marketplace_trust_router
    app.include_router(marketplace_trust_router, prefix=prefix)
    app.include_router(business_intelligence_router, prefix=prefix)
    from app.api.v1.company_intelligence import router as company_intelligence_router
    app.include_router(company_intelligence_router, prefix=prefix)
    app.include_router(partner_api)
    app.include_router(localization_router, prefix=prefix)
    app.include_router(crm_campaigns_router, prefix=prefix)
    app.include_router(outreach_research_router, prefix=prefix)

    # Mount @trade-ai extension router
    app.include_router(_build_trade_ai_router(app))

    return app


app = create_app()
