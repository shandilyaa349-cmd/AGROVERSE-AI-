"""ASK workspace REST + SSE endpoints under /api/ask/*."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Integer, asc, cast, desc, func, or_, select, text, tuple_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_roles
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import (
    AgentEvent,
    ApprovalEvent,
    AskAnswerFeedback,
    AskConversation,
    AskDocument,
    AskDocumentChunk,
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
    ResearchTask,
    StoredFile,
    UsageRecord,
)
from app.schemas.ask import (
    AskDocumentOut,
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
    ConversationRename,
    DatasetCreate,
    DatasetOut,
    DatasetRowOut,
    MonitorRuleCreate,
    MonitorRuleOut,
    MonitorRulePatch,
    MonitorRunOut,
    SupportEscalationStatusPatch,
    VaultSecretCreate,
)
from app.security.sanitization import AllowedUploadPolicy, UploadValidationError, validate_upload
from app.services.ai_providers import ProviderError, require_vision, validate_request_selection
from app.services.ask_documents import DocumentExtractionError, chunk_extracted_pages, extract_document
from app.services.ask_embeddings import (
    EmbeddingProviderError,
    embed_texts,
    embedding_fingerprint,
    private_embeddings_allowed,
)
from app.services.ask_mcp_bridge import execute_tenant_mcp_step
from app.services.ask_reports import build_ask_report_pdf
from app.services.ask_store import export_dataset_bytes, populate_dataset_rows
from app.services.audit import record_audit_log
from app.services.billing import add_usage, guard_storage, require_feature, reserve_research
from app.services.browser_sessions import (
    run_browser_action,
    serialize_browser_session,
    start_browser_session,
    stop_browser_session,
)
from app.services.google_drive import download_drive_file_for_ask, list_drive_files
from app.services.marketplace_quality import evidence_freshness, has_dated_source
from app.services.monitor_scheduler import execute_monitor_rule
from app.services.storage import (
    delete_private_object_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)
from app.services.tinyfish_research import poll_tinyfish_research_job
from app.services.trade_ai_routing import ScopedTradeAIManager
from app.services.vault import serialize_vault_meta, store_vault_secret
from app.trade_ai.ask import OllamaChatClient
from app.trade_ai.ask.integrations import integrations_feature_enabled
from app.trade_ai.ask.mcp_client import mcp_client_enabled
from app.trade_ai.ask.mcp_server import mcp_server_enabled
from app.trade_ai.ask.orchestrator import direct_public_contacts
from app.trade_ai.ask.schemas import RequirementFilters, SearchRequest
from app.trade_ai.ask.sourcing_sources import current_requirement_status, directory_references
from app.trade_ai.ask.tinyfish_client import TinyFishClient, TinyFishProviderError

router = APIRouter(prefix="/api/ask", tags=["ask"])
logger = logging.getLogger("agroverse.ask")


class AnswerFeedbackIn(BaseModel):
    rating: str = Field(pattern="^(helpful|unhelpful|incorrect_citation)$")
    comment: str | None = Field(default=None, max_length=1000)


@router.get("/messages/{message_id}/feedback")
def get_answer_feedback(message_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
                        db: Session = Depends(get_rls_db)):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    message = db.query(AskMessage).join(AskConversation).filter(
        AskMessage.id == message_id, AskMessage.organization_id == auth.org_id,
        AskConversation.organization_id == auth.org_id, AskConversation.user_id == auth.user_id,
        AskMessage.role == "assistant",
    ).first()
    if not message:
        raise HTTPException(404, "Answer not found.")
    feedback = db.query(AskAnswerFeedback).filter_by(
        message_id=message_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    job = db.get(ResearchJob, message.job_id) if message.job_id else None
    quality = (job.result_summary or {}).get("answer_quality") if job and job.organization_id == auth.org_id \
        and job.requested_by_user_id == auth.user_id else None
    return {"rating": feedback.rating if feedback else None, "comment": feedback.comment if feedback else None,
            "quality": quality}


@router.put("/messages/{message_id}/feedback")
def save_answer_feedback(message_id: uuid.UUID, payload: AnswerFeedbackIn,
                         auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    from sqlalchemy.dialects.postgresql import insert

    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    message = db.query(AskMessage).join(AskConversation).filter(
        AskMessage.id == message_id, AskMessage.organization_id == auth.org_id,
        AskConversation.organization_id == auth.org_id, AskConversation.user_id == auth.user_id,
        AskMessage.role == "assistant",
    ).first()
    if not message:
        raise HTTPException(404, "Answer not found.")
    statement = insert(AskAnswerFeedback).values(
        organization_id=auth.org_id, user_id=auth.user_id, message_id=message_id,
        rating=payload.rating, comment=(payload.comment or "").strip() or None,
    ).on_conflict_do_update(
        constraint="uq_ask_answer_feedback_user",
        set_={"rating": payload.rating, "comment": (payload.comment or "").strip() or None},
    )
    db.execute(statement)
    db.commit()
    return {"saved": True}


@router.get("/quality/overview")
def quality_overview(days: int = Query(default=30, ge=1, le=90),
                     auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    # Platform administrators receive aggregate counts only, never private answer content.
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=True)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    quality = ResearchJob.result_summary["answer_quality"]
    rows = db.execute(select(
        ResearchJob.status, func.count(),
        func.avg(func.extract("epoch", ResearchJob.completed_at - ResearchJob.started_at)),
        func.coalesce(func.sum(cast(quality["claims"].as_string(), Integer)), 0),
        func.coalesce(func.sum(cast(quality["cited"].as_string(), Integer)), 0),
        func.coalesce(func.sum(cast(quality["supported"].as_string(), Integer)), 0),
        func.count(quality.astext),
    ).where(ResearchJob.job_type.like("ask_%"), ResearchJob.created_at >= since)
      .group_by(ResearchJob.status)).all()
    feedback = db.execute(select(AskAnswerFeedback.rating, func.count()).where(
        AskAnswerFeedback.created_at >= since).group_by(AskAnswerFeedback.rating)).all()
    quality_passes, quality_failures = db.execute(select(
        func.count().filter(quality["review_required"].as_boolean().is_(False)),
        func.count().filter(quality["review_required"].as_boolean().is_(True)),
    ).where(ResearchJob.job_type.like("ask_%"), ResearchJob.created_at >= since)).one()
    estimated_cost, cost_records = db.execute(select(
        func.sum(UsageRecord.estimated_cost_usd), func.count(UsageRecord.id),
    ).join(ResearchJob, ResearchJob.id == UsageRecord.job_id).where(
        ResearchJob.job_type.like("ask_%"), UsageRecord.created_at >= since,
        UsageRecord.is_estimated.is_(True),
    )).one()
    usage = ResearchJob.usage_summary_json
    attempts, failures, tokens = db.execute(select(
        func.coalesce(func.sum(cast(usage["ai_provider_attempts"].as_string(), Integer)), 0),
        func.coalesce(func.sum(cast(usage["ai_provider_failures"].as_string(), Integer)), 0),
        func.coalesce(func.sum(cast(usage["llm_tokens_used"].as_string(), Integer)), 0),
    ).where(ResearchJob.job_type.like("ask_%"), ResearchJob.created_at >= since)).one()
    return {"checked_at": datetime.now(timezone.utc), "days": days,
            "statuses": [{"status": s, "count": n, "mean_seconds": float(str(t)) if t is not None else None,
                          "claims": c, "cited": ci, "supported": su, "evaluated": e}
                         for s, n, t, c, ci, su, e in rows],
            "feedback": {rating: count for rating, count in feedback},
            "provider_attempts": attempts, "provider_failures": failures, "reported_tokens": tokens,
            "quality_passes": quality_passes, "quality_failures": quality_failures,
            "estimated_cost_usd": str(estimated_cost) if cost_records else None, "actual_cost_usd": None}


def _lock_ask_idempotency(db: Session, org_id: uuid.UUID, key: str) -> None:
    """Serialize same-key submissions until the request transaction commits."""
    if key.startswith("monitor:"):
        raise HTTPException(status_code=422, detail="Reserved idempotency key.")
    if len(key) > 120:
        raise HTTPException(status_code=422, detail="Idempotency-Key is too long.")
    if db.bind and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"ask:{org_id}:{key}"})


def _validate_ask_attachments(
    db: Session, *, attachments: list[dict], org_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[list[dict], list[uuid.UUID]]:
    """Resolve uploaded document references from authoritative tenant-owned rows."""
    if len(attachments) > 5:
        raise HTTPException(422, "Attach at most five files or links.")
    document_ids: list[uuid.UUID] = []
    urls: list[dict] = []
    for item in attachments:
        if not isinstance(item, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid attachment reference."
            )
        raw_id = item.get("document_id")
        if raw_id:
            try:
                document_ids.append(uuid.UUID(str(raw_id)))
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid document reference."
                ) from exc
        elif item.get("url"):
            urls.append(
                {
                    "name": str(item.get("name") or "source-link")[:255],
                    "url": str(item["url"])[:1000],
                    "kind": "url",
                }
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Upload the selected document before sending the research request.",
            )

    from app.services.workspace_documents import document_visibility
    unique_ids = list(dict.fromkeys(document_ids))
    documents = (
        db.query(AskDocument)
        .filter(
            AskDocument.organization_id == org_id,
            AskDocument.id.in_(unique_ids),
            AskDocument.status == "ready",
            document_visibility(org_id, user_id),
        )
        .all()
        if unique_ids
        else []
    )
    if len(documents) != len(unique_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="One or more attached documents were not found."
        )
    document_map = {doc.id: doc for doc in documents}
    resolved = [
        {
            "document_id": str(doc_id),
            "name": document_map[doc_id].original_filename,
            "kind": "document",
        }
        for doc_id in unique_ids
    ]
    return [*urls, *resolved], unique_ids


# ---------------------------------------------------------------------------
# Conversations & Messages
# ---------------------------------------------------------------------------


async def _index_private_ask_document(
    db: Session,
    *,
    request: Request,
    auth: AuthContext,
    filename: str,
    content_type: str,
    data: bytes,
    source_kind: str = "upload",
) -> AskDocumentOut:
    """Validate, extract, embed, and store a private tenant ASK document."""
    settings = get_settings()
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Document exceeds the upload size limit."
        )

    try:
        validated = validate_upload(
            filename=filename,
            content_type=content_type,
            data=data,
            policy=AllowedUploadPolicy(
                max_bytes=settings.MAX_UPLOAD_BYTES,
    allowed_extensions=frozenset({".pdf", ".docx", ".csv", ".xlsx", ".txt", ".png", ".jpg", ".jpeg", ".webp"}),
            ),
        )
        if validated.content_type.startswith("image/"):
            if len(data) > 5 * 1024 * 1024:
                raise HTTPException(413, "Images must be 5 MB or smaller.")
            chunks, vectors = [], None
        else:
            extracted_pages = extract_document(validated.safe_filename, validated.content_type, data)
            chunks = chunk_extracted_pages(extracted_pages)
            vectors = embed_texts([chunk["content"] for chunk in chunks]) if private_embeddings_allowed() else None
    except UploadValidationError as exc:
        code = (
            status.HTTP_413_CONTENT_TOO_LARGE
            if exc.code in {"file_too_large", "oversize_upload"}
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    guard_storage(db, auth.org_id, len(data))
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).first()
    if quota and quota.storage_bytes_used + len(data) > quota.storage_bytes_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Organization private storage quota exceeded.",
        )

    security_runtime = getattr(request.app.state, "security_runtime", None)
    if security_runtime is not None:
        security_runtime.quotas.consume(str(auth.org_id), "uploads", 1)
        security_runtime.quotas.consume(str(auth.org_id), "storage_bytes", len(data))

    stored = None
    try:
        stored = await save_private_upload_async(
            get_storage(),
            org_id=auth.org_id,
            purpose="ask_document",
            filename=validated.safe_filename,
            content_type=validated.content_type,
            data=data,
            max_bytes=settings.MAX_UPLOAD_BYTES,
        )
        stored_file = StoredFile(
            organization_id=auth.org_id,
            uploaded_by_user_id=auth.user_id,
            purpose="ask_document",
            original_filename=stored.safe_filename,
            content_type=stored.content_type,
            size_bytes=stored.size_bytes,
            sha256_hex=stored.sha256_hex,
            storage_key=stored.storage_key,
            quarantine_status=stored.quarantine_status,
            is_private=True,
        )
        db.add(stored_file)
        db.flush()
        document = AskDocument(
            organization_id=auth.org_id,
            uploaded_by_user_id=auth.user_id,
            stored_file_id=stored_file.id,
            original_filename=stored.safe_filename,
            content_type=stored.content_type,
            size_bytes=stored.size_bytes,
            embedding_model=embedding_fingerprint() if vectors is not None else None,
        )
        db.add(document)
        db.flush()
        add_usage(db, auth.org_id, "document", "document:" + str(document.id))
        db.add_all(
            [
                AskDocumentChunk(
                    organization_id=auth.org_id,
                    document_id=document.id,
                    chunk_index=index,
                    page_number=chunk["page_number"],
                    location=chunk["location"],
                    content=chunk["content"],
                    embedding=vectors[index] if vectors is not None else None,
                )
                for index, chunk in enumerate(chunks)
            ]
        )
        if quota:
            quota.storage_bytes_used += stored.size_bytes
        record_audit_log(
            db,
            action="ask.document_uploaded",
            resource_type="ask_document",
            resource_id=str(document.id),
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            request=request,
            metadata={
                "size_bytes": stored.size_bytes,
                "chunk_count": len(chunks),
                "content_type": stored.content_type,
                "source_kind": source_kind,
            },
        )
        db.commit()
        db.refresh(document)
        return AskDocumentOut.model_validate(document).model_copy(update={"can_manage": True})
    except Exception:
        db.rollback()
        if stored is not None:
            try:
                await delete_private_object_async(get_storage(), stored.storage_key)
            except Exception:
                logger.exception("Could not clean up an ASK upload after indexing failed")
        raise


class DriveImportBody(BaseModel):
    file_id: str = Field(min_length=2, max_length=200)


@router.get("/drive/files")
def list_google_drive_files(
    q: str = Query(default="", max_length=160),
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """List readable Google Drive files for the tenant's enabled google-workspace-optional integration."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return {"files": list_drive_files(db, org_id=auth.org_id, query=q, limit=limit)}


