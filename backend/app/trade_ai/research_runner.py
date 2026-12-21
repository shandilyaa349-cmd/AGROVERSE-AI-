"""Research queue job runner for evidence-backed trade intelligence & discovery."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol

from .adapters import TradeDataAdapterRegistry
from .ai_adapter import AIAdapterManager
from .matching import MatchingEngine
from .schemas import (
    AggregateTradeFlow,
    DataSourceId,
    MatchCandidate,
    MatchRequest,
    ResearchFinding,
    ResearchJobCreate,
    ResearchJobRecord,
    ResearchJobStatus,
    ResearchJobType,
    utc_now,
)
from .taxonomy import (
    NonAgriculturalGoodsError,
    resolve_hs_suggestions,
    validate_agricultural_item,
)


class ResearchJobStore(Protocol):
    """Persistence interface so @backend can supply SQLAlchemy storage."""

    def save(self, job: ResearchJobRecord) -> ResearchJobRecord: ...

    def get(self, job_id: str) -> ResearchJobRecord | None: ...

    def list_for_org(self, org_id: str, limit: int = 50) -> list[ResearchJobRecord]: ...

    def count_active_for_org(self, org_id: str) -> int: ...


class InMemoryResearchJobStore:
    """Thread-safe in-memory job store used for isolated tests or default fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, ResearchJobRecord] = {}

    def save(self, job: ResearchJobRecord) -> ResearchJobRecord:
        with self._lock:
            self._jobs[job.job_id] = job.model_copy(deep=True)
            return job.model_copy(deep=True)

    def get(self, job_id: str) -> ResearchJobRecord | None:
        with self._lock:
            found = self._jobs.get(job_id)
            return found.model_copy(deep=True) if found else None

    def list_for_org(self, org_id: str, limit: int = 50) -> list[ResearchJobRecord]:
        with self._lock:
            items = [j.model_copy(deep=True) for j in self._jobs.values() if j.org_id == org_id]
        items.sort(key=lambda j: j.created_at, reverse=True)
        return items[:limit]

    def count_active_for_org(self, org_id: str) -> int:
        with self._lock:
            return sum(
                1
                for j in self._jobs.values()
                if j.org_id == org_id and j.status in (ResearchJobStatus.QUEUED, ResearchJobStatus.RUNNING)
            )


class ResearchJobLimitError(RuntimeError):
    """Raised when an organization exceeds active queued/running research job cap."""


