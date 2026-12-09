"""ASK workspace REST + SSE endpoints under /api/ask/*."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import asc, desc
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import (
    AgentEvent,
    ApprovalEvent,
    AskConversation,
    AskMessage,
    BrowserProfileMetadata,
    BrowserSession,
    ContactObservation,
    DatasetDefinition,
    DatasetRow,
    DiscoveredCompany,
    EvidenceObservation,
    IntegrationCredential,
    LeadScore,
    MonitorRule,
    MonitorRun,
    OrgQuota,
    RegistryCheck,
    ResearchJob,
)
from app.schemas.ask import (
    AskJobCreate,
    AskJobOut,
    AskMessageCreate,
    AskMessageOut,
    BrowserActionRequest,
    BrowserProfileCreate,
    BrowserProfileOut,
    BrowserSessionCreate,
    ConversationCreate,
    ConversationOut,
    DatasetCreate,
    DatasetOut,
    DatasetRowOut,
    MonitorRuleCreate,
    MonitorRuleOut,
    MonitorRulePatch,
    MonitorRunOut,
    VaultSecretCreate,
)
from app.security.ask_guards import AskBudgetExceededError
from app.services.ask_store import execute_ask_job, export_dataset_bytes, populate_dataset_rows
from app.services.audit import record_audit_log
from app.services.browser_sessions import (
    run_browser_action,
    serialize_browser_session,
    start_browser_session,
    stop_browser_session,
)
from app.services.monitor_scheduler import execute_monitor_rule
from app.services.vault import serialize_vault_meta, store_vault_secret
from app.trade_ai.ask import OllamaChatClient
from app.trade_ai.ask.integrations import integrations_feature_enabled
from app.trade_ai.ask.mcp_client import mcp_client_enabled
from app.trade_ai.ask.mcp_server import mcp_server_enabled

router = APIRouter(prefix="/api/ask", tags=["ask"])


def _check_ask_quota(db: Session, org_id: uuid.UUID) -> None:
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == org_id).first()
    if quota and quota.daily_ai_jobs_used >= quota.daily_ai_jobs_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Daily ASK / AI research job quota exceeded for organization.",
        )


# ---------------------------------------------------------------------------
# Conversations & Messages
# ---------------------------------------------------------------------------


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[ConversationOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(AskConversation)
        .filter(AskConversation.organization_id == auth.org_id)
        .order_by(desc(AskConversation.updated_at))
        .all()
    )
    return [ConversationOut.model_validate(r) for r in rows]


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ConversationOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = AskConversation(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        title=payload.title.strip(),
        default_mode=payload.default_mode,
        default_depth=payload.default_depth,
        language_hint=payload.language_hint,
    )
    db.add(conv)
    db.commit()
    return ConversationOut.model_validate(conv)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(conv)
    db.commit()


@router.get("/conversations/{conversation_id}/messages", response_model=list[AskMessageOut])
def list_conversation_messages(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[AskMessageOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = (
        db.query(AskMessage)
        .filter(AskMessage.conversation_id == conversation_id)
        .order_by(asc(AskMessage.created_at))
        .all()
    )
    return [AskMessageOut.model_validate(m) for m in msgs]


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def send_conversation_message(
    conversation_id: uuid.UUID,
    payload: AskMessageCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    _check_ask_quota(db, auth.org_id)

    user_msg = AskMessage(
        conversation_id=conv.id,
        organization_id=auth.org_id,
        role="user",
        content=payload.content.strip(),
        attachments_json=payload.attachments,
    )
    db.add(user_msg)
    db.flush()

    job = ResearchJob(
        organization_id=auth.org_id,
        requested_by_user_id=auth.user_id,
        conversation_id=conv.id,
        job_type=f"ask_{payload.mode}",
        mode=payload.mode,
        depth=payload.depth,
        query_params={
            "goal": payload.content.strip(),
            "filters": payload.filters,
            "max_records": payload.max_records,
            "output_schema": payload.output_schema,
            "extra_params": payload.extra_params,
        },
        budget_json=payload.budget or {"max_records": payload.max_records or 10},
        status="queued",
    )
    db.add(job)
    db.flush()
    user_msg.job_id = job.id

    try:
        execute_ask_job(db, job=job, org_id=auth.org_id, user_id=auth.user_id, role=auth.role)
    except AskBudgetExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    record_audit_log(
        db,
        action="ask.message_job_executed",
        resource_type="research_job",
        resource_id=str(job.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"mode": payload.mode, "depth": payload.depth},
    )
    db.commit()

    return {
        "message": AskMessageOut.model_validate(user_msg).model_dump(mode="json"),
        "job": AskJobOut.model_validate(job).model_dump(mode="json"),
    }


# ---------------------------------------------------------------------------
# Jobs & SSE Streaming
# ---------------------------------------------------------------------------


@router.get("/jobs", response_model=list[AskJobOut])
def list_ask_jobs(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[AskJobOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(ResearchJob)
        .filter(ResearchJob.organization_id == auth.org_id)
        .order_by(desc(ResearchJob.created_at))
        .limit(50)
        .all()
    )
    return [AskJobOut.model_validate(r) for r in rows]


@router.post("/jobs", response_model=AskJobOut, status_code=status.HTTP_201_CREATED)
def launch_ask_job(
    payload: AskJobCreate,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskJobOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    if idempotency_key:
        existing = (
            db.query(ResearchJob)
            .filter(
                ResearchJob.organization_id == auth.org_id,
                ResearchJob.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing:
            return AskJobOut.model_validate(existing)

    _check_ask_quota(db, auth.org_id)

    job = ResearchJob(
        organization_id=auth.org_id,
        requested_by_user_id=auth.user_id,
        conversation_id=payload.conversation_id,
        job_type=f"ask_{payload.mode}",
        mode=payload.mode,
        depth=payload.depth,
        query_params={"goal": payload.goal.strip(), **payload.input_params},
        budget_json=payload.budget,
        idempotency_key=idempotency_key,
        status="queued",
    )
    db.add(job)
    db.flush()

    try:
        execute_ask_job(db, job=job, org_id=auth.org_id, user_id=auth.user_id, role=auth.role)
    except AskBudgetExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    record_audit_log(
        db,
        action="ask.job_launched",
        resource_type="research_job",
        resource_id=str(job.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    return AskJobOut.model_validate(job)


@router.get("/jobs/{job_id}", response_model=AskJobOut)
def get_ask_job(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskJobOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    return AskJobOut.model_validate(job)


@router.get("/jobs/{job_id}/events")
def stream_ask_job_events(
    job_id: uuid.UUID,
    since_seq: int = Query(default=0, ge=0),
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> StreamingResponse:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")

    effective_since = since_seq
    if last_event_id and last_event_id.isdigit():
        effective_since = max(effective_since, int(last_event_id))

    events = (
        db.query(AgentEvent)
        .filter(AgentEvent.job_id == job_id, AgentEvent.seq > effective_since)
        .order_by(asc(AgentEvent.seq))
        .all()
    )

    def _event_gen():
        for ev in events:
            data = json.dumps(
                {
                    "id": str(ev.id),
                    "job_id": str(ev.job_id),
                    "seq": ev.seq,
                    "event_type": ev.event_type,
                    "payload_json": ev.payload_json,
                    "created_at": ev.created_at.isoformat(),
                }
            )
            yield f"id: {ev.seq}\nevent: {ev.event_type}\ndata: {data}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@router.post("/jobs/{job_id}/cancel", response_model=AskJobOut)
def cancel_ask_job(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskJobOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    job.cancel_requested = True
    if job.status in {"queued", "running"}:
        job.status = "cancelled"
        job.completed_at = datetime.now(timezone.utc)
    db.commit()
    return AskJobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=AskJobOut)
def retry_ask_job(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskJobOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    _check_ask_quota(db, auth.org_id)
    job.cancel_requested = False
    execute_ask_job(db, job=job, org_id=auth.org_id, user_id=auth.user_id, role=auth.role)
    return AskJobOut.model_validate(job)


@router.get("/jobs/{job_id}/results")
def get_ask_job_results(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")

    companies = (
        db.query(DiscoveredCompany)
        .filter(DiscoveredCompany.job_id == job_id)
        .all()
    )
    comp_ids = [c.id for c in companies]
    evidences = (
        db.query(EvidenceObservation)
        .filter(EvidenceObservation.job_id == job_id)
        .all()
    )
    contacts = (
        db.query(ContactObservation)
        .filter(ContactObservation.discovered_company_id.in_(comp_ids))
        .all()
        if comp_ids
        else []
    )
    checks = (
        db.query(RegistryCheck)
        .filter(RegistryCheck.discovered_company_id.in_(comp_ids))
        .all()
        if comp_ids
        else []
    )
    scores = (
        db.query(LeadScore)
        .filter(LeadScore.discovered_company_id.in_(comp_ids))
        .all()
        if comp_ids
        else []
    )

    score_map = {s.discovered_company_id: s for s in scores}
    summary = dict(job.result_summary or {})

    return {
        "job": AskJobOut.model_validate(job).model_dump(mode="json"),
        "answer_markdown": summary.get("answer_markdown", ""),
        "plan_steps": summary.get("plan_steps", []),
        "search_results": summary.get("search_results", []),
        "fetch_results": summary.get("fetch_results", []),
        "discovered_companies": [
            {
                "id": str(c.id),
                "legal_name": c.legal_name,
                "trading_name": c.trading_name,
                "website": c.website,
                "city": c.city,
                "state_region": c.state_region,
                "country_code": c.country_code,
                "company_type": c.company_type,
                "buyer_activity_status": c.buyer_activity_status,
                "categories_json": c.categories_json,
                "hs_codes_json": c.hs_codes_json,
                "verification_state": c.verification_state,
                "approval_status": c.approval_status,
                "contacts": [
                    {
                        "id": str(ct.id),
                        "contact_type": ct.contact_type,
                        "normalized_value": ct.normalized_value,
                        "label": ct.label,
                        "syntax_valid": ct.syntax_valid,
                        "mx_checked": ct.mx_checked,
                        "is_published_official": ct.is_published_official,
                        "source_url": ct.source_url,
                        "opt_out_status": ct.opt_out_status,
                    }
                    for ct in contacts
                    if ct.discovered_company_id == c.id
                ],
                "registry_checks": [
                    {
                        "id": str(rc.id),
                        "registry_type": rc.registry_type,
                        "jurisdiction": rc.jurisdiction,
                        "identifier_masked": rc.identifier_masked,
                        "status": rc.status,
                        "source_url": rc.source_url,
                        "limitations": rc.limitations,
                    }
                    for rc in checks
                    if rc.discovered_company_id == c.id
                ],
                "lead_score": (
                    {
                        "identity_score": float(score_map[c.id].identity_score),
                        "product_relevance_score": float(score_map[c.id].product_relevance_score),
                        "contact_availability_score": float(score_map[c.id].contact_availability_score),
                        "activity_score": float(score_map[c.id].activity_score),
                        "freshness_score": float(score_map[c.id].freshness_score),
                        "overall_score": float(score_map[c.id].overall_score),
                        "explanation": score_map[c.id].explanation,
                    }
                    if c.id in score_map
                    else None
                ),
            }
            for c in companies
        ],
        "evidences": [
            {
                "id": str(e.id),
                "field_name": e.field_name,
                "field_value": e.field_value,
                "source_url": e.source_url,
                "source_type": e.source_type,
                "provider_name": e.provider_name,
                "excerpt": e.excerpt,
                "record_period": e.record_period,
                "verification_status": e.verification_status,
                "confidence_reason": e.confidence_reason,
                "limitations": e.limitations,
                "is_conflicting": e.is_conflicting,
                "retrieved_at": e.retrieved_at.isoformat(),
            }
            for e in evidences
        ],
        "outreach_draft_preview": summary.get("outreach_draft_preview"),
        "limitations": summary.get("limitations", []),
    }


# ---------------------------------------------------------------------------
# Browser Sessions & Profiles
# ---------------------------------------------------------------------------


@router.post("/browser/sessions", status_code=status.HTTP_201_CREATED)
def create_browser_session(
    payload: BrowserSessionCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    sess = start_browser_session(
        db,
        org_id=auth.org_id,
        user_id=auth.user_id,
        start_url=payload.start_url,
        timeout_minutes=payload.timeout_minutes,
        profile_id=payload.profile_id,
    )
    return serialize_browser_session(sess, user_id=auth.user_id, role=auth.role)


@router.get("/browser/sessions/{session_id}")
def get_browser_session(
    session_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    sess = db.get(BrowserSession, session_id)
    if not sess or sess.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser session not found.")
    return serialize_browser_session(sess, user_id=auth.user_id, role=auth.role)


@router.post("/browser/sessions/{session_id}/action")
def execute_browser_action(
    session_id: uuid.UUID,
    payload: BrowserActionRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    sess = db.get(BrowserSession, session_id)
    if not sess or sess.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser session not found.")
    sess, extracted = run_browser_action(
        db,
        sess=sess,
        org_id=auth.org_id,
        user_id=auth.user_id,
        action=payload.action,
        url=payload.url,
        selector=payload.selector,
    )
    return serialize_browser_session(sess, user_id=auth.user_id, role=auth.role, extracted_text=extracted)


@router.post("/browser/sessions/{session_id}/stop")
def close_browser_session(
    session_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    sess = db.get(BrowserSession, session_id)
    if not sess or sess.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser session not found.")
    sess = stop_browser_session(db, sess)
    return serialize_browser_session(sess, user_id=auth.user_id, role=auth.role)


@router.get("/browser/profiles", response_model=list[BrowserProfileOut])
def list_browser_profiles(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[BrowserProfileOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(BrowserProfileMetadata)
        .filter(BrowserProfileMetadata.organization_id == auth.org_id)
        .order_by(desc(BrowserProfileMetadata.created_at))
        .all()
    )
    return [BrowserProfileOut.model_validate(r) for r in rows]


@router.post("/browser/profiles", response_model=BrowserProfileOut, status_code=status.HTTP_201_CREATED)
def create_browser_profile(
    payload: BrowserProfileCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> BrowserProfileOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if not payload.consent_confirmed:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Consent must be confirmed.")
    prof = BrowserProfileMetadata(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        name=payload.name.strip(),
        domain_scope=payload.domain_scope.strip(),
        consent_confirmed=True,
        status="active",
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db.add(prof)
    db.commit()
    return BrowserProfileOut.model_validate(prof)


@router.delete("/browser/profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_browser_profile(
    profile_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    prof = db.get(BrowserProfileMetadata, profile_id)
    if not prof or prof.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser profile not found.")
    db.delete(prof)
    db.commit()


# ---------------------------------------------------------------------------
# Monitors
# ---------------------------------------------------------------------------


@router.get("/monitors", response_model=list[MonitorRuleOut])
def list_monitors(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[MonitorRuleOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(MonitorRule)
        .filter(MonitorRule.organization_id == auth.org_id, MonitorRule.status != "deleted")
        .order_by(desc(MonitorRule.created_at))
        .all()
    )
    return [MonitorRuleOut.model_validate(r) for r in rows]


@router.post("/monitors", response_model=MonitorRuleOut, status_code=status.HTTP_201_CREATED)
def create_monitor(
    payload: MonitorRuleCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> MonitorRuleOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = MonitorRule(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        name=payload.name.strip(),
        target_type=payload.target_type,
        target_value=payload.target_value.strip(),
        condition_prompt=payload.condition_prompt.strip(),
        cadence_minutes=payload.cadence_minutes,
        notify_in_app=payload.notify_in_app,
        status="active",
        next_run_at=datetime.now(timezone.utc) + timedelta(minutes=payload.cadence_minutes),
    )
    db.add(rule)
    db.commit()
    return MonitorRuleOut.model_validate(rule)


@router.patch("/monitors/{rule_id}", response_model=MonitorRuleOut)
def update_monitor(
    rule_id: uuid.UUID,
    payload: MonitorRulePatch,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> MonitorRuleOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = db.get(MonitorRule, rule_id)
    if not rule or rule.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor rule not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rule, k, v)
    db.commit()
    return MonitorRuleOut.model_validate(rule)


@router.delete("/monitors/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_monitor(
    rule_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = db.get(MonitorRule, rule_id)
    if not rule or rule.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor rule not found.")
    db.delete(rule)
    db.commit()


@router.post("/monitors/{rule_id}/run", response_model=MonitorRunOut)
def run_monitor_now(
    rule_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> MonitorRunOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = db.get(MonitorRule, rule_id)
    if not rule or rule.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor rule not found.")
    run = execute_monitor_rule(db, rule)
    return MonitorRunOut.model_validate(run)


@router.get("/monitors/{rule_id}/runs", response_model=list[MonitorRunOut])
def list_monitor_runs(
    rule_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[MonitorRunOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = db.get(MonitorRule, rule_id)
    if not rule or rule.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor rule not found.")
    runs = db.query(MonitorRun).filter(MonitorRun.rule_id == rule_id).order_by(desc(MonitorRun.ran_at)).all()
    return [MonitorRunOut.model_validate(r) for r in runs]


# ---------------------------------------------------------------------------
# Datasets & Export
# ---------------------------------------------------------------------------


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[DatasetOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    defs = (
        db.query(DatasetDefinition)
        .filter(DatasetDefinition.organization_id == auth.org_id)
        .order_by(desc(DatasetDefinition.created_at))
        .all()
    )
    out = []
    for d in defs:
        rows = db.query(DatasetRow).filter(DatasetRow.dataset_id == d.id).all()
        out.append(
            DatasetOut(
                id=d.id,
                name=d.name,
                prompt=d.prompt,
                schema_json=d.schema_json,
                filters_json=d.filters_json,
                target_count=d.target_count,
                status=d.status,
                created_at=d.created_at,
                updated_at=d.updated_at,
                rows=[DatasetRowOut.model_validate(r) for r in rows],
            )
        )
    return out


@router.post("/datasets", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
def create_dataset(
    payload: DatasetCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> DatasetOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    ds = DatasetDefinition(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        conversation_id=payload.conversation_id,
        name=payload.name.strip(),
        prompt=payload.prompt.strip(),
        schema_json=payload.schema_json,
        filters_json=payload.filters_json,
        target_count=payload.target_count,
        status="running",
    )
    db.add(ds)
    db.flush()
    rows = populate_dataset_rows(db, dataset=ds, org_id=auth.org_id)
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        prompt=ds.prompt,
        schema_json=ds.schema_json,
        filters_json=ds.filters_json,
        target_count=ds.target_count,
        status=ds.status,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
        rows=[DatasetRowOut.model_validate(r) for r in rows],
    )


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(
    dataset_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> DatasetOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    ds = db.get(DatasetDefinition, dataset_id)
    if not ds or ds.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    rows = db.query(DatasetRow).filter(DatasetRow.dataset_id == ds.id).all()
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        prompt=ds.prompt,
        schema_json=ds.schema_json,
        filters_json=ds.filters_json,
        target_count=ds.target_count,
        status=ds.status,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
        rows=[DatasetRowOut.model_validate(r) for r in rows],
    )


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    dataset_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    ds = db.get(DatasetDefinition, dataset_id)
    if not ds or ds.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    db.delete(ds)
    db.commit()


@router.get("/datasets/{dataset_id}/export")
def export_dataset(
    dataset_id: uuid.UUID,
    format: str = Query(default="csv", pattern="^(csv|xlsx|json)$"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    ds = db.get(DatasetDefinition, dataset_id)
    if not ds or ds.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    rows = db.query(DatasetRow).filter(DatasetRow.dataset_id == ds.id).all()
    data, media_type, filename = export_dataset_bytes(dataset=ds, rows=rows, fmt=format)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/datasets/{dataset_id}/rows/{row_id}/approve")
def approve_dataset_row_for_review(
    dataset_id: uuid.UUID,
    row_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    row = (
        db.query(DatasetRow)
        .filter(DatasetRow.id == row_id, DatasetRow.dataset_id == dataset_id)
        .first()
    )
    if not row or row.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset row not found.")

    # Never auto-publish unverified private research; admin approves directly, others queue for review
    row.approval_status = "approved_for_marketplace" if auth.role in {"admin", "moderator"} else "pending_review"
    db.add(
        ApprovalEvent(
            organization_id=auth.org_id,
            actor_user_id=auth.user_id,
            action_type="dataset_import",
            target_type="dataset_row",
            target_id=str(row.id),
            decision="approved" if row.approval_status == "approved_for_marketplace" else "approved",
            notes="Submitted via ASK dataset review",
        )
    )
    db.commit()
    return {"status": row.approval_status}


# ---------------------------------------------------------------------------
# Vault & Provider Status
# ---------------------------------------------------------------------------


@router.get("/vault")
def list_vault_secrets(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    creds = (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.organization_id == auth.org_id,
            IntegrationCredential.instance_id.is_(None),
        )
        .order_by(desc(IntegrationCredential.created_at))
        .all()
    )
    return [serialize_vault_meta(c) for c in creds]


@router.post("/vault", status_code=status.HTTP_201_CREATED)
def create_vault_secret(
    payload: VaultSecretCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    cred = store_vault_secret(
        db,
        organization_id=auth.org_id,
        name=payload.name,
        secret_value=payload.secret_value,
        domain_scope=payload.domain_scope,
        secret_type=payload.secret_type,
        instance_id=None,
    )
    db.commit()
    return serialize_vault_meta(cred)


@router.delete("/vault/{secret_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vault_secret(
    secret_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    cred = db.get(IntegrationCredential, secret_id)
    if not cred or cred.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vault secret not found.")
    db.delete(cred)
    db.commit()


@router.get("/providers/status")
def get_ask_providers_status(
    auth: AuthContext = Depends(get_current_auth),
) -> dict:
    settings = get_settings()
    ollama_models: list[str] = []
    ollama_status = "not_configured"
    ollama_available = False
    ollama_error: str | None = None
    try:
        ollama = OllamaChatClient(base_url=settings.OLLAMA_BASE_URL, default_model=settings.OLLAMA_MODEL)
        reachable, models, err = ollama.list_installed_models()
        ollama_models = [str(m.get("name")) for m in models if isinstance(m, dict) and m.get("name")]
        ollama_error = err
        if reachable and ollama_models:
            ollama_status = "connected"
            ollama_available = True
        elif reachable:
            ollama_status = "degraded"
    except Exception as exc:
        ollama_status = "not_configured"
        ollama_error = str(exc)

    active_model = settings.OLLAMA_MODEL if settings.OLLAMA_MODEL in ollama_models else (ollama_models[0] if ollama_models else None)
    searx_status = "connected" if settings.SEARXNG_BASE_URL else "not_configured"
    pw_status = "connected"
    try:
        import playwright  # noqa: F401
    except ImportError:
        pw_status = "not_installed"

    return {
        "active_provider": "deterministic",
        "ollama_available": ollama_available,
        "ollama": {
            "available": ollama_available,
            "active_model": active_model,
            "status": ollama_status,
            "installed_models": ollama_models,
            "error": ollama_error,
        },
        "local_runtime": {
            "ollama": {
                "status": ollama_status,
                "available": ollama_available,
                "base_url": settings.OLLAMA_BASE_URL,
                "default_model": settings.OLLAMA_MODEL,
                "active_model": active_model,
                "installed_models": ollama_models,
                "error": ollama_error,
            },
            "searxng": {
                "status": searx_status,
                "configured": bool(settings.SEARXNG_BASE_URL),
            },
            "playwright_chromium": {"status": pw_status},
            "deterministic_fallback": {"status": "connected"},
        },
        "feature_flags": {
            "ASK_OPTIONAL_INTEGRATIONS_ENABLED": integrations_feature_enabled(),
            "ASK_MCP_CLIENT_ENABLED": mcp_client_enabled(),
            "ASK_MCP_SERVER_ENABLED": mcp_server_enabled(),
        },
    }
