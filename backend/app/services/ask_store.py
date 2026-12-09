"""Durable ASK job persistence, orchestrator bridge, and dataset export helpers."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.models import (
    AgentEvent,
    AskConversation,
    AskMessage,
    ContactObservation,
    DatasetDefinition,
    DatasetRow,
    DiscoveredCompany,
    EvidenceObservation,
    LeadScore,
    OrgQuota,
    RegistryCheck,
    ResearchJob,
    ResearchTask,
    UsageRecord,
)
from app.security.ask_guards import (
    AskBudgetPolicy,
    AskConcurrencyGuard,
    sanitize_dataset_rows_for_export,
)
from app.trade_ai.ask import (
    ASKBudgeConfig,
    ASKDepth,
    ASKEvent,
    ASKMode,
    ASKOrchestrator,
    ASKRunRequest,
    DatasetSchemaField,
    OllamaChatClient,
)

_JOB_CONCURRENCY = AskConcurrencyGuard(max_jobs_per_org=3, max_browsers_per_org=2)


def _normalize_schema_fields(raw_schema: Any) -> list[DatasetSchemaField]:
    if not raw_schema:
        return []
    fields: list[DatasetSchemaField] = []
    if isinstance(raw_schema, list):
        for item in raw_schema:
            if isinstance(item, dict) and item.get("name"):
                fields.append(
                    DatasetSchemaField(
                        name=str(item["name"]),
                        field_type=str(item.get("type") or item.get("field_type") or "string"),
                        required=bool(item.get("required", False)),
                        description=str(item.get("description") or ""),
                    )
                )
    elif isinstance(raw_schema, dict) and isinstance(raw_schema.get("fields"), list):
        return _normalize_schema_fields(raw_schema["fields"])
    return fields


def execute_ask_job(
    db: Session,
    *,
    job: ResearchJob,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> ResearchJob:
    """Execute ASKOrchestrator synchronously/durably and persist events, entities, and assistant message."""
    set_rls_context(db, user_id=user_id, org_id=org_id, role=role, bypass=False)
    settings = get_settings()

    params = dict(job.query_params or {})
    goal = str(params.get("goal") or params.get("content") or "Agricultural trade research")
    mode_val = (job.mode or "auto").lower()
    depth_val = (job.depth or "standard").lower()

    depth_policy = AskBudgetPolicy.for_depth(depth_val)
    budget_in = dict(job.budget_json or {})
    max_records = int(budget_in.get("max_records") or params.get("max_records") or min(10, depth_policy.max_records))
    max_tokens = int(budget_in.get("max_llm_tokens") or depth_policy.max_llm_tokens)
    max_time = int(budget_in.get("max_time_seconds") or 60)
    max_fetch = int(budget_in.get("max_fetch_urls") or min(10, depth_policy.max_urls))

    filters = dict(params.get("filters") or {})
    extra = dict(params.get("extra_params") or {})
    urls = list(params.get("urls") or extra.get("urls") or [])
    schema_fields = _normalize_schema_fields(params.get("output_schema"))

    req = ASKRunRequest(
        goal=goal,
        mode=ASKMode(mode_val),
        depth=ASKDepth(depth_val),
        country=filters.get("country") or params.get("country"),
        origin_country=filters.get("origin_country") or params.get("origin_country"),
        commodity=filters.get("commodity") or params.get("commodity"),
        hs_code=filters.get("hs_code") or params.get("hs_code"),
        category_slug=filters.get("category_slug") or params.get("category_slug"),
        urls=urls[:10],
        output_schema=schema_fields,
        include_sites=list(params.get("include_sites") or []),
        exclude_sites=list(params.get("exclude_sites") or []),
        budget=ASKBudgeConfig(
            max_records=max(1, min(50, max_records)),
            max_time_seconds=max(5, min(300, max_time)),
            max_llm_tokens=max(128, min(16384, max_tokens)),
            max_fetch_urls=max(1, min(10, max_fetch)),
        ),
        ollama_model=extra.get("ollama_model") or settings.OLLAMA_MODEL,
        policy_mode=str(extra.get("policy_mode") or "local_only"),
    )

    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    db.flush()

    existing_max_seq = (
        db.query(AgentEvent)
        .filter(AgentEvent.job_id == job.id)
        .count()
    )
    seq_counter = existing_max_seq

    def _persist_event(ev: ASKEvent) -> None:
        nonlocal seq_counter
        seq_counter += 1
        db.add(
            AgentEvent(
                job_id=job.id,
                organization_id=org_id,
                seq=seq_counter,
                event_type=ev.event_type,
                payload_json={
                    "role": ev.role.value if ev.role else None,
                    **ev.payload,
                },
            )
        )
        db.flush()

    def _is_cancelled() -> bool:
        db.refresh(job, attribute_names=["cancel_requested"])
        return bool(job.cancel_requested)

    orchestrator = ASKOrchestrator(
        ollama_client=OllamaChatClient(base_url=settings.OLLAMA_BASE_URL),
    )
    with _JOB_CONCURRENCY.acquire(str(org_id), kind="job"):
        run_res = orchestrator.run(req, event_sink=_persist_event, cancel_check=_is_cancelled)

    job.status = run_res.status
    job.provider_used = run_res.provider_used
    job.usage_summary_json = run_res.usage_summary
    job.completed_at = datetime.now(timezone.utc)
    job.result_summary = {
        "mode_requested": run_res.mode_requested.value,
        "mode_executed": run_res.mode_executed.value,
        "language_detected": run_res.language_detected,
        "degraded": run_res.degraded,
        "plan_steps": run_res.plan_steps,
        "answer_markdown": run_res.answer_markdown,
        "search_results": [r.model_dump(mode="json") for r in run_res.search_results],
        "fetch_results": [r.model_dump(mode="json") for r in run_res.fetch_results],
        "outreach_draft_preview": run_res.outreach_draft_preview,
        "limitations": run_res.limitations,
    }

    # Record task summary
    db.add(
        ResearchTask(
            job_id=job.id,
            organization_id=org_id,
            role_name="orchestrator",
            tool_name=run_res.mode_executed.value,
            status="cancelled" if run_res.status == "cancelled" else "completed",
            input_json={"goal": goal, "mode": mode_val, "depth": depth_val},
            output_json={"company_count": len(run_res.discovered_companies)},
            started_at=job.started_at,
            completed_at=job.completed_at,
        )
    )

    # Persist discovered companies, evidence, contacts, registry checks, and lead scores
    for prof in run_res.discovered_companies:
        comp = DiscoveredCompany(
            organization_id=org_id,
            job_id=job.id,
            legal_name=prof.legal_name,
            trading_name=prof.trading_name,
            website=prof.website,
            address=prof.address,
            city=prof.city,
            state_region=prof.state_region,
            country_code=(prof.country_code or "XX")[:20],
            company_type=prof.company_type,
            buyer_activity_status=prof.buyer_activity_status.value,
            categories_json=prof.categories,
            hs_codes_json=prof.hs_codes,
            origin_countries_json=prof.origin_countries,
            destination_countries_json=prof.destination_countries,
            moq_summary=prof.moq_summary,
            capacity_summary=prof.capacity_summary,
            price_summary=prof.price_summary,
            verification_state=prof.verification_state.value,
            approval_status=prof.approval_status,
        )
        db.add(comp)
        db.flush()

        for ev in prof.evidences:
            db.add(
                EvidenceObservation(
                    organization_id=org_id,
                    discovered_company_id=comp.id,
                    job_id=job.id,
                    field_name=ev.field_name,
                    field_value=str(ev.field_value) if ev.field_value is not None else None,
                    source_url=ev.source_url[:500],
                    source_type=ev.source_type,
                    provider_name=ev.provider_name,
                    excerpt=ev.excerpt,
                    record_period=ev.record_period,
                    verification_status=ev.verification_status,
                    confidence_reason=ev.confidence_reason,
                    limitations=ev.limitations,
                    is_conflicting=ev.is_conflicting,
                    retrieved_at=ev.retrieved_at,
                )
            )

        for c in prof.contacts:
            db.add(
                ContactObservation(
                    organization_id=org_id,
                    discovered_company_id=comp.id,
                    contact_type=c.contact_type,
                    normalized_value=c.normalized_value,
                    label=c.label,
                    syntax_valid=c.syntax_valid,
                    mx_checked=c.mx_checked,
                    is_published_official=c.is_published_official,
                    source_url=c.source_url[:500],
                    retrieved_at=c.retrieved_at,
                    opt_out_status=c.opt_out_status,
                )
            )

        for rc in prof.registry_checks:
            db.add(
                RegistryCheck(
                    organization_id=org_id,
                    discovered_company_id=comp.id,
                    registry_type=rc.registry_type if rc.registry_type in {"IEC", "GSTIN", "CIN_LLPIN", "APEDA_RCMC", "FSSAI", "UK_COMPANIES_HOUSE", "EU_VIES"} else "OTHER",
                    jurisdiction=rc.jurisdiction[:60],
                    identifier_masked=rc.identifier_masked,
                    status=rc.status,
                    source_url=rc.source_url[:400] if rc.source_url else None,
                    limitations=rc.limitations,
                    checked_at=rc.checked_at,
                    raw_summary_json=rc.raw_summary,
                )
            )

        if prof.lead_score is not None:
            db.add(
                LeadScore(
                    organization_id=org_id,
                    discovered_company_id=comp.id,
                    identity_score=Decimal(str(prof.lead_score.identity_score)),
                    product_relevance_score=Decimal(str(prof.lead_score.product_relevance_score)),
                    contact_availability_score=Decimal(str(prof.lead_score.contact_availability_score)),
                    activity_score=Decimal(str(prof.lead_score.activity_score)),
                    freshness_score=Decimal(str(prof.lead_score.freshness_score)),
                    overall_score=Decimal(str(prof.lead_score.overall_score)),
                    explanation=prof.lead_score.explanation,
                )
            )

    # Persist top-level evidences not tied to a single company
    for ev in run_res.evidences:
        db.add(
            EvidenceObservation(
                organization_id=org_id,
                discovered_company_id=None,
                job_id=job.id,
                field_name=ev.field_name,
                field_value=str(ev.field_value) if ev.field_value is not None else None,
                source_url=ev.source_url[:500],
                source_type=ev.source_type,
                provider_name=ev.provider_name,
                excerpt=ev.excerpt,
                record_period=ev.record_period,
                verification_status=ev.verification_status,
                confidence_reason=ev.confidence_reason,
                limitations=ev.limitations,
                is_conflicting=ev.is_conflicting,
                retrieved_at=ev.retrieved_at,
            )
        )

    # Persist dataset if datasets mode produced rows
    if run_res.dataset_result and run_res.dataset_result.rows:
        ds = DatasetDefinition(
            organization_id=org_id,
            user_id=user_id,
            conversation_id=job.conversation_id,
            name=run_res.dataset_result.dataset_name[:200],
            prompt=goal,
            schema_json=[f.model_dump() for f in run_res.dataset_result.schema_fields],
            filters_json=filters,
            target_count=max_records,
            status="partial" if run_res.dataset_result.partial else "completed",
        )
        db.add(ds)
        db.flush()
        for row in run_res.dataset_result.rows:
            db.add(
                DatasetRow(
                    dataset_id=ds.id,
                    organization_id=org_id,
                    row_data_json=row.row_data,
                    cell_provenance_json=row.cell_provenance,
                    dedupe_key=row.dedupe_key[:200],
                    approval_status=row.approval_status,
                )
            )

    # Record usage metrics
    tokens_used = int(run_res.usage_summary.get("llm_tokens", 0) or 0)
    db.add(
        UsageRecord(
            organization_id=org_id,
            user_id=user_id,
            job_id=job.id,
            provider_key=run_res.provider_used,
            metric_type="llm_tokens",
            quantity=Decimal(tokens_used),
            estimated_cost_usd=Decimal("0"),
            is_estimated=True,
        )
    )

    # Append assistant reply message to conversation if linked
    if job.conversation_id is not None:
        citations = [
            {
                "title": r.title,
                "url": r.url,
                "source_type": r.source_provider,
                "retrieved_at": r.retrieved_at.isoformat(),
                "excerpt": r.snippet,
            }
            for r in run_res.search_results[:6]
        ]
        db.add(
            AskMessage(
                conversation_id=job.conversation_id,
                organization_id=org_id,
                role="assistant",
                content=run_res.answer_markdown,
                citations_json=citations,
                job_id=job.id,
            )
        )
        conv = db.get(AskConversation, job.conversation_id)
        if conv:
            conv.updated_at = datetime.now(timezone.utc)

    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == org_id).first()
    if quota:
        quota.daily_ai_jobs_used += 1

    db.commit()
    return job


def export_dataset_bytes(
    *,
    dataset: DatasetDefinition,
    rows: list[DatasetRow],
    fmt: str,
) -> tuple[bytes, str, str]:
    """Export DatasetRows as formula-injection-safe CSV, XLSX, or JSON."""
    schema_cols = [str(c.get("name")) for c in (dataset.schema_json or []) if c.get("name")]
    if not schema_cols and rows:
        schema_cols = list((rows[0].row_data_json or {}).keys())
    headers = [*schema_cols, "provenance_urls", "approval_status"]

    raw_rows: list[list[Any]] = []
    for r in rows:
        data = r.row_data_json or {}
        prov = r.cell_provenance_json or {}
        urls = sorted(
            {
                str(v.get("source_url"))
                for v in prov.values()
                if isinstance(v, dict) and v.get("source_url")
            }
        )
        raw_rows.append([data.get(col, "") for col in schema_cols] + [" | ".join(urls), r.approval_status])

    safe_headers, safe_rows = sanitize_dataset_rows_for_export(headers, raw_rows)

    if fmt == "json":
        payload = {
            "dataset_id": str(dataset.id),
            "name": dataset.name,
            "rows": [
                {
                    "id": str(r.id),
                    "row_data": r.row_data_json,
                    "cell_provenance": r.cell_provenance_json,
                    "approval_status": r.approval_status,
                }
                for r in rows
            ],
        }
        return json.dumps(payload, indent=2).encode("utf-8"), "application/json", f"{dataset.id}.json"

    if fmt == "xlsx":
        import io

        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "ASK Dataset"
        ws.append(safe_headers)
        for sr in safe_rows:
            ws.append(sr)
        buf = io.BytesIO()
        wb.save(buf)
        return (
            buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{dataset.id}.xlsx",
        )

    # Default CSV
    from app.security.sanitization import render_safe_csv

    csv_text = render_safe_csv(safe_headers, safe_rows)
    return csv_text.encode("utf-8"), "text/csv; charset=utf-8", f"{dataset.id}.csv"


def populate_dataset_rows(
    db: Session,
    *,
    dataset: DatasetDefinition,
    org_id: uuid.UUID,
) -> list[DatasetRow]:
    """Run ASKOrchestrator in datasets mode to populate validated rows for a DatasetDefinition."""
    settings = get_settings()
    schema_fields = _normalize_schema_fields(dataset.schema_json)
    filters = dict(dataset.filters_json or {})
    req = ASKRunRequest(
        goal=dataset.prompt,
        mode=ASKMode.DATASETS,
        country=filters.get("country"),
        commodity=filters.get("commodity"),
        hs_code=filters.get("hs_code"),
        output_schema=schema_fields,
        budget=ASKBudgeConfig(max_records=max(1, min(50, dataset.target_count))),
        ollama_model=settings.OLLAMA_MODEL,
    )
    run_res = ASKOrchestrator(
        ollama_client=OllamaChatClient(base_url=settings.OLLAMA_BASE_URL)
    ).run(req)
    ds_res = run_res.dataset_result
    created: list[DatasetRow] = []
    if ds_res:
        for row in ds_res.rows:
            dr = DatasetRow(
                dataset_id=dataset.id,
                organization_id=org_id,
                row_data_json=row.row_data,
                cell_provenance_json=row.cell_provenance,
                dedupe_key=row.dedupe_key[:200],
                approval_status="private",
            )
            db.add(dr)
            created.append(dr)
        dataset.status = "partial" if ds_res.partial else "completed"
    else:
        dataset.status = "completed"
    db.commit()
    return created
