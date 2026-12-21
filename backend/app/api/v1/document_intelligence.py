"""Owner-private document review, local extraction and explicit record links."""
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.api.v1.verification import _read_upload_with_limit
from app.core.config import get_settings
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models.ask import AskDocument, AskDocumentChunk
from app.models.compliance import OrgQuota, StoredFile
from app.models.document_intelligence import IntelligenceDocument, IntelligenceLink
from app.models.logistics import Shipment
from app.models.marketplace import Company
from app.models.research_report import ResearchReport
from app.models.trade import RFQ, OrderRecord, Quote
from app.security.sanitization import (
    AllowedUploadPolicy,
    UploadValidationError,
    render_safe_csv,
    validate_upload,
)
from app.services.audit import record_audit_log
from app.services.billing import guard_storage
from app.services.document_intelligence import (
    KINDS,
    MAX_ATTEMPTS,
    MAX_BYTES,
    compare_fields,
    local_embeddings_allowed,
)
from app.services.document_intelligence_extract import LABELS, validate_fields
from app.services.storage import (
    delete_private_object_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)
from app.services.workspace_policy import require

router = APIRouter(prefix="/document-intelligence", tags=["document-intelligence"])


def owned(db, auth, doc_id, lock=False):
    query = db.query(IntelligenceDocument).filter_by(id=doc_id, organization_id=auth.org_id, owner_id=auth.user_id)
    row = (query.with_for_update() if lock else query).first()
    if not row:
        raise HTTPException(404, "Document not found.")
    return row


def serialize(row, detail=False):
    data = {key: getattr(row, key) for key in ("id", "filename", "kind", "status", "progress_stage", "created_at", "updated_at",
                                               "version", "error", "attempts", "ask_document_id")}
    if detail:
        data.update(pages=row.pages, extracted=row.extracted, reviewed=row.reviewed, warnings=row.warnings,
                    history=row.history, reviewer_id=row.reviewer_id, reviewed_at=row.reviewed_at)
    return data