@router.post("/drive/import", response_model=AskDocumentOut, status_code=status.HTTP_201_CREATED)
async def import_google_drive_document(
    payload: DriveImportBody,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskDocumentOut:
    """Download/export a Google Drive document or spreadsheet and index it into ASK."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    settings = get_settings()
    filename, content_type, data = download_drive_file_for_ask(
        db,
        org_id=auth.org_id,
        file_id=payload.file_id,
        max_bytes=settings.MAX_UPLOAD_BYTES,
    )
    return await _index_private_ask_document(
        db,
        request=request,
        auth=auth,
        filename=filename,
        content_type=content_type,
        data=data,
        source_kind="google_drive",
    )


@router.get("/documents", response_model=list[AskDocumentOut])
def list_ask_documents(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[AskDocumentOut]:
    """List private ASK documents indexed for the caller's organization."""
    from app.services.workspace_documents import document_visibility
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(AskDocument)
        .filter(AskDocument.organization_id == auth.org_id, document_visibility(auth.org_id, auth.user_id))
        .order_by(desc(AskDocument.created_at))
        .limit(100)
        .all()
    )
    return [AskDocumentOut.model_validate(r).model_copy(update={
        "can_manage": r.uploaded_by_user_id == auth.user_id or auth.role == "admin"
    }) for r in rows]


class DocumentLocaleMetadata(BaseModel):
    locale: str = Field(pattern="^(en|hi|ar|fr|es|pt)$")
    title: str = Field(default="", max_length=200)
    language_hint: str | None = Field(default=None, pattern="^(en|hi|ar|fr|es|pt)$")