class ResearchJobRunner:
    """Queued trade-intelligence & matching job runner with strict provenance."""

    def __init__(
        self,
        *,
        registry: TradeDataAdapterRegistry,
        matching_engine: MatchingEngine | None = None,
        ai_manager: AIAdapterManager | None = None,
        store: ResearchJobStore | None = None,
        candidate_provider: Callable[[], list[MatchCandidate]] | None = None,
        observation_reader: Callable[..., list[AggregateTradeFlow]] | None = None,
        max_active_jobs_per_org: int = 5,
    ) -> None:
        self.registry = registry
        self.matching_engine = matching_engine or MatchingEngine()
        self.ai_manager = ai_manager or AIAdapterManager()
        self.store: ResearchJobStore = store or InMemoryResearchJobStore()
        self.candidate_provider = candidate_provider or list
        self.observation_reader = observation_reader
        self.max_active_jobs_per_org = max_active_jobs_per_org

    def enqueue(
        self,
        *,
        org_id: str,
        user_id: str,
        payload: ResearchJobCreate,
    ) -> ResearchJobRecord:
        """Validate agricultural scope, enforce org concurrency cap, and queue a job."""
        validate_agricultural_item(
            hs_code=payload.hs_code,
            category=payload.category,
            product_name=payload.product_query or payload.title,
        )
        if self.store.count_active_for_org(org_id) >= self.max_active_jobs_per_org:
            raise ResearchJobLimitError(
                f"Organization '{org_id}' reached active research job limit ({self.max_active_jobs_per_org})."
            )

        job = ResearchJobRecord(
            org_id=org_id,
            created_by_user_id=user_id,
            job_type=payload.job_type,
            title=payload.title,
            params=payload.model_dump(),
            status=ResearchJobStatus.QUEUED,
        )
        return self.store.save(job)

    def run_job(self, job_id: str, *, org_id: str) -> ResearchJobRecord:
        """Execute a queued job synchronously/deterministically with optional AI summary."""
        job = self.store.get(job_id)
        if job is None or job.org_id != org_id:
            raise KeyError("Research job not found for organization")
        if job.status == ResearchJobStatus.CANCELLED:
            return job

        job.status = ResearchJobStatus.RUNNING
        job.started_at = utc_now()
        self.store.save(job)

        try:
            findings: list[ResearchFinding] = []
            params = job.params
            hs_code = params.get("hs_code")
            category = params.get("category")
            product_query = params.get("product_query")
            origin = params.get("origin_country")
            dest = params.get("destination_country")

            # 1. Taxonomy & HS code resolution
            if product_query:
                for s in resolve_hs_suggestions(product_query, limit=3):
                    findings.append(
                        ResearchFinding(
                            finding_type="taxonomy_insight",
                            summary=f"Suggested HS {s['hs_code']}: {s['description']} ({s['category']})",
                            data=s,
                        )
                    )

            # 2. Aggregate trade flow lookup (stored/imported authorized data + live if configured)
            if job.job_type in (ResearchJobType.AGGREGATE_TRADE_FLOW, ResearchJobType.HS_CORRIDOR_ANALYSIS):
                stored_flows = self.registry.query_stored_flows(
                    hs_code=hs_code,
                    reporter_country=origin,
                    partner_country=dest,
                    include_demo=True,
                )
                if self.observation_reader is not None:
                    db_flows = self.observation_reader(
                        hs_code=hs_code,
                        reporter_country=origin,
                        partner_country=dest,
                        include_demo=True,
                    )
                    stored_flows = [*db_flows, *stored_flows]
                for flow in stored_flows[:25]:
                    findings.append(
                        ResearchFinding(
                            finding_type="aggregate_flow",
                            summary=(
                                f"{flow.reporter_country}->{flow.partner_country} {flow.trade_flow} "
                                f"HS {flow.hs_code} ({flow.period_year}): value_usd={flow.value_usd}"
                            ),
                            data=flow.model_dump(mode="json"),
                            provenance=flow.provenance,
                        )
                    )

                if hs_code and origin:
                    for source_id in (DataSourceId.APEDA, DataSourceId.DGFT, DataSourceId.UN_COMTRADE):
                        adapter = self.registry.get(source_id)
                        if adapter.is_live_configured():
                            live_res = self.registry.fetch_live_flows(
                                source_id=source_id,
                                hs_code=hs_code,
                                reporter_country=origin,
                                partner_country=dest,
                            )
                            for flow in live_res.flows[:15]:
                                findings.append(
                                    ResearchFinding(
                                        finding_type="aggregate_flow",
                                        summary=f"Live {source_id.value}: HS {flow.hs_code} ({flow.period_year})",
                                        data=flow.model_dump(mode="json"),
                                        provenance=flow.provenance,
                                    )
                                )

            # 3. Buyer-supplier candidate matching against registered marketplace entities (zero fake leads)
            if job.job_type in (ResearchJobType.RFQ_SUPPLIER_DISCOVERY, ResearchJobType.HS_CORRIDOR_ANALYSIS):
                candidates = self.candidate_provider()
                if candidates:
                    match_req = MatchRequest(
                        query_text=product_query,
                        category=category,
                        hs_code=hs_code,
                        origin_country=origin,
                        destination_country=dest,
                        target_quantity=params.get("target_quantity"),
                        unit=params.get("unit"),
                        limit=20,
                    )
                    matches = self.matching_engine.match(match_req, candidates)
                    for m in matches:
                        findings.append(
                            ResearchFinding(
                                finding_type="candidate_match",
                                summary=(
                                    f"Matched {m.company_name} ({m.product_name}, HS {m.hs_code}) "
                                    f"score={m.breakdown.total_score}"
                                ),
                                data=m.model_dump(mode="json"),
                            )
                        )

            job.findings = findings
            summary_prompt = (
                f"Summarize agricultural trade research job '{job.title}' "
                f"(HS={hs_code}, origin={origin}, destination={dest}, findings_count={len(findings)}). "
                f"Top findings: {[f.summary for f in findings[:5]]}"
            )
            ai_text, provider_name = self.ai_manager.generate_safe(
                summary_prompt,
                use_ai=bool(params.get("use_ai_summary", False)),
                organization_id=job.org_id,
                request_type="research",
            )
            job.ai_summary = ai_text
            job.ai_provider_used = provider_name
            job.status = ResearchJobStatus.COMPLETED
            job.completed_at = utc_now()
            return self.store.save(job)
        except (NonAgriculturalGoodsError, ValueError, KeyError, RuntimeError, OSError) as exc:
            job.status = ResearchJobStatus.FAILED
            job.error_message = str(exc)
            job.completed_at = utc_now()
            return self.store.save(job)

    def cancel_job(self, job_id: str, *, org_id: str) -> ResearchJobRecord:
        job = self.store.get(job_id)
        if job is None or job.org_id != org_id:
            raise KeyError("Research job not found for organization")
        if job.status in (ResearchJobStatus.COMPLETED, ResearchJobStatus.FAILED):
            return job
        job.status = ResearchJobStatus.CANCELLED
        job.completed_at = utc_now()
        return self.store.save(job)

    def get_job(self, job_id: str, *, org_id: str) -> ResearchJobRecord | None:
        job = self.store.get(job_id)
        if job is None or job.org_id != org_id:
            return None
        return job

    def list_jobs(self, *, org_id: str, limit: int = 50) -> list[ResearchJobRecord]:
        return self.store.list_for_org(org_id, limit=limit)
