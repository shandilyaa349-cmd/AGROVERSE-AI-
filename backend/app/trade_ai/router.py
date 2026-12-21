"""FastAPI router and dependency hooks for Trade Intelligence & AI."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from .adapters import TradeDataAdapterRegistry
from .ai_adapter import AIAdapterManager
from .matching import MatchingEngine
from .outreach import (
    ApprovalRequiredError,
    BulkOutreachProhibitedError,
    OptOutViolationError,
    OutreachDraftService,
    OutreachPermissionError,
)
from .research_runner import ResearchJobLimitError, ResearchJobRunner
from .schemas import (
    AdapterFetchResult,
    AdapterStatus,
    AggregateTradeFlow,
    AIStatusResponse,
    LiveFlowQueryRequest,
    ManualFlowImportRequest,
    MatchCandidate,
    MatchRequest,
    MatchResult,
    OutreachApprovalRequest,
    OutreachDraftCreate,
    OutreachDraftEdit,
    OutreachDraftRecord,
    OutreachSendResult,
    ResearchJobCreate,
    ResearchJobRecord,
)
from .taxonomy import AgricultureTaxonomy, NonAgriculturalGoodsError


class TradeAIContext(BaseModel):
    """Authenticated user and organization context supplied by @backend auth."""

    user_id: str
    org_id: str
    role: str = "buyer"


class ResearchRejectBody(BaseModel):
    reason: str = Field(default="Rejected by reviewer", min_length=2, max_length=500)


def default_auth_dependency(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
) -> TradeAIContext:
    """Default fail-closed auth dependency when mounted standalone without @backend JWT."""
    if not x_user_id or not x_org_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return TradeAIContext(
        user_id=x_user_id,
        org_id=x_org_id,
        role=(x_user_role or "buyer").lower(),
    )


@dataclass
class TradeAIDependencies:
    """Service container allowing @backend to wire DB stores, auth, and email transport."""

    registry: TradeDataAdapterRegistry = field(default_factory=TradeDataAdapterRegistry)
    matching_engine: MatchingEngine = field(default_factory=MatchingEngine)
    ai_manager: AIAdapterManager = field(default_factory=AIAdapterManager)
    outreach_service: OutreachDraftService | None = None
    research_runner: ResearchJobRunner | None = None
    candidate_provider: Callable[[], list[MatchCandidate]] = list
    auth_dependency: Callable[..., TradeAIContext] = default_auth_dependency
    quota_check: Callable[[TradeAIContext, str], None] | None = None
    observation_persister: Callable[[list[AggregateTradeFlow]], int] | None = None
    observation_reader: Callable[..., list[AggregateTradeFlow]] | None = None

    def __post_init__(self) -> None:
        if self.outreach_service is None:
            self.outreach_service = OutreachDraftService(ai_manager=self.ai_manager)
        if self.research_runner is None:
            self.research_runner = ResearchJobRunner(
                registry=self.registry,
                matching_engine=self.matching_engine,
                ai_manager=self.ai_manager,
                candidate_provider=lambda: self.candidate_provider(),
            )


def create_trade_ai_router(
    deps: TradeAIDependencies | None = None,
    *,
    prefix: str = "/api/v1/trade-ai",
) -> APIRouter:
    """Build the FastAPI APIRouter for Trade Intelligence & AI endpoints."""
    container = deps or TradeAIDependencies()
    assert container.research_runner is not None
    assert container.outreach_service is not None

    router = APIRouter(prefix=prefix, tags=["trade-ai"])

    def get_ctx(ctx: Annotated[TradeAIContext, Depends(container.auth_dependency)]) -> TradeAIContext:
        return ctx

    def require_admin(ctx: Annotated[TradeAIContext, Depends(get_ctx)]) -> TradeAIContext:
        if ctx.role not in {"admin", "moderator"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin or moderator role required",
            )
        return ctx

    AuthCtx = Annotated[TradeAIContext, Depends(get_ctx)]
    AdminCtx = Annotated[TradeAIContext, Depends(require_admin)]

    @router.get("/taxonomy/categories")
    def list_agriculture_categories() -> list[dict[str, object]]:
        return AgricultureTaxonomy.list_categories()

    @router.get("/taxonomy/suggest-hs")
    def suggest_hs_codes(
        q: str = Query(min_length=2, max_length=120),
        limit: int = Query(default=5, ge=1, le=20),
    ) -> list[dict[str, str]]:
        return AgricultureTaxonomy.suggest_hs(q, limit=limit)

    @router.get("/sources", response_model=list[AdapterStatus])
    @router.get("/adapters/status", response_model=list[AdapterStatus])
    def get_adapter_statuses(_ctx: AuthCtx) -> list[AdapterStatus]:
        return container.registry.list_statuses()

    @router.post("/observations/import", response_model=AdapterFetchResult)
    @router.post("/adapters/import-flows", response_model=AdapterFetchResult)
    def import_manual_flows(
        payload: ManualFlowImportRequest,
        _ctx: AdminCtx,
    ) -> AdapterFetchResult:
        result = container.registry.import_flows(
            payload.source_id,
            payload.records,
            dataset_id=payload.dataset_id,
            is_demo=payload.is_demo,
        )
        if result.flows and container.observation_persister is not None:
            result.persisted_count = container.observation_persister(result.flows)
        return result

    @router.post("/adapters/fetch-live", response_model=AdapterFetchResult)
    def fetch_live_flows(
        payload: LiveFlowQueryRequest,
        ctx: AuthCtx,
    ) -> AdapterFetchResult:
        if container.quota_check is not None:
            container.quota_check(ctx, "trade_data_live_fetch")
        result = container.registry.fetch_live_flows(
            source_id=payload.source_id,
            hs_code=payload.hs_code,
            reporter_country=payload.reporter_country,
            partner_country=payload.partner_country,
            period_year=payload.period_year,
        )
        if result.flows and container.observation_persister is not None:
            result.persisted_count = container.observation_persister(result.flows)
        return result

    @router.get("/observations", response_model=list[AggregateTradeFlow])
    @router.get("/trade-flows", response_model=list[AggregateTradeFlow])
    def list_trade_flows(
        hs_code: str | None = Query(default=None, max_length=12),
        reporter_country: str | None = Query(default=None, max_length=64),
        partner_country: str | None = Query(default=None, max_length=64),
        include_demo: bool = Query(default=True),
    ) -> list[AggregateTradeFlow]:
        in_memory = container.registry.query_stored_flows(
            hs_code=hs_code,
            reporter_country=reporter_country,
            partner_country=partner_country,
            include_demo=include_demo,
        )
        if container.observation_reader is None:
            return in_memory
        persisted = container.observation_reader(
            hs_code=hs_code,
            reporter_country=reporter_country,
            partner_country=partner_country,
            include_demo=include_demo,
        )
        seen: set[tuple[str, str, str, str, str, int, int | None, str]] = set()
        merged: list[AggregateTradeFlow] = []
        for flow in [*persisted, *in_memory]:
            key = (
                flow.provenance.source_id.value,
                flow.provenance.dataset_id,
                flow.hs_code,
                flow.reporter_country,
                flow.partner_country,
                flow.period_year,
                flow.period_month,
                flow.trade_flow,
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(flow)
        return merged

    @router.post("/match", response_model=list[MatchResult])
    def match_candidates(
        payload: MatchRequest,
        ctx: AuthCtx,
    ) -> list[MatchResult]:
        if container.quota_check is not None:
            container.quota_check(ctx, "matching")
        try:
            candidates = container.candidate_provider()
            return container.matching_engine.match(payload, candidates)
        except NonAgriculturalGoodsError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/ai/status", response_model=AIStatusResponse)
    def get_ai_status(ctx: AuthCtx) -> AIStatusResponse:
        return container.ai_manager.get_status(organization_id=ctx.org_id)

    @router.post("/research-jobs", response_model=ResearchJobRecord, status_code=status.HTTP_201_CREATED)
    def create_and_run_research_job(
        payload: ResearchJobCreate,
        ctx: AuthCtx,
        run_immediately: bool = Query(default=True),
    ) -> ResearchJobRecord:
        if container.quota_check is not None:
            container.quota_check(ctx, "research_job")
        try:
            assert container.research_runner is not None
            job = container.research_runner.enqueue(
                org_id=ctx.org_id,
                user_id=ctx.user_id,
                payload=payload,
            )
            if run_immediately:
                job = container.research_runner.run_job(job.job_id, org_id=ctx.org_id)
            return job
        except NonAgriculturalGoodsError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ResearchJobLimitError as exc:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    @router.get("/research-jobs", response_model=list[ResearchJobRecord])
    def list_research_jobs(
        ctx: AuthCtx,
        limit: int = Query(default=50, ge=1, le=100),
    ) -> list[ResearchJobRecord]:
        assert container.research_runner is not None
        return [job for job in container.research_runner.list_jobs(org_id=ctx.org_id, limit=limit)
                if job.created_by_user_id == ctx.user_id]

    @router.get("/research-jobs/{job_id}", response_model=ResearchJobRecord)
    def get_research_job(
        job_id: str,
        ctx: AuthCtx,
    ) -> ResearchJobRecord:
        assert container.research_runner is not None
        job = container.research_runner.get_job(job_id, org_id=ctx.org_id)
        if job is None or job.created_by_user_id != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found")
        return job

    @router.post("/research-jobs/{job_id}/cancel", response_model=ResearchJobRecord)
    def cancel_research_job(
        job_id: str,
        ctx: AuthCtx,
    ) -> ResearchJobRecord:
        assert container.research_runner is not None
        job = container.research_runner.get_job(job_id, org_id=ctx.org_id)
        if job is None or job.created_by_user_id != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found")
        try:
            return container.research_runner.cancel_job(job_id, org_id=ctx.org_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found") from exc

    @router.post("/outreach-drafts", response_model=OutreachDraftRecord, status_code=status.HTTP_201_CREATED)
    def create_outreach_draft(
        payload: OutreachDraftCreate,
        ctx: AuthCtx,
    ) -> OutreachDraftRecord:
        if container.quota_check is not None:
            container.quota_check(ctx, "outreach_draft")
        assert container.outreach_service is not None
        try:
            return container.outreach_service.create_draft(
                org_id=ctx.org_id,
                user_id=ctx.user_id,
                payload=payload,
            )
        except (NonAgriculturalGoodsError, BulkOutreachProhibitedError, OptOutViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/outreach-drafts", response_model=list[OutreachDraftRecord])
    def list_outreach_drafts(ctx: AuthCtx) -> list[OutreachDraftRecord]:
        assert container.outreach_service is not None
        return container.outreach_service.list_drafts(org_id=ctx.org_id)

    @router.get("/outreach-drafts/{draft_id}", response_model=OutreachDraftRecord)
    def get_outreach_draft(
        draft_id: str,
        ctx: AuthCtx,
    ) -> OutreachDraftRecord:
        assert container.outreach_service is not None
        try:
            return container.outreach_service.get_draft(draft_id, org_id=ctx.org_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found") from exc
        except OutreachPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    @router.patch("/outreach-drafts/{draft_id}", response_model=OutreachDraftRecord)
    def edit_outreach_draft(
        draft_id: str,
        payload: OutreachDraftEdit,
        ctx: AuthCtx,
    ) -> OutreachDraftRecord:
        assert container.outreach_service is not None
        try:
            return container.outreach_service.edit_draft(draft_id, org_id=ctx.org_id, edit=payload)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found") from exc
        except OutreachPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/outreach-drafts/{draft_id}/approve", response_model=OutreachDraftRecord)
    def approve_outreach_draft(
        draft_id: str,
        payload: OutreachApprovalRequest,
        ctx: AuthCtx,
    ) -> OutreachDraftRecord:
        assert container.outreach_service is not None
        try:
            if payload.action == "reject":
                return container.outreach_service.reject_draft(
                    draft_id,
                    org_id=ctx.org_id,
                    user_id=ctx.user_id,
                    reason=payload.approval_note or "Rejected by reviewer",
                )
            normalized_req = OutreachApprovalRequest(
                approval_confirmed=payload.resolved_confirmed(),
                approval_note=payload.approval_note,
            )
            return container.outreach_service.approve_draft(
                draft_id,
                org_id=ctx.org_id,
                approver_user_id=ctx.user_id,
                request=normalized_req,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found") from exc
        except OutreachPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except (ApprovalRequiredError, OptOutViolationError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/outreach-drafts/{draft_id}/reject", response_model=OutreachDraftRecord)
    def reject_outreach_draft(
        draft_id: str,
        payload: ResearchRejectBody,
        ctx: AuthCtx,
    ) -> OutreachDraftRecord:
        assert container.outreach_service is not None
        try:
            return container.outreach_service.reject_draft(
                draft_id,
                org_id=ctx.org_id,
                user_id=ctx.user_id,
                reason=payload.reason,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found") from exc
        except OutreachPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/outreach-drafts/{draft_id}/send", response_model=OutreachSendResult)
    def send_approved_outreach_draft(
        draft_id: str,
        ctx: AuthCtx,
    ) -> OutreachSendResult:
        assert container.outreach_service is not None
        try:
            return container.outreach_service.send_approved_draft(
                draft_id,
                org_id=ctx.org_id,
                sender_user_id=ctx.user_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found") from exc
        except OutreachPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except (ApprovalRequiredError, OptOutViolationError) as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    # Backwards-compatible /outreach/drafts/* route aliases without duplicate OpenAPI operation IDs.
    router.add_api_route(
        "/outreach/drafts",
        create_outreach_draft,
        methods=["POST"],
        response_model=OutreachDraftRecord,
        status_code=status.HTTP_201_CREATED,
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts",
        list_outreach_drafts,
        methods=["GET"],
        response_model=list[OutreachDraftRecord],
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts/{draft_id}",
        get_outreach_draft,
        methods=["GET"],
        response_model=OutreachDraftRecord,
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts/{draft_id}",
        edit_outreach_draft,
        methods=["PATCH"],
        response_model=OutreachDraftRecord,
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts/{draft_id}/approve",
        approve_outreach_draft,
        methods=["POST"],
        response_model=OutreachDraftRecord,
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts/{draft_id}/reject",
        reject_outreach_draft,
        methods=["POST"],
        response_model=OutreachDraftRecord,
        include_in_schema=False,
    )
    router.add_api_route(
        "/outreach/drafts/{draft_id}/send",
        send_approved_outreach_draft,
        methods=["POST"],
        response_model=OutreachSendResult,
        include_in_schema=False,
    )

    return router


router = create_trade_ai_router()