@router.patch("/documents/{document_id}/locale", response_model=AskDocumentOut)
def update_document_locale(document_id: uuid.UUID, payload: DocumentLocaleMetadata,
                           auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    doc = db.query(AskDocument).filter(AskDocument.id == document_id,
        AskDocument.organization_id == auth.org_id).with_for_update().first()
    if not doc or (doc.uploaded_by_user_id != auth.user_id and auth.role != "admin"):
        raise HTTPException(404, "ASK document not found.")
    from app.models.document_intelligence import IntelligenceDocument

    private_owner = db.query(IntelligenceDocument.owner_id).filter_by(
        organization_id=auth.org_id, ask_document_id=doc.id
    ).first()
    if private_owner and private_owner[0] != auth.user_id:
        raise HTTPException(404, "ASK document not found.")
    titles = dict(doc.localized_titles or {})
    if payload.title.strip():
        titles[payload.locale] = payload.title.strip()
    else:
        titles.pop(payload.locale, None)
    doc.localized_titles = titles
    doc.language_hint = payload.language_hint
    db.commit()
    return AskDocumentOut.model_validate(doc).model_copy(update={"can_manage": True})


@router.post("/documents", response_model=AskDocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_ask_document(
    request: Request,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskDocumentOut:
    """Upload, validate, extract, and index a private ASK document for the caller's organization."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    settings = get_settings()
    data = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    return await _index_private_ask_document(
        db,
        request=request,
        auth=auth,
        filename=file.filename or "document.txt",
        content_type=file.content_type or "application/octet-stream",
        data=data,
        source_kind="upload",
    )


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    q: str = Query(default="", max_length=100),
    limit: Optional[int] = Query(default=None, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[ConversationOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(AskConversation).filter(AskConversation.organization_id == auth.org_id,
                                             AskConversation.user_id == auth.user_id)
    if q.strip():
        matching_message = select(AskMessage.id).where(
            AskMessage.conversation_id == AskConversation.id,
            AskMessage.organization_id == auth.org_id,
            AskMessage.content.icontains(q.strip(), autoescape=True),
        ).correlate(AskConversation).exists()
        query = query.filter(or_(AskConversation.title.icontains(q.strip(), autoescape=True), matching_message))
    query = query.order_by(desc(AskConversation.updated_at), desc(AskConversation.id))
    if limit is not None:
        query = query.offset(offset).limit(limit)
    rows = query.all()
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


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationRename,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ConversationOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id or conv.user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    conv.title = payload.title.strip()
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
    if not conv or conv.organization_id != auth.org_id or conv.user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(conv)
    db.commit()


@router.get("/conversations/{conversation_id}/messages", response_model=list[AskMessageOut])
def list_conversation_messages(
    conversation_id: uuid.UUID,
    limit: Optional[int] = Query(default=None, ge=1, le=100),
    before: Optional[uuid.UUID] = Query(default=None),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[AskMessageOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id or conv.user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    query = db.query(AskMessage).filter(
        AskMessage.conversation_id == conversation_id,
        AskMessage.organization_id == auth.org_id,
    )
    if before:
        anchor = query.filter(AskMessage.id == before).first()
        if not anchor:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message cursor not found.")
        query = query.filter(tuple_(AskMessage.created_at, AskMessage.id) < (anchor.created_at, anchor.id))
    if limit is not None or before:
        msgs = query.order_by(desc(AskMessage.created_at), desc(AskMessage.id)).limit(limit or 50).all()
        msgs.reverse()
    else:
        # Preserve the original unpaginated API for existing clients.
        msgs = query.order_by(asc(AskMessage.created_at), asc(AskMessage.id)).all()
    job_ids = {m.job_id for m in msgs if m.role == "assistant" and m.job_id}
    providers = dict(db.query(ResearchJob.id, ResearchJob.provider_used).filter(
        ResearchJob.id.in_(job_ids), ResearchJob.organization_id == auth.org_id,
        ResearchJob.requested_by_user_id == auth.user_id,
        ResearchJob.conversation_id == conversation_id,
    ).all()) if job_ids else {}
    return [AskMessageOut.model_validate(m).model_copy(update={
        "provider_used": providers.get(m.job_id) if m.role == "assistant" and m.job_id is not None else None,
    }) for m in msgs]


def _validate_model_selection(db: Session, org_id: uuid.UUID, extra: dict) -> None:
    try:
        validate_request_selection(db, org_id, extra)
    except ProviderError as exc:
        raise HTTPException(status_code=422, detail=f"AI model selection: {exc}") from exc


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def send_conversation_message(
    conversation_id: uuid.UUID,
    payload: AskMessageCreate,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    conv = db.get(AskConversation, conversation_id)
    if not conv or conv.organization_id != auth.org_id or conv.user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    _validate_model_selection(db, auth.org_id, payload.extra_params)
    if payload.extra_params.get("bi_filters") is not None:
        from pydantic import ValidationError

        from app.services.business_intelligence import Filters, access
        access(auth.membership)
        try:
            Filters.model_validate(payload.extra_params["bi_filters"])
        except ValidationError:
            raise HTTPException(422, "Invalid business intelligence filters.") from None

    if idempotency_key:
        _lock_ask_idempotency(db, auth.org_id, idempotency_key)
        existing = (
            db.query(ResearchJob)
            .filter(
                ResearchJob.organization_id == auth.org_id,
                ResearchJob.idempotency_key == idempotency_key,
                ResearchJob.conversation_id == conv.id,
            )
            .first()
        )
        if existing:
            message = (
                db.query(AskMessage)
                .filter(AskMessage.job_id == existing.id, AskMessage.role == "user")
                .first()
            )
            if message:
                return {
                    "message": AskMessageOut.model_validate(message).model_dump(mode="json"),
                    "job": AskJobOut.model_validate(existing).model_dump(mode="json"),
                }

    attachments = payload.attachments
    document_followup = re.search(
        r"\b(it|its|this document|that document|the document|the report|the file|that report)\b"
        r"|^\s*(?:what (?:is|are|was|were)|which is) the "
        r"(?:delivery term|incoterm|quantity|destination|origin|unit price|payment terms)\s*(?:\?\s*)?$",
        payload.content, re.IGNORECASE,
    )
    if not attachments and document_followup:
        previous = (db.query(AskMessage).filter(AskMessage.conversation_id == conv.id,
                    AskMessage.organization_id == auth.org_id, AskMessage.role == "user")
                    .order_by(desc(AskMessage.created_at), desc(AskMessage.id)).first())
        if previous:
            previous_ids = [item.get("document_id") for item in (previous.attachments_json or [])
                            if isinstance(item, dict) and item.get("document_id")]
            available = {str(row.id) for row in db.query(AskDocument.id).filter(
                AskDocument.organization_id == auth.org_id,
                AskDocument.id.in_([uuid.UUID(value) for value in previous_ids]),
                AskDocument.status == "ready").all()} if previous_ids else set()
            attachments = [item for item in (previous.attachments_json or [])
                           if isinstance(item, dict) and item.get("document_id") in available]
    normalized_attachments, document_ids = _validate_ask_attachments(
        db, attachments=attachments, org_id=auth.org_id, user_id=auth.user_id
    )
    if document_ids and db.query(AskDocument.id).filter(
        AskDocument.organization_id == auth.org_id, AskDocument.id.in_(document_ids),
        AskDocument.content_type.in_(["image/png", "image/jpeg", "image/webp"])
    ).first():
        try:
            require_vision(db, auth.org_id, payload.extra_params)
        except ProviderError as exc:
            raise HTTPException(422, f"Image attachment: {exc}") from exc

    user_msg = AskMessage(
        conversation_id=conv.id,
        organization_id=auth.org_id,
        role="user",
        content=payload.content.strip(),
        attachments_json=normalized_attachments,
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
            "browser_profile_id": str(payload.browser_profile_id) if payload.browser_profile_id else None,
            "agent_template": payload.agent_template,
            "reasoning_effort": payload.reasoning_effort,
            "extra_params": payload.extra_params,
            "document_ids": [str(document_id) for document_id in document_ids],
            "dispatch_mode": "worker_cron",
        },
        budget_json=payload.budget or {"max_records": payload.max_records or 10},
        status="queued",
        idempotency_key=idempotency_key,
    )
    db.add(job)
    db.flush()
    reserve_research(db, auth.org_id, "research:" + str(job.id))
    user_msg.job_id = job.id

    record_audit_log(
        db,
        action="ask.message_job_queued",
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
        .filter(ResearchJob.organization_id == auth.org_id, ResearchJob.requested_by_user_id == auth.user_id)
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
    if (idempotency_key and idempotency_key.startswith("monitor:")) or any(
        key in payload.input_params for key in ("monitor_rule_id", "monitor_dataset_id", "quota_reserved")
    ):
        raise HTTPException(status_code=422, detail="Reserved scheduler parameters are not accepted.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    _validate_model_selection(db, auth.org_id, payload.input_params.get("extra_params") or {})
    if payload.input_params.get("requirement_filters") is not None:
        try:
            RequirementFilters.model_validate(payload.input_params["requirement_filters"])
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid buying requirement filters.") from exc

    if payload.conversation_id:
        conv = db.get(AskConversation, payload.conversation_id)
        if not conv or conv.organization_id != auth.org_id or conv.user_id != auth.user_id:
            raise HTTPException(status_code=404, detail="Conversation not found.")

    if idempotency_key:
        _lock_ask_idempotency(db, auth.org_id, idempotency_key)
        existing = (
            db.query(ResearchJob)
            .filter(
                ResearchJob.organization_id == auth.org_id,
                ResearchJob.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing:
            if existing.requested_by_user_id != auth.user_id:
                raise HTTPException(status_code=409, detail="Idempotency key already in use.")
            return AskJobOut.model_validate(existing)

    job = ResearchJob(
        organization_id=auth.org_id,
        requested_by_user_id=auth.user_id,
        conversation_id=payload.conversation_id,
        job_type=f"ask_{payload.mode}",
        mode=payload.mode,
        depth=payload.depth,
        query_params={
            "goal": payload.goal.strip(),
            **({"agent_template": payload.agent_template} if payload.agent_template else {}),
            **({"reasoning_effort": payload.reasoning_effort} if payload.reasoning_effort else {}),
            **payload.input_params,
            "dispatch_mode": "worker_cron",
        },
        budget_json=payload.budget,
        idempotency_key=idempotency_key,
        status="queued",
    )
    db.add(job)
    db.flush()
    reserve_research(db, auth.org_id, "research:" + str(job.id))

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
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    poll_tinyfish_research_job(db, job=job)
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
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    poll_tinyfish_research_job(db, job=job)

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
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    poll_tinyfish_research_job(db, job=job)
    # Polling can commit. Reacquire the job lock and refresh its state before
    # changing it or allocating an event sequence.
    job = (
        db.query(ResearchJob)
        .filter(ResearchJob.id == job_id, ResearchJob.organization_id == auth.org_id,
                ResearchJob.requested_by_user_id == auth.user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    job.cancel_requested = True
    if job.status in {"queued", "running"}:
        tinyfish = (job.query_params or {}).get("tinyfish_research") or {}
        if tinyfish.get("research_run_id"):
            try:
                TinyFishClient().cancel_research_run(str(tinyfish["research_run_id"]))
            except Exception as exc:
                logger.warning("TinyFish research cancellation failed for job %s: %s", job.id, exc)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="TinyFish could not confirm cancellation; the job remains active.",
                ) from exc
        try:
            apply_state_transition(
                db,
                job,
                "status",
                "cancelled",
                workflow="ask_job",
                actor_role=auth.role,
                resource_type="research_job",
                resource_id=job.id,
                actor_user_id=auth.user_id,
                actor_org_id=auth.org_id,
                metadata={"trigger": "user_cancel"},
            )
        except TransitionViolation as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        job.completed_at = datetime.now(timezone.utc)
        from app.services.monitor_scheduler import finish_research_monitor
        finish_research_monitor(db, job)
        task = (
            db.query(ResearchTask)
            .filter(ResearchTask.job_id == job.id, ResearchTask.tool_name == "tinyfish_research")
            .first()
        )
        if task and task.status == "running":
            task.status = "cancelled"
            task.completed_at = job.completed_at
        if tinyfish.get("research_run_id"):
            latest_seq = db.query(func.max(AgentEvent.seq)).filter(AgentEvent.job_id == job.id).scalar()
            seq = (latest_seq or 0) + 1
            db.add(
                AgentEvent(
                    job_id=job.id,
                    organization_id=job.organization_id,
                    seq=seq,
                    event_type="cancelled",
                    payload_json={"tool": "tinyfish_research", "status": "CANCELLED"},
                )
            )
    db.commit()
    return AskJobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=AskJobOut)
def retry_ask_job(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> AskJobOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = (
        db.query(ResearchJob)
        .filter(ResearchJob.id == job_id, ResearchJob.organization_id == auth.org_id,
                ResearchJob.requested_by_user_id == auth.user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    if job.status not in {"failed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only failed or cancelled jobs can be retried."
        )
    reserve_research(db, auth.org_id, "research:" + str(job.id))
    params = dict(job.query_params or {})
    if job.idempotency_key and job.idempotency_key.startswith("monitor:"):
        rule = db.query(MonitorRule).filter_by(id=uuid.UUID(params["monitor_rule_id"]),
            organization_id=auth.org_id, user_id=auth.user_id).with_for_update().first()
        if not rule or rule.status != "active":
            raise HTTPException(status_code=409, detail="Resume the monitor before retrying its research.")
        other = db.query(ResearchJob.id).filter(ResearchJob.organization_id == auth.org_id,
            ResearchJob.id != job.id, ResearchJob.query_params["monitor_rule_id"].as_string() == str(rule.id),
            ResearchJob.status.in_(["queued", "running"])).first()
        if other:
            raise HTTPException(status_code=409, detail="Another research run is already active.")
        dataset = db.query(DatasetDefinition).filter_by(id=uuid.UUID(params["monitor_dataset_id"]),
            organization_id=auth.org_id, user_id=auth.user_id).with_for_update().first()
        if not dataset:
            raise HTTPException(status_code=409, detail="Monitor dataset is unavailable.")
        if dataset.status != "running":
            apply_state_transition(db, dataset, "status", "running", workflow="dataset", actor_role=auth.role,
                resource_type="dataset", resource_id=dataset.id, actor_user_id=auth.user_id,
                actor_org_id=auth.org_id, metadata={"trigger": "monitor_retry"})
    job.cancel_requested = False
    try:
        apply_state_transition(
            db,
            job,
            "status",
            "queued",
            workflow="ask_job",
            actor_role=auth.role,
            resource_type="research_job",
            resource_id=job.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            metadata={"trigger": "user_retry"},
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    job.error_message = None
    job.completed_at = None
    job.result_summary = None
    job.execution_attempts = 0
    job.lease_token = None
    job.lease_expires_at = None
    job.next_attempt_at = None
    params = dict(job.query_params or {})
    params["dispatch_mode"] = "worker_cron"
    if job.provider_used == "tinyfish_research":
        params.pop("tinyfish_research", None)
    job.query_params = params
    db.commit()
    return AskJobOut.model_validate(job)


def _current_lead_activity(company: DiscoveredCompany, evidence: list[EvidenceObservation]) -> str:
    """Recheck saved active notices when a result is reopened."""
    if company.buyer_activity_status != "active":
        return company.buyer_activity_status
    for item in evidence:
        if item.discovered_company_id != company.id or item.field_name != "buyer_requirement":
            continue
        try:
            notice = json.loads(item.field_value or "")
        except (ValueError, TypeError):
            continue
        if isinstance(notice, dict) and current_requirement_status(notice) == "active":
            return "active"
    return "potential"


def _lead_score_details(score: LeadScore, activity: str) -> dict:
    details = score.weights_json or {}
    reasons = list(details.get("match_reasons", []))
    warnings = list(details.get("match_warnings", []))
    if activity != "active" and any("open original purchasing notice" in r for r in reasons):
        reasons = [r for r in reasons if "open original purchasing notice" not in r]
        warnings.append("The saved purchasing notice needs a fresh check; rerun research to update the ranking.")
    return {
        "identity_score": float(score.identity_score),
        "product_relevance_score": float(score.product_relevance_score),
        "contact_availability_score": float(score.contact_availability_score),
        "activity_score": float(score.activity_score),
        "freshness_score": float(score.freshness_score),
        "overall_score": float(score.overall_score),
        "explanation": " ".join([*reasons, *warnings]) if reasons or warnings else score.explanation,
        "country_score": details.get("country_score", 0),
        "trade_lane_score": details.get("trade_lane_score", 0),
        "match_reasons": reasons,
        "match_warnings": warnings,
    }


@router.get("/jobs/{job_id}/results")
def get_ask_job_results(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    poll_tinyfish_research_job(db, job=job)

    companies = db.query(DiscoveredCompany).filter(DiscoveredCompany.job_id == job_id).all()
    comp_ids = [c.id for c in companies]
    evidences = db.query(EvidenceObservation).filter(EvidenceObservation.job_id == job_id).all()
    contacts = (
        db.query(ContactObservation).filter(ContactObservation.discovered_company_id.in_(comp_ids)).all()
        if comp_ids
        else []
    )
    checks = (
        db.query(RegistryCheck).filter(RegistryCheck.discovered_company_id.in_(comp_ids)).all()
        if comp_ids
        else []
    )
    scores = (
        db.query(LeadScore).filter(LeadScore.discovered_company_id.in_(comp_ids)).all() if comp_ids else []
    )

    score_map = {s.discovered_company_id: s for s in scores}
    activity_map = {c.id: _current_lead_activity(c, evidences) for c in companies}
    companies.sort(key=lambda c: (
        (score_map[c.id].weights_json or {}).get("rank", 10**9) if c.id in score_map else 10**9,
        -float(score_map[c.id].overall_score) if c.id in score_map else 0,
        str(c.id),
    ))
    summary = dict(job.result_summary or {})
    fetch_parent_job_id = None
    extra = (job.query_params or {}).get("extra_params") or {}
    if extra.get("public_fetch_only") is True and extra.get("web_consent") is True:
        try:
            parent_id = uuid.UUID(str(extra.get("fetch_parent_job_id")))
            parent = db.get(ResearchJob, parent_id)
            if (parent and parent.id != job.id and parent.organization_id == auth.org_id
                    and parent.requested_by_user_id == auth.user_id
                    and parent.conversation_id == job.conversation_id):
                fetch_parent_job_id = str(parent.id)
        except (ValueError, TypeError):
            pass
    document_citations = list(summary.get("document_citations") or [])
    if not document_citations and job.conversation_id is not None:
        msg = (
            db.query(AskMessage)
            .filter(AskMessage.job_id == job_id, AskMessage.role == "assistant")
            .first()
        )
        if msg and msg.citations_json:
            document_citations = [
                cit for cit in msg.citations_json if isinstance(cit, dict) and cit.get("source_type") == "uploaded_document"
            ]

    return {
        "job": AskJobOut.model_validate(job).model_dump(mode="json"),
        "fetch_parent_job_id": fetch_parent_job_id,
        "agent_template": summary.get("agent_template") or (job.query_params or {}).get("agent_template"),
        "reasoning_effort": summary.get("reasoning_effort") or (job.query_params or {}).get("reasoning_effort"),
        "sub_questions": summary.get("sub_questions", []),
        "citation_audit": summary.get("citation_audit"),
        "answer_quality": summary.get("answer_quality"),
        "mcp_executions": summary.get("mcp_executions", []),
        "contract_tracker": summary.get("contract_tracker"),
        "support_escalation": summary.get("support_escalation"),
        "document_citations": document_citations,
        "answer_markdown": summary.get("answer_markdown", ""),
        "plan_steps": summary.get("plan_steps", []),
        "search_requirements": summary.get("search_requirements", {}),
        "public_price_rows": summary.get("public_price_rows", []),
        "search_results": summary.get("search_results", []),
        "fetch_results": summary.get("fetch_results", []),
        "buying_requirements": [{**r, "status": current_requirement_status(r)}
                                for r in summary.get("buying_requirements", []) if isinstance(r, dict)],
        "citations": summary.get("citations", []),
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
                "buyer_activity_status": activity_map[c.id],
                "categories_json": c.categories_json,
                "hs_codes_json": c.hs_codes_json,
                "verification_state": c.verification_state,
                "approval_status": c.approval_status,
                "has_direct_public_contact": bool(direct_public_contacts(
                    c.website, c.legal_name, c.country_code,
                    [ct for ct in contacts if ct.discovered_company_id == c.id],
                    [e for e in evidences if e.discovered_company_id == c.id],
                )),
                "evidence": [
                    {"field_name": e.field_name, "field_value": e.field_value, "source_url": e.source_url,
                     "source_type": e.source_type, "provider_name": e.provider_name, "excerpt": e.excerpt,
                     "record_period": e.record_period,
                     "verification_status": e.verification_status, "is_conflicting": e.is_conflicting,
                     "freshness": evidence_freshness(e.retrieved_at, e.is_conflicting),
                     "retrieved_at": e.retrieved_at.isoformat()}
                    for e in evidences if e.discovered_company_id == c.id
                ],
                "contacts": [
                    {
                        "id": str(ct.id),
                        "contact_type": ct.contact_type,
                        "normalized_value": ct.normalized_value,
                        "label": ct.label,
                        "syntax_valid": ct.syntax_valid,
                        "mx_checked": ct.mx_checked,
                        "domain_matches_website": ct.domain_matches_website,
                        "is_published_official": ct.is_published_official,
                        "source_url": ct.source_url,
                        "opt_out_status": ct.opt_out_status,
                        "retrieved_at": ct.retrieved_at.isoformat(),
                        "notes": ct.notes,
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
                        "checked_at": rc.checked_at.isoformat(),
                    }
                    for rc in checks
                    if rc.discovered_company_id == c.id
                ],
                "lead_score": _lead_score_details(score_map[c.id], activity_map[c.id]) if c.id in score_map else None,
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
                "freshness": evidence_freshness(e.retrieved_at, e.is_conflicting),
                "retrieved_at": e.retrieved_at.isoformat(),
            }
            for e in evidences
        ],
        "outreach_draft_preview": summary.get("outreach_draft_preview"),
        "limitations": summary.get("limitations", []),
    }


@router.get("/jobs/{job_id}/report.pdf")
def download_ask_report_pdf(
    job_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    """Download the completed ASK run as an evidence-preserving PDF."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    if job.status not in {"completed", "partial"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Research report is not ready while ASK job is '{job.status}'.",
        )
    companies = db.query(DiscoveredCompany).filter(DiscoveredCompany.job_id == job_id).all()
    company_ids = [company.id for company in companies]
    contacts = (
        db.query(ContactObservation).filter(ContactObservation.discovered_company_id.in_(company_ids)).all()
        if company_ids
        else []
    )
    checks = (
        db.query(RegistryCheck).filter(RegistryCheck.discovered_company_id.in_(company_ids)).all()
        if company_ids
        else []
    )
    evidences = (
        db.query(EvidenceObservation)
        .filter(EvidenceObservation.job_id == job_id, EvidenceObservation.organization_id == auth.org_id)
        .order_by(EvidenceObservation.retrieved_at, EvidenceObservation.id)
        .all()
    )
    data = build_ask_report_pdf(
        goal=str((job.query_params or {}).get("goal") or "Agricultural trade research"),
        result_summary=dict(job.result_summary or {}),
        companies=companies,
        contacts=contacts,
        checks=checks,
        evidences=evidences,
    )
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ask-report-{str(job_id)[:8]}.pdf"'},
    )


@router.get("/documents/{document_id}/chunks")
def list_ask_document_chunks(
    document_id: uuid.UUID,
    page_number: Optional[int] = Query(default=None, ge=1),
    chunk_index: Optional[int] = Query(default=None, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """List tenant-scoped extracted chunks for clickable page/location citation inspection."""
    from app.services.workspace_documents import document_visibility
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    doc = (
        db.query(AskDocument)
        .filter(AskDocument.id == document_id, AskDocument.organization_id == auth.org_id,
                document_visibility(auth.org_id, auth.user_id))
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK document not found.")
    query = db.query(AskDocumentChunk).filter(
        AskDocumentChunk.organization_id == auth.org_id,
        AskDocumentChunk.document_id == document_id,
    )
    if page_number is not None:
        query = query.filter(AskDocumentChunk.page_number == page_number)
    if chunk_index is not None:
        query = query.filter(AskDocumentChunk.chunk_index == chunk_index)
    chunks = query.order_by(asc(AskDocumentChunk.chunk_index)).limit(100).all()
    return {
        "document": AskDocumentOut.model_validate(doc).model_dump(mode="json"),
        "chunks": [
            {
                "id": str(c.id),
                "chunk_index": c.chunk_index,
                "page_number": c.page_number,
                "location": c.location,
                "content": c.content,
            }
            for c in chunks
        ],
    }


@router.get("/documents/{document_id}/download")
async def download_ask_document(
    document_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    """Download the original uploaded private ASK document for the owning tenant."""
    from app.services.workspace_documents import document_visibility
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    doc = (
        db.query(AskDocument)
        .filter(AskDocument.id == document_id, AskDocument.organization_id == auth.org_id,
                document_visibility(auth.org_id, auth.user_id))
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK document not found.")
    stored_file = (
        db.query(StoredFile)
        .filter(StoredFile.id == doc.stored_file_id, StoredFile.organization_id == auth.org_id)
        .first()
    )
    if not stored_file:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored document file not found.")
    data = await read_private_bytes_async(get_storage(), stored_file.storage_key)
    return Response(
        content=data,
        media_type=doc.content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{doc.original_filename}"'},
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ask_document(document_id: uuid.UUID, request: Request,
                              auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    """Remove an uploaded document and its searchable chunks from the owning organization."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    doc = db.query(AskDocument).filter(AskDocument.id == document_id,
                                       AskDocument.organization_id == auth.org_id).with_for_update().first()
    if not doc or (doc.uploaded_by_user_id != auth.user_id and auth.role != "admin"):
        raise HTTPException(status_code=404, detail="ASK document not found.")
    from app.models.document_intelligence import IntelligenceDocument
    private_owner = db.query(IntelligenceDocument.owner_id).filter_by(
        organization_id=auth.org_id, ask_document_id=doc.id
    ).first()
    if private_owner and private_owner[0] != auth.user_id:
        raise HTTPException(status_code=404, detail="ASK document not found.")
    stored = db.query(StoredFile).filter(StoredFile.id == doc.stored_file_id,
                                         StoredFile.organization_id == auth.org_id,
                                         StoredFile.purpose == "ask_document").first()
    if not stored:
        raise HTTPException(status_code=404, detail="Stored document file not found.")
    try:
        await delete_private_object_async(get_storage(), stored.storage_key)
    except Exception as exc:
        logger.warning("ASK document storage deletion failed")
        raise HTTPException(status_code=503, detail="Document storage is unavailable. Please retry.") from exc
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).with_for_update().first()
    if quota:
        quota.storage_bytes_used = max(0, quota.storage_bytes_used - stored.size_bytes)
    record_audit_log(db, action="ask.document_deleted", resource_type="ask_document", resource_id=str(doc.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.delete(stored)  # The document and chunks cascade in PostgreSQL.
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/documents/{document_id}/reindex", response_model=AskDocumentOut)
def reindex_ask_document(document_id: uuid.UUID, request: Request,
                         auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    doc = db.query(AskDocument).filter(AskDocument.id == document_id,
                                       AskDocument.organization_id == auth.org_id).with_for_update().first()
    if not doc or (doc.uploaded_by_user_id != auth.user_id and auth.role != "admin"):
        raise HTTPException(status_code=404, detail="ASK document not found.")
    from app.models.document_intelligence import IntelligenceDocument
    from app.services.document_intelligence import local_embeddings_allowed
    intelligence_document = db.query(IntelligenceDocument.owner_id).filter_by(
        organization_id=auth.org_id, ask_document_id=doc.id
    ).first()
    if intelligence_document and intelligence_document[0] != auth.user_id:
        raise HTTPException(status_code=404, detail="ASK document not found.")
    if not private_embeddings_allowed() or (intelligence_document and not local_embeddings_allowed()):
        raise HTTPException(status_code=403, detail="This document requires a local embedding provider.")
    chunks = db.query(AskDocumentChunk).filter(AskDocumentChunk.document_id == doc.id,
        AskDocumentChunk.organization_id == auth.org_id).order_by(AskDocumentChunk.chunk_index).all()
    try:
        vectors = embed_texts([chunk.content for chunk in chunks])
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not vectors or not embedding_fingerprint():
        raise HTTPException(status_code=409, detail="Semantic indexing is disabled or the document has no chunks.")
    for chunk, vector in zip(chunks, vectors, strict=True):
        chunk.embedding = vector
    doc.embedding_model = embedding_fingerprint()
    record_audit_log(db, action="ask.document_reindexed", resource_type="ask_document", resource_id=str(doc.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    db.refresh(doc)
    return AskDocumentOut.model_validate(doc).model_copy(update={"can_manage": True})


@router.get("/contracts")
def list_contract_tracker_runs(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    """List tenant Contract Tracker runs with extracted dates, obligations, and Asana drafts."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(ResearchJob)
        .filter(ResearchJob.organization_id == auth.org_id, ResearchJob.requested_by_user_id == auth.user_id)
        .order_by(desc(ResearchJob.created_at))
        .limit(60)
        .all()
    )
    items: list[dict] = []
    for job in rows:
        summary = dict(job.result_summary or {})
        tracker = summary.get("contract_tracker")
        if not isinstance(tracker, dict):
            continue
        items.append(
            {
                "job_id": str(job.id),
                "goal": (job.query_params or {}).get("goal", ""),
                "status": job.status,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "contract_tracker": tracker,
            }
        )
    return items[:25]


@router.post("/contracts/{job_id}/confirm-asana")
def confirm_contract_asana_handoff(
    job_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """Confirm and dispatch pending Asana contract tasks via granted MCP integration."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    summary = dict(job.result_summary or {})
    tracker = dict(summary.get("contract_tracker") or {})
    draft = dict(tracker.get("asana_draft") or {})
    if not draft:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No Asana contract draft on this job.")
    res = execute_tenant_mcp_step(
        db,
        org_id=auth.org_id,
        server="asana",
        action="write_or_draft",
        payload=draft,
        approval_confirmed=True,
    )
    if res.get("executed"):
        draft["status"] = "sent"
        draft["result"] = res
    else:
        draft["status"] = "confirmed_local"
        draft["note"] = res.get("message")
    tracker["asana_draft"] = draft
    summary["contract_tracker"] = tracker
    job.result_summary = summary
    record_audit_log(
        db,
        action="ask.contract_asana_confirmed",
        resource_type="research_job",
        resource_id=str(job.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"executed": bool(res.get("executed"))},
    )
    db.commit()
    return {"contract_tracker": tracker, "mcp_result": res}


@router.get("/support-escalations")
def list_support_escalations(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    """List tenant Support Agent runs (<80% confidence escalations and review statuses)."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(ResearchJob)
        .filter(ResearchJob.organization_id == auth.org_id, ResearchJob.requested_by_user_id == auth.user_id)
        .order_by(desc(ResearchJob.created_at))
        .limit(60)
        .all()
    )
    items: list[dict] = []
    for job in rows:
        summary = dict(job.result_summary or {})
        esc = summary.get("support_escalation")
        if not isinstance(esc, dict):
            continue
        items.append(
            {
                "job_id": str(job.id),
                "goal": (job.query_params or {}).get("goal", ""),
                "status": job.status,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "support_escalation": esc,
            }
        )
    return items[:25]


@router.post("/support-escalations/{job_id}/confirm-slack")
def confirm_support_slack_handoff(
    job_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """Confirm and post a pending Support Agent escalation handoff to Slack via granted MCP."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    summary = dict(job.result_summary or {})
    esc = dict(summary.get("support_escalation") or {})
    draft = dict(esc.get("slack_draft") or {})
    if not draft:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No Slack escalation draft on this job.")
    res = execute_tenant_mcp_step(
        db,
        org_id=auth.org_id,
        server="slack",
        action="write_or_draft",
        payload=draft,
        approval_confirmed=True,
    )
    if res.get("executed"):
        esc["slack_status"] = "sent"
        esc["review_status"] = "handed_off"
        esc["slack_result"] = res
    else:
        esc["slack_status"] = "confirmed_local"
        esc["review_status"] = "handed_off"
        esc["note"] = res.get("message")
    summary["support_escalation"] = esc
    job.result_summary = summary
    record_audit_log(
        db,
        action="ask.support_slack_confirmed",
        resource_type="research_job",
        resource_id=str(job.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"executed": bool(res.get("executed"))},
    )
    db.commit()
    return {"support_escalation": esc, "mcp_result": res}


@router.patch("/support-escalations/{job_id}")
def update_support_escalation_status(
    job_id: uuid.UUID,
    payload: SupportEscalationStatusPatch,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """Update human review status on a Support Agent escalation entry."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.get(ResearchJob, job_id)
    if not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ASK job not found.")
    summary = dict(job.result_summary or {})
    esc = dict(summary.get("support_escalation") or {})
    if not esc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support escalation not found.")
    esc["review_status"] = payload.review_status
    summary["support_escalation"] = esc
    job.result_summary = summary
    db.commit()
    return {"support_escalation": esc}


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
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Consent must be confirmed."
        )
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
    from app.services.browser_sessions import revoke_profile_sessions

    revoke_profile_sessions(db, org_id=auth.org_id, profile_id=profile_id)
    db.delete(prof)
    db.commit()


# ---------------------------------------------------------------------------
# Research shortlist
# ---------------------------------------------------------------------------


@router.post("/companies/{company_id}/shortlist")
def shortlist_research_company(company_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
                               db: Session = Depends(get_rls_db)) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    company = db.query(DiscoveredCompany).filter_by(id=company_id, organization_id=auth.org_id).first()
    job = db.query(ResearchJob).filter_by(id=company.job_id, organization_id=auth.org_id,
                                        requested_by_user_id=auth.user_id).first() if company else None
    if not company or not job:
        raise HTTPException(status_code=404, detail="Research company not found.")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
               {"key": f"agent-shortlist:{auth.org_id}:{auth.user_id}"})
    dataset = (db.query(DatasetDefinition).filter_by(organization_id=auth.org_id, user_id=auth.user_id)
               .filter(DatasetDefinition.filters_json["kind"].as_string() == "agent_shortlist").first())
    if dataset is None:
        fields = ["legal_name", "country_code", "company_type", "categories", "hs_codes", "website",
                  "verification_state", "public_email", "public_phone", "public_whatsapp", "sources"]
        dataset = DatasetDefinition(organization_id=auth.org_id, user_id=auth.user_id, name="Agent research shortlist",
            prompt="User-selected research companies", schema_json=[{"name": f, "type": "string"} for f in fields],
            filters_json={"kind": "agent_shortlist"}, target_count=50, status="completed")
        db.add(dataset)
        db.flush()
    else:
        existing_fields = list(dataset.schema_json or [])
        for name in ("public_email", "public_phone", "public_whatsapp"):
            if not any(field.get("name") == name for field in existing_fields if isinstance(field, dict)):
                existing_fields.append({"name": name, "type": "string"})
        dataset.schema_json = existing_fields
    key = str(company.id)
    existing = db.query(DatasetRow).filter_by(dataset_id=dataset.id, dedupe_key=key).first()
    if not existing:
        evidence = (db.query(EvidenceObservation).filter_by(organization_id=auth.org_id,
                    discovered_company_id=company.id).order_by(EvidenceObservation.retrieved_at.desc()).limit(30).all())
        sources = [{"url": e.source_url, "field": e.field_name, "status": e.verification_status,
                    "retrieved_at": e.retrieved_at.isoformat()} for e in evidence]
        observed_contacts = (db.query(ContactObservation).filter_by(organization_id=auth.org_id,
                    discovered_company_id=company.id).limit(30).all())
        from app.trade_ai.ask.orchestrator import supported_business_contact
        contacts = [
            c for c in observed_contacts if supported_business_contact(c, evidence, company.legal_name)
        ]
        for contact in contacts:
            sources.append({"url": contact.source_url, "field": f"public_{contact.contact_type}",
                            "status": "observed_unverified", "retrieved_at": contact.retrieved_at.isoformat()})
        def contact_values(kind: str) -> str:
            return ", ".join(dict.fromkeys(c.normalized_value for c in contacts
                if c.contact_type == kind and c.opt_out_status != "opted_out"))
        data = {"legal_name": company.legal_name, "country_code": company.country_code,
                "company_type": company.company_type, "categories": ", ".join(company.categories_json or []),
                "hs_codes": ", ".join(company.hs_codes_json or []), "website": company.website,
                "public_email": contact_values("email"), "public_phone": contact_values("phone"),
                "public_whatsapp": contact_values("whatsapp"),
                "verification_state": company.verification_state, "sources": sources}
        db.add(DatasetRow(dataset_id=dataset.id, organization_id=auth.org_id, discovered_company_id=company.id,
                          row_data_json=data, cell_provenance_json={"sources": sources}, dedupe_key=key,
                          approval_status="private"))
    db.commit()
    return {"dataset_id": str(dataset.id), "saved": True}


@router.post("/jobs/{job_id}/requirements/{requirement_id}/shortlist")
def shortlist_buying_requirement(
    job_id: uuid.UUID, requirement_id: str,
    auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    job = db.query(ResearchJob).filter_by(id=job_id, organization_id=auth.org_id,
                                          requested_by_user_id=auth.user_id).first()
    rows = (job.result_summary or {}).get("buying_requirements", []) if job else []
    item = next((r for r in rows if isinstance(r, dict) and r.get("id") == requirement_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Research requirement not found.")
    item = {**item, "status": current_requirement_status(item)}
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
               {"key": f"agent-shortlist:{auth.org_id}:{auth.user_id}"})
    dataset = (db.query(DatasetDefinition).filter_by(organization_id=auth.org_id, user_id=auth.user_id)
               .filter(DatasetDefinition.filters_json["kind"].as_string() == "agent_shortlist").first())
    fields = ["title", "buyer", "commodity", "specifications", "quantity", "unit", "buyer_country",
              "destination_country", "published_at", "closing_date", "status", "source_url", "checked_at"]
    if dataset is None:
        dataset = DatasetDefinition(organization_id=auth.org_id, user_id=auth.user_id,
            name="Agent research shortlist", prompt="User-selected research records",
            schema_json=[{"name": f, "type": "string"} for f in fields],
            filters_json={"kind": "agent_shortlist"}, target_count=50, status="completed")
        db.add(dataset)
        db.flush()
    else:
        schema = list(dataset.schema_json or [])
        names = {f.get("name") for f in schema if isinstance(f, dict)}
        dataset.schema_json = [*schema, *({"name": f, "type": "string"} for f in fields if f not in names)]
    key = "requirement:" + requirement_id
    if not db.query(DatasetRow).filter_by(dataset_id=dataset.id, dedupe_key=key).first():
        data = {f: item.get(f) for f in fields}
        data["sources"] = [{"url": item.get("source_url"), "checked_at": item.get("checked_at")}]
        db.add(DatasetRow(dataset_id=dataset.id, organization_id=auth.org_id, row_data_json=data,
                          cell_provenance_json={"sources": data["sources"]}, dedupe_key=key,
                          approval_status="private"))
    db.commit()
    return {"dataset_id": str(dataset.id), "saved": True}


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


@router.post("/monitors/{rule_id}/run")
def run_monitor_now(
    rule_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict | MonitorRunOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rule = db.query(MonitorRule).filter_by(id=rule_id, organization_id=auth.org_id).with_for_update().first()
    if not rule or rule.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitor rule not found.")
    if rule.target_type == "rfq_watch":
        from app.services.monitor_scheduler import enqueue_research_monitor
        if rule.status != "active":
            raise HTTPException(status_code=409, detail="Resume this monitor before running it.")
        job = enqueue_research_monitor(db, rule)
        db.commit()
        if job is None:
            raise HTTPException(status_code=409, detail="A run is already active or the organization quota is unavailable.")
        return {"status": "queued", "job_id": str(job.id)}
    run = execute_monitor_rule(db, rule, role=auth.role)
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
                fields_schema=d.schema_json,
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
        schema_json=payload.fields_schema,
        filters_json=payload.filters_json,
        target_count=payload.target_count,
        status="draft",
    )
    db.add(ds)
    db.flush()
    try:
        apply_state_transition(
            db,
            ds,
            "status",
            "running",
            workflow="dataset",
            actor_role=auth.role,
            resource_type="dataset",
            resource_id=ds.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            metadata={"trigger": "dataset_create"},
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    rows = populate_dataset_rows(db, dataset=ds, org_id=auth.org_id)
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        prompt=ds.prompt,
        fields_schema=ds.schema_json,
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
        fields_schema=ds.schema_json,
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
    if format == "xlsx":
        require_feature(db, auth.org_id, "xlsx_export")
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
    row = db.query(DatasetRow).filter(DatasetRow.id == row_id, DatasetRow.dataset_id == dataset_id).first()
    if not row or row.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset row not found.")

    # Submitting a row is never a review decision, including for administrators.
    row.approval_status = "pending_review"
    db.commit()
    return {"status": row.approval_status}


class DatasetReviewDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    notes: str = Field(min_length=3, max_length=2000)


@router.post("/datasets/{dataset_id}/rows/{row_id}/review")
def review_dataset_row(dataset_id: uuid.UUID, row_id: uuid.UUID, payload: DatasetReviewDecision,
                       auth: AuthContext = Depends(get_current_auth),
                       db: Session = Depends(get_rls_db)) -> dict[str, str]:
    if auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=403, detail="Authorized reviewer required.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    row = db.query(DatasetRow).filter(DatasetRow.id == row_id, DatasetRow.dataset_id == dataset_id,
                                     DatasetRow.organization_id == auth.org_id).with_for_update().first()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset row not found.")
    if row.approval_status != "pending_review":
        raise HTTPException(status_code=409, detail="Submit the row for review first.")
    provenance = row.cell_provenance_json or {}
    sources = provenance.get("sources")
    entries = list(provenance.values()) + (sources if isinstance(sources, list) else [])
    has_source = any(has_dated_source(e) for e in entries)
    if payload.decision == "approved" and not has_source:
        raise HTTPException(status_code=409, detail="A dated source is required before approval.")
    row.approval_status = "approved_for_marketplace" if payload.decision == "approved" else "rejected"
    db.add(
        ApprovalEvent(
            organization_id=auth.org_id,
            actor_user_id=auth.user_id,
            action_type="dataset_import",
            target_type="dataset_row",
            target_id=str(row.id),
            decision=payload.decision,
            notes=payload.notes,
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
    ai_status = ScopedTradeAIManager().get_status(organization_id=str(auth.org_id))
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
    except Exception:
        logger.warning("Failed to query Ollama provider status", exc_info=True)
        ollama_status = "not_configured"
        ollama_error = "Provider unavailable."

    active_model = (
        settings.OLLAMA_MODEL
        if settings.OLLAMA_MODEL in ollama_models
        else (settings.OLLAMA_MODEL + ":latest" if settings.OLLAMA_MODEL + ":latest" in ollama_models else None)
    )
    if ollama_available and not active_model:
        ollama_status = "model_missing"
        ollama_available = False
    embedding_provider = settings.ASK_EMBEDDING_PROVIDER.strip().lower()
    embedding_status = "disabled"
    if embedding_provider == "ollama":
        probe = OllamaChatClient(base_url=settings.ASK_EMBEDDING_BASE_URL,
                                 default_model=settings.ASK_EMBEDDING_MODEL)
        reachable, installed, _ = probe.list_installed_models()
        names = [str(item.get("name")) for item in installed if isinstance(item, dict)]
        embedding_status = "connected" if reachable and any(
            name == settings.ASK_EMBEDDING_MODEL or name == settings.ASK_EMBEDDING_MODEL + ":latest" for name in names
        ) else ("model_missing" if reachable else "unavailable")
    elif embedding_provider == "openai_compatible":
        embedding_status = "configured_unverified" if settings.ASK_ALLOW_PAID_PROVIDERS else "disabled"
    elif embedding_provider == "native":
        from app.services.ask_embeddings import EmbeddingProviderError
        from app.trade_ai.ask.native_embeddings import configured_embeddings
        try:
            configured_embeddings()
            embedding_status = "connected"
        except EmbeddingProviderError:
            embedding_status = "unavailable"
    searx_status = "connected" if settings.SEARXNG_BASE_URL else "not_configured"
    tinyfish = TinyFishClient()
    pw_status = "connected"
    pw_error: str | None = None
    try:
        import playwright  # noqa: F401
    except ImportError:
        logger.warning("Playwright is not installed for ASK browser tooling", exc_info=True)
        pw_status = "not_installed"
        pw_error = "Playwright is not installed."

    playwright_payload = {
        "available": pw_status == "connected",
        "status": pw_status,
        "error": pw_error,
    }
    searx_payload = {
        "available": searx_status == "connected",
        "configured": bool(settings.SEARXNG_BASE_URL),
    }
    flags_payload = {
        "ASK_PUBLIC_WEB_ENABLED": settings.ASK_PUBLIC_WEB_ENABLED and not settings.STAGING_OFFLINE_PROVIDERS,
        "ASK_OPTIONAL_INTEGRATIONS_ENABLED": integrations_feature_enabled(),
        "ASK_MCP_CLIENT_ENABLED": mcp_client_enabled(),
        "ASK_MCP_SERVER_ENABLED": mcp_server_enabled(),
    }

    return {
        "sourcing_directories": directory_references(),
        "active_provider": ai_status.active_provider,
        "ai": ai_status.model_dump(mode="json"),
        "ollama_available": ollama_available,
        "ollama": {
            "available": ollama_available,
            "active_model": active_model,
            "status": ollama_status,
            "installed_models": ollama_models,
            "error": ollama_error,
        },
        # Compatibility aliases consumed by the existing ASK drawer UI.
        "searxng": searx_payload,
        "playwright": playwright_payload,
        "flags": flags_payload,
        "embeddings": {"provider": embedding_provider, "status": embedding_status,
                       "model": settings.ASK_EMBEDDING_MODEL if embedding_provider != "disabled" else None},
        "local_runtime": {
            "ollama": {
                "status": ollama_status,
                "available": ollama_available,
                "default_model": settings.OLLAMA_MODEL,
                "active_model": active_model,
                "installed_models": ollama_models,
                "error": ollama_error,
            },
            "searxng": {
                "status": searx_status,
                "configured": bool(settings.SEARXNG_BASE_URL),
            },
            "tinyfish": tinyfish.status(),
            "playwright_chromium": playwright_payload,
            "deterministic_fallback": {
                "status": "connected" if ai_status.deterministic_fallback_ready else "disabled",
                "enabled": ai_status.deterministic_fallback_ready,
            },
        },
        "feature_flags": flags_payload,
    }


class TinyFishConnectionTestRequest(BaseModel):
    confirm_external_request: bool = False


@router.post("/providers/tinyfish/test-connection")
def test_tinyfish_connection(
    body: TinyFishConnectionTestRequest,
    request: Request,
    auth: AuthContext = Depends(require_roles("admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    """Explicitly authorized, metered public search. Never sends private content."""
    settings = get_settings()
    if not body.confirm_external_request:
        raise HTTPException(400, "Confirm the external request and potential cost first.")
    if settings.STAGING_OFFLINE_PROVIDERS or not settings.ASK_ALLOW_PAID_PROVIDERS:
        raise HTTPException(403, "External provider requests are disabled by server policy.")
    client = TinyFishClient()
    if not client.configured:
        raise HTTPException(503, "TinyFish is not configured on the server.")
    operation = f"tinyfish-connection-test:{uuid.uuid4()}"
    reserve_research(db, auth.org_id, operation)
    record_audit_log(db, action="ask.tinyfish_connection_test", resource_type="provider",
                     resource_id="tinyfish", actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    try:
        client.search(SearchRequest(query="agricultural trade public information", limit=1))
    except TinyFishProviderError as exc:
        code = {401: "invalid_credentials", 403: "access_denied", 402: "budget_unavailable",
                429: "rate_limited"}.get(exc.status_code or 0, "network_or_provider_error")
        return {"status": "failed", "error_category": code}
    return {"status": "connected", "test_type": "public_search"}