def audit(db, auth, request, row, action):
    record_audit_log(db, action="document_intelligence." + action, resource_type="intelligence_document",
                     resource_id=str(row.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)


@router.get("")
def list_documents(q: str = Query("", max_length=160), kind: str = Query("", max_length=40),
                   status: str = Query("", max_length=24), since: datetime | None = None,
                   until: datetime | None = None, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                   auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    query = db.query(IntelligenceDocument).filter_by(organization_id=auth.org_id, owner_id=auth.user_id)
    if q:
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(or_(IntelligenceDocument.filename.ilike(pattern, escape="\\"),
                                 cast(IntelligenceDocument.pages, String).ilike(pattern, escape="\\")))
    if kind:
        query = query.filter(IntelligenceDocument.kind == kind)
    if status:
        query = query.filter(IntelligenceDocument.status == status)
    if since:
        query = query.filter(IntelligenceDocument.created_at >= since)
    if until:
        query = query.filter(IntelligenceDocument.created_at <= until)
    total = query.count()
    rows = query.order_by(IntelligenceDocument.created_at.desc(), IntelligenceDocument.id).offset(offset).limit(limit).all()
    return {"items": [serialize(row) for row in rows], "total": total, "kinds": KINDS}


@router.post("", status_code=201)
async def upload(request: Request, file: UploadFile = File(...), kind: str = Form(...),
                 auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    if kind not in KINDS:
        raise HTTPException(422, "Choose a supported document type.")
    cap = min(MAX_BYTES, get_settings().MAX_UPLOAD_BYTES)
    data = await _read_upload_with_limit(file, cap)
    try:
        validated = validate_upload(filename=file.filename or "", content_type=file.content_type or "",
                                    data=data, policy=AllowedUploadPolicy(max_bytes=cap))
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    guard_storage(db, auth.org_id, len(data))
    quota = db.query(OrgQuota).filter_by(organization_id=auth.org_id).with_for_update().first()
    if not quota or quota.storage_bytes_used + len(data) > quota.storage_bytes_limit:
        raise HTTPException(429, "Organization storage quota exceeded.")
    stored = await save_private_upload_async(get_storage(), org_id=auth.org_id, purpose="ask_document",
        filename=validated.safe_filename, content_type=validated.content_type, data=data, max_bytes=cap)
    try:
        file_row = StoredFile(organization_id=auth.org_id, uploaded_by_user_id=auth.user_id, purpose="ask_document",
            original_filename=stored.safe_filename, content_type=stored.content_type, size_bytes=stored.size_bytes,
            sha256_hex=stored.sha256_hex, storage_key=stored.storage_key, quarantine_status=stored.quarantine_status,
            is_private=True)
        db.add(file_row)
        db.flush()
        row = IntelligenceDocument(organization_id=auth.org_id, owner_id=auth.user_id, file_id=file_row.id,
                                   filename=stored.safe_filename, kind=kind, status="queued")
        db.add(row)
        db.flush()
        quota.storage_bytes_used += stored.size_bytes
        audit(db, auth, request, row, "uploaded")
        db.commit()
        return serialize(row)
    except Exception:
        db.rollback()
        await delete_private_object_async(get_storage(), stored.storage_key)
        raise


@router.get("/{doc_id}")
def detail(doc_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    return serialize(owned(db, auth, doc_id), True)


@router.get("/{doc_id}/original")
async def original(doc_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    row = owned(db, auth, doc_id)
    file = db.query(StoredFile).filter_by(id=row.file_id, organization_id=auth.org_id, is_private=True,
                                         quarantine_status="clean").first()
    if not file:
        raise HTTPException(404, "Original file unavailable.")
    data = await read_private_bytes_async(get_storage(), file.storage_key)
    return Response(data, media_type=file.content_type, headers={"Cache-Control": "no-store",
        "Content-Disposition": "inline", "Content-Security-Policy": "default-src 'none'; sandbox",
        "X-Content-Type-Options": "nosniff"})


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class ReviewInput(VersionInput):
    values: dict[str, str | None] = Field(default_factory=dict, max_length=len(LABELS))
    line_items: list[dict[str, str | None]] = Field(default_factory=list, max_length=200)
    decision: Literal["needs_correction", "approved", "rejected"]
    confirm: bool = False


@router.put("/{doc_id}/review")
def review(doc_id: uuid.UUID, body: ReviewInput, request: Request, auth: AuthContext = Depends(get_current_auth),
           db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    row = owned(db, auth, doc_id, True)
    if row.version != body.version:
        raise HTTPException(409, "Document changed. Reload before reviewing.")
    if row.status not in {"ready_for_review", "needs_correction"}:
        raise HTTPException(409, "Document is not awaiting review.")
    if set(body.values) - set(LABELS) or any(v is not None and len(v) > 500 for v in body.values.values()):
        raise HTTPException(422, "Invalid extracted field.")
    item_keys = {"commodity", "quantity", "unit", "unit_price", "currency", "total", "source_index"}
    if any(set(item) - item_keys or any(v is not None and len(v) > 500 for v in item.values())
           for item in body.line_items):
        raise HTTPException(422, "Invalid line item.")
    if body.decision in {"approved", "rejected"} and not body.confirm:
        raise HTTPException(422, "Confirm the review decision.")
    initial = row.extracted.get("fields", {})
    fields = {key: {**(initial.get(key) or {"original": None, "page": None}), "value": value}
              for key, value in body.values.items()}
    original_items = row.extracted.get("line_items", [])
    reviewed_items, used_indices = [], set()
    for item in body.line_items:
        source_index = item.get("source_index")
        normalized: dict[str, object] = {k: v for k, v in item.items() if k != "source_index"}
        if source_index is not None:
            if (not source_index.isascii() or not source_index.isdecimal() or len(source_index) > 6
                    or int(source_index) >= len(original_items) or int(source_index) in used_indices):
                raise HTTPException(422, "Invalid line item source reference.")
            index = int(source_index)
            used_indices.add(index)
            normalized.update(source_index=index, page=original_items[index].get("page"),
                              original=original_items[index].get("original"))
        reviewed_items.append(normalized)
    reviewed = {"fields": fields, "line_items": reviewed_items}
    warnings = validate_fields(reviewed, row.kind)
    if not any(fields.values()) and not body.line_items:
        warnings.append("Enter at least one reviewed field.")
    currency = (fields.get("currency") or {}).get("value")
    if currency and (len(currency) != 3 or not currency.isalpha() or not currency.isupper()):
        warnings.append("Currency must be a three-letter uppercase code.")
    if body.decision == "approved" and warnings:
        raise HTTPException(422, "Resolve validation warnings before approval.")
    row.history = [*row.history, {"version": row.version, "actor_id": str(auth.user_id),
        "at": datetime.now(UTC).isoformat(), "decision": body.decision, "previous": row.reviewed}][-100:]
    row.reviewed, row.status = reviewed, body.decision
    row.warnings = list(dict.fromkeys([w for w in row.warnings if w.startswith("Page ")] + warnings))
    row.reviewer_id, row.reviewed_at = auth.user_id, datetime.now(UTC)
    row.version += 1
    audit(db, auth, request, row, body.decision)
    db.commit()
    return serialize(row, True)


@router.post("/{doc_id}/retry")
def retry(doc_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth),
          db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    row = owned(db, auth, doc_id, True)
    if row.status != "failed" or row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(409, "Retry is unavailable. Upload a new document if the limit was reached.")
    row.status, row.error = "queued", None
    row.progress_stage = "queued"
    row.version += 1
    audit(db, auth, request, row, "retried")
    db.commit()
    return serialize(row)


@router.post("/{doc_id}/ask")
def index_for_ask(doc_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth),
                  db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    require(auth.membership, "research.run")
    row = owned(db, auth, doc_id, True)
    if row.status not in {"ready_for_review", "needs_correction", "approved"}:
        raise HTTPException(409, "Readable extraction is required.")
    if row.ask_document_id:
        return {"document_id": row.ask_document_id}
    document = AskDocument(organization_id=auth.org_id, uploaded_by_user_id=auth.user_id, stored_file_id=row.file_id,
                           original_filename=row.filename, content_type="", size_bytes=0, status="ready")
    file = db.query(StoredFile).filter_by(id=row.file_id, organization_id=auth.org_id).first()
    if not file:
        raise HTTPException(404, "Original file unavailable.")
    document.content_type, document.size_bytes = file.content_type, file.size_bytes
    db.add(document)
    db.flush()
    from app.services.ask_documents import ExtractedPage, chunk_extracted_pages
    from app.services.ask_embeddings import EmbeddingProviderError, embed_texts, embedding_fingerprint
    pages = [ExtractedPage(p["page"], p.get("location", f"Page {p['page']}"), p["text"]) for p in row.pages]
    chunks = chunk_extracted_pages(pages)
    vectors = None
    if local_embeddings_allowed() and len(chunks) <= 256:
        try:
            vectors = embed_texts([chunk["content"] for chunk in chunks])
        except EmbeddingProviderError:
            pass  # Keyword indexing remains available without a local embedding service.
    if vectors is not None:
        document.embedding_model = embedding_fingerprint()
    for i, chunk in enumerate(chunks):
        db.add(AskDocumentChunk(organization_id=auth.org_id, document_id=document.id, chunk_index=i,
                                embedding=vectors[i] if vectors else None, **chunk))
    row.ask_document_id = document.id
    row.version += 1
    audit(db, auth, request, row, "indexed_for_ask")
    db.commit()
    return {"document_id": document.id, "semantic_indexed": vectors is not None}


@router.get("/compare/{left_id}/{right_id}")
def compare(left_id: uuid.UUID, right_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
            db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    left, right = owned(db, auth, left_id), owned(db, auth, right_id)
    if any(d.status in {"queued", "processing", "failed"} for d in (left, right)):
        raise HTTPException(409, "Both documents need readable extractions.")
    return compare_fields(left.reviewed or left.extracted, right.reviewed or right.extracted)


def target_query(db, auth, kind):
    if kind == "rfq":
        require(auth.membership, "rfq.read")
        return db.query(RFQ).filter(RFQ.buyer_org_id == auth.org_id), lambda r: r.title
    if kind == "quotation":
        require(auth.membership, "quote.read")
        return db.query(Quote).filter(or_(Quote.supplier_org_id == auth.org_id,
            Quote.rfq_id.in_(db.query(RFQ.id).filter(RFQ.buyer_org_id == auth.org_id)))), lambda r: "Quotation " + str(r.id)[:8]
    if kind in {"order", "shipment"}:
        require(auth.membership, "order.read")
        orders = db.query(OrderRecord).filter(or_(OrderRecord.buyer_org_id == auth.org_id,
                                                  OrderRecord.supplier_org_id == auth.org_id))
        if kind == "order":
            return orders, lambda r: r.order_number
        return db.query(Shipment).filter(Shipment.order_id.in_(orders.with_entities(OrderRecord.id))), lambda r: r.reference or str(r.id)[:8]
    if kind == "supplier_profile":
        require(auth.membership, "company.manage")
        return db.query(Company).filter(Company.organization_id == auth.org_id), lambda r: r.display_name
    if kind == "research_report":
        require(auth.membership, "research.read")
        return db.query(ResearchReport).filter_by(organization_id=auth.org_id, owner_id=auth.user_id), lambda r: r.title
    raise HTTPException(422, "Unsupported record type.")


@router.get("/targets/{kind}")
def targets(kind: str, offset: int = Query(0, ge=0), auth: AuthContext = Depends(get_current_auth),
            db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    query, label = target_query(db, auth, kind)
    entity = query.column_descriptions[0]["entity"]
    return [{"id": row.id, "label": label(row)} for row in query.order_by(None).order_by(entity.id).limit(50).offset(offset).all()]


class LinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_type: Literal["rfq", "quotation", "order", "shipment", "supplier_profile", "research_report"]
    record_id: uuid.UUID
    confirm: bool = False


@router.post("/{doc_id}/link")
def link(doc_id: uuid.UUID, body: LinkInput, request: Request, auth: AuthContext = Depends(get_current_auth),
         db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    row = owned(db, auth, doc_id, True)
    if row.status != "approved" or not row.reviewed:
        raise HTTPException(409, "Approve the extracted data before linking it.")
    query, label = target_query(db, auth, body.record_type)
    target = query.filter_by(id=body.record_id).first()
    if not target:
        raise HTTPException(404, "Trade record not found.")
    proposal = {"record": label(target), "reviewed": row.reviewed,
                "effect": "Attach a private reviewed snapshot. Existing trade fields remain unchanged."}
    if not body.confirm:
        return proposal
    existing = db.query(IntelligenceLink).filter_by(document_id=row.id, organization_id=auth.org_id,
        record_type=body.record_type, record_id=body.record_id).first()
    if existing:
        raise HTTPException(409, "This document is already linked to that record.")
    db.add(IntelligenceLink(organization_id=auth.org_id, document_id=row.id, record_type=body.record_type,
                            record_id=body.record_id, snapshot=row.reviewed, confirmed=True, actor_id=auth.user_id))
    audit(db, auth, request, row, "linked")
    db.commit()
    return {"linked": True}


@router.get("/{doc_id}/links")
def links(doc_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    row = owned(db, auth, doc_id)
    return [{"record_type": link.record_type, "record_id": link.record_id, "created_at": link.created_at}
            for link in db.query(IntelligenceLink).filter_by(document_id=row.id, organization_id=auth.org_id).all()]


@router.get("/{doc_id}/export")
def export(doc_id: uuid.UUID, format: Literal["csv", "json", "pdf"] = "csv",
           auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.read")
    row = owned(db, auth, doc_id)
    if row.status in {"queued", "processing", "failed"}:
        raise HTTPException(409, "No extraction is available to export.")
    data = row.reviewed or row.extracted
    fields = data.get("fields", {})
    rows = [(key, value.get("value"), value.get("page"), value.get("original")) for key, value in fields.items()]
    content: str | bytes
    if format == "json":
        content, mime = json.dumps({"filename": row.filename, "status": row.status, "data": data,
                                     "warnings": row.warnings}, ensure_ascii=False), "application/json"
    elif format == "csv":
        item_rows = [(f"line_{i}.{key}", value, item.get("page"), item.get("original"))
                     for i, item in enumerate(data.get("line_items", []), 1)
                     for key, value in item.items() if key not in {"page", "original", "source_index"}]
        content, mime = render_safe_csv(["Field", "Value", "Source page", "Original text"], rows + item_rows), "text/csv"
    else:
        from xml.sax.saxutils import escape

        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        stream = io.BytesIO()
        styles = getSampleStyleSheet()
        story = [Paragraph("AGROVERSE AI · Document review", styles["Title"]),
                 Paragraph(escape(row.filename + " · " + row.status), styles["Normal"]), Spacer(1, 12)]
        for key, value, page, _ in rows:
            story.append(Paragraph(escape(f"{key}: {value or 'Missing'} (page {page or 'unassigned'})"), styles["Normal"]))
        for item in data.get("line_items", []):
            story.append(Paragraph(escape(" | ".join(f"{k}: {v or 'Missing'}" for k, v in item.items())), styles["Normal"]))
        for warning in row.warnings:
            story.append(Paragraph(escape("Review: " + warning), styles["Normal"]))
        SimpleDocTemplate(stream).build(story)
        content, mime = stream.getvalue(), "application/pdf"
    return Response(content, media_type=mime, headers={"Cache-Control": "no-store",
        "Content-Disposition": f'attachment; filename="document-review-{row.id}.{format}"',
        "X-Content-Type-Options": "nosniff"})


@router.delete("/{doc_id}", status_code=204)
async def remove(doc_id: uuid.UUID, request: Request, confirm: bool = False,
                 auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    require(auth.membership, "documents.write")
    if not confirm:
        raise HTTPException(422, "Confirm permanent deletion.")
    row = owned(db, auth, doc_id, True)
    if row.status == "processing":
        raise HTTPException(409, "Wait for processing to finish before deleting.")
    file = db.query(StoredFile).filter_by(id=row.file_id, organization_id=auth.org_id,
                                         uploaded_by_user_id=auth.user_id).first()
    if not file:
        raise HTTPException(404, "Original file unavailable.")
    # Remove the private object before deleting its references. Cascades remove ASK chunks and links.
    await delete_private_object_async(get_storage(), file.storage_key)
    if row.ask_document_id:
        doc = db.query(AskDocument).filter_by(id=row.ask_document_id, organization_id=auth.org_id).first()
        if doc:
            db.delete(doc)
    quota = db.query(OrgQuota).filter_by(organization_id=auth.org_id).with_for_update().first()
    if quota:
        quota.storage_bytes_used = max(0, quota.storage_bytes_used - file.size_bytes)
    audit(db, auth, request, row, "deleted")
    db.delete(file)
    db.commit()
    return Response(status_code=204)
