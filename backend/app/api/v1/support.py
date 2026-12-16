"""Private support tickets, reviewed knowledge and local-only support assistance."""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_roles
from app.models import RFQ, Company, Product, Quote, SupportRequest, VerificationRecord
from app.models.compliance import OrgQuota
from app.models.organization import Membership, User
from app.models.support import (
    SupportArticle,
    SupportArticleRevision,
    SupportArticleVote,
    SupportAttachment,
    SupportMessage,
    SupportPreference,
)
from app.services.audit import record_audit_log
from app.services.billing import guard_storage
from app.services.notifications import notify_user
from app.services.storage import (
    delete_private_object_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)
from app.services.support_knowledge_v1 import CATEGORIES

router = APIRouter(tags=["support"])
Topic = Literal["account", "marketplace", "research", "privacy", "feedback", "other",
                "getting_started", "buyer", "supplier", "rfq", "orders", "verification", "troubleshooting"]
Status = Literal["open", "in_progress", "waiting_customer", "resolved", "closed"]
Priority = Literal["low", "normal", "high", "urgent"]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class SupportCreate(Input):
    topic: Topic
    message: str = Field(min_length=10, max_length=3000)
    subject: str | None = Field(default=None, min_length=3, max_length=160)
    priority: Priority = "normal"
    feedback_type: Literal["bug", "feature", "experience"] | None = None
    rating: int | None = Field(default=None, ge=1, le=5)


class SupportReview(Input):
    status: Status | Literal["in_review"] | None = None
    reply: str | None = Field(default=None, min_length=1, max_length=3000)
    internal_note: str | None = Field(default=None, min_length=1, max_length=3000)
    assigned_to: uuid.UUID | None = None
    priority: Priority | None = None


class SupportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    topic: str
    subject: str
    message: str
    status: str
    priority: str
    reply: str | None
    assigned_to: uuid.UUID | None
    feedback_type: str | None
    rating: int | None
    first_response_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MessageInput(Input):
    body: str = Field(min_length=1, max_length=3000)


class ArticleInput(Input):
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    title: str = Field(min_length=3, max_length=180)
    category: str
    body: str = Field(min_length=20, max_length=16000)
    state: Literal["draft", "published"] = "draft"
    audience: Literal["public", "internal"] = "public"


def now():
    return datetime.now(timezone.utc)


def scope_user(db, auth):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def staff_scope(db, auth):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=True)


def ticket(db, request_id, auth, *, staff=False, lock=False):
    (staff_scope if staff else scope_user)(db, auth)
    q = db.query(SupportRequest).filter(SupportRequest.id == request_id)
    if not staff:
        q = q.filter(SupportRequest.user_id == auth.user_id, SupportRequest.organization_id == auth.org_id)
    row = (q.with_for_update() if lock else q).first()
    if not row:
        raise HTTPException(404, "Support request not found.")
    return row


def article_out(row):
    return {key: getattr(row, key) for key in
            ("slug", "title", "category", "body", "state", "audience", "revision", "updated_at")}


def detail(db, row, staff=False):
    messages = db.query(SupportMessage).filter(SupportMessage.request_id == row.id)
    if not staff:
        messages = messages.filter(SupportMessage.internal.is_(False))
    attachments = db.query(SupportAttachment).filter(SupportAttachment.request_id == row.id).all()
    return {**SupportOut.model_validate(row).model_dump(),
            "messages": [{"id": m.id, "body": m.body, "staff": m.staff, "internal": m.internal,
                          "created_at": m.created_at} for m in messages.order_by(SupportMessage.created_at).all()],
            "attachments": [{"id": a.id, "filename": a.filename, "size_bytes": a.size_bytes} for a in attachments]}


@router.post("/support/requests", response_model=SupportOut, status_code=201)
def create_request(payload: SupportCreate, auth: AuthContext = Depends(get_current_auth),
                   db: Session = Depends(get_rls_db)):
    scope_user(db, auth)
    if (payload.feedback_type or payload.rating) and payload.topic != "feedback":
        raise HTTPException(422, "Feedback fields require the feedback category.")
    lock = int.from_bytes(auth.user_id.bytes[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(CAST(:lock AS bigint))"), {"lock": lock})
    recent = db.query(func.count(SupportRequest.id)).filter(
        SupportRequest.user_id == auth.user_id, SupportRequest.organization_id == auth.org_id,
        SupportRequest.created_at >= now() - timedelta(hours=1)).scalar() or 0
    if recent >= 5:
        raise HTTPException(429, "Support request limit reached. Try again later.", headers={"Retry-After": "3600"})
    row = SupportRequest(user_id=auth.user_id, organization_id=auth.org_id, topic=payload.topic,
                         subject=payload.subject or payload.topic.replace("_", " ").title() + " support",
                         message=payload.message, priority=payload.priority,
                         feedback_type=payload.feedback_type, rating=payload.rating)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("/support/requests", response_model=list[SupportOut])
def my_requests(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db),
                offset: int = Query(0, ge=0, le=100000)):
    scope_user(db, auth)
    return db.query(SupportRequest).filter(SupportRequest.user_id == auth.user_id,
        SupportRequest.organization_id == auth.org_id).order_by(SupportRequest.created_at.desc()).offset(offset).limit(50).all()


@router.get("/support/requests/{request_id}")
def my_request(request_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    return detail(db, ticket(db, request_id, auth))


@router.post("/support/requests/{request_id}/messages", status_code=201)
def customer_message(request_id: uuid.UUID, payload: MessageInput, auth: AuthContext = Depends(get_current_auth),
                     db: Session = Depends(get_rls_db)):
    row = ticket(db, request_id, auth, lock=True)
    if row.status in {"resolved", "closed"}:
        raise HTTPException(409, "Reopen the request before replying.")
    db.add(SupportMessage(request_id=row.id, author_id=auth.user_id, body=payload.body, staff=False, internal=False))
    if row.status == "waiting_customer":
        row.status = "in_progress"
    row.updated_at = now()
    db.commit()
    return {"status": "saved"}


@router.post("/support/requests/{request_id}/resolve")
def customer_resolve(request_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth),
                     db: Session = Depends(get_rls_db)):
    row = ticket(db, request_id, auth, lock=True)
    if row.status == "closed":
        raise HTTPException(409, "Closed requests cannot be changed.")
    row.status, row.resolved_at, row.updated_at = "resolved", now(), now()
    record_audit_log(db, action="support.customer_resolved", resource_type="support_request", resource_id=str(row.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return {"status": row.status}


@router.post("/support/requests/{request_id}/reopen")
def customer_reopen(request_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth),
                    db: Session = Depends(get_rls_db)):
    row = ticket(db, request_id, auth, lock=True)
    if row.status != "resolved":
        raise HTTPException(409, "Only resolved requests can be reopened.")
    row.status, row.resolved_at, row.updated_at = "open", None, now()
    record_audit_log(db, action="support.customer_reopened", resource_type="support_request", resource_id=str(row.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return {"status": row.status}


@router.post("/support/requests/{request_id}/attachments", status_code=201)
async def upload_attachment(request_id: uuid.UUID, file: UploadFile = File(...),
                            auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    row = ticket(db, request_id, auth, lock=True)
    if row.status in {"resolved", "closed"}:
        raise HTTPException(409, "Reopen the request before attaching a screenshot.")
    if db.query(SupportAttachment).filter_by(request_id=row.id).count() >= 3:
        raise HTTPException(422, "A maximum of three screenshots is allowed.")
    filename = file.filename or ""
    if not filename.lower().endswith((".png", ".jpg", ".jpeg")) or file.content_type not in {"image/png", "image/jpeg"}:
        raise HTTPException(422, "Only PNG and JPEG screenshots are accepted.")
    data = await file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(422, "Screenshot exceeds the 2 MiB limit.")
    guard_storage(db, auth.org_id, len(data))
    quota = db.query(OrgQuota).filter_by(organization_id=auth.org_id).first()
    storage = get_storage()
    stored = await save_private_upload_async(storage, org_id=auth.org_id, purpose="support",
        filename=filename, content_type=file.content_type, data=data, max_bytes=2 * 1024 * 1024)
    attachment = SupportAttachment(request_id=row.id, storage_key=stored.storage_key, filename=stored.safe_filename,
                                   content_type=stored.content_type, size_bytes=stored.size_bytes)
    try:
        db.add(attachment)
        if quota:
            quota.storage_bytes_used += stored.size_bytes
        db.commit()
    except Exception:
        db.rollback()
        await delete_private_object_async(storage, stored.storage_key)
        raise
    return {"id": attachment.id, "filename": attachment.filename}


async def attachment_response(db, row, attachment_id):
    attachment = db.query(SupportAttachment).filter_by(id=attachment_id, request_id=row.id).first()
    if not attachment:
        raise HTTPException(404, "Attachment not found.")
    data = await read_private_bytes_async(get_storage(), attachment.storage_key)
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(attachment.filename),
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/support/requests/{request_id}/attachments/{attachment_id}")
async def download_attachment(request_id: uuid.UUID, attachment_id: uuid.UUID,
                              auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    return await attachment_response(db, ticket(db, request_id, auth), attachment_id)


@router.get("/admin/support/requests", response_model=list[SupportOut])
def review_queue(offset: int = Query(0, ge=0, le=100000), q: str = Query("", max_length=100),
                 status: Status | None = None, priority: Priority | None = None,
                 auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    staff_scope(db, auth)
    query = db.query(SupportRequest)
    if q.strip():
        query = query.filter(or_(SupportRequest.subject.contains(q.strip(), autoescape=True),
                                 SupportRequest.topic.contains(q.strip(), autoescape=True)))
    if status:
        query = query.filter(SupportRequest.status == status)
    if priority:
        query = query.filter(SupportRequest.priority == priority)
    return query.order_by(SupportRequest.created_at.desc()).offset(offset).limit(50).all()


@router.get("/admin/support/analytics")
def support_analytics(auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    staff_scope(db, auth)
    thresholds = {"urgent": 4, "high": 12, "normal": 24, "low": 48}
    active = SupportRequest.status.notin_(["resolved", "closed"])
    late = or_(*( (SupportRequest.priority == p) & (SupportRequest.created_at < now() - timedelta(hours=h))
                  for p, h in thresholds.items()))
    total, open_count, overdue, response, resolution, rating_count, rating = db.query(
        func.count(SupportRequest.id), func.count(SupportRequest.id).filter(active),
        func.count(SupportRequest.id).filter(active, SupportRequest.first_response_at.is_(None), late),
        func.avg(func.extract("epoch", SupportRequest.first_response_at - SupportRequest.created_at)) / 3600,
        func.avg(func.extract("epoch", SupportRequest.resolved_at - SupportRequest.created_at)) / 3600,
        func.count(SupportRequest.rating), func.avg(SupportRequest.rating)).one()
    categories = dict(db.query(SupportRequest.topic, func.count()).group_by(SupportRequest.topic).all())
    votes = db.query(SupportArticleVote.helpful, func.count()).group_by(SupportArticleVote.helpful).all()
    rounded = lambda value: round(float(value), 2) if value is not None else None  # noqa: E731
    return {"total": total, "open": open_count, "overdue": overdue, "categories": categories,
            "response_hours": rounded(response), "resolution_hours": rounded(resolution),
            "rating_count": rating_count, "rating_average": rounded(rating),
            "article_votes": {"helpful": dict(votes).get(True, 0), "unhelpful": dict(votes).get(False, 0)}}


@router.get("/admin/support/staff")
def support_staff(auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    staff_scope(db, auth)
    return [{"id": u.id, "name": u.full_name} for u in db.query(User).join(Membership, Membership.user_id == User.id)
            .filter(Membership.role == "admin", User.is_active.is_(True)).distinct().limit(200).all()]


@router.get("/support/onboarding")
def onboarding(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope_user(db, auth)
    company = db.query(Company.id).filter(Company.organization_id == auth.org_id).first()
    verified = db.query(VerificationRecord.id).filter_by(organization_id=auth.org_id, status="verified").first()
    rfq = db.query(RFQ.id).filter(RFQ.buyer_org_id == auth.org_id).first()
    quote_row = db.query(Quote.id).filter(Quote.supplier_org_id == auth.org_id).first()
    product = db.query(Product.id).filter(Product.organization_id == auth.org_id).first()
    role = getattr(auth.org, "org_type", auth.role)
    return {"role": role, "steps": {"profile": bool(company), "verification": bool(verified),
            "listing": bool(product), "rfq": bool(rfq), "quotation": bool(quote_row)}}


@router.get("/admin/support/requests/{request_id}")
def staff_request(request_id: uuid.UUID, auth: AuthContext = Depends(require_roles("admin")),
                  db: Session = Depends(get_rls_db)):
    return detail(db, ticket(db, request_id, auth, staff=True), staff=True)


@router.get("/admin/support/requests/{request_id}/attachments/{attachment_id}")
async def staff_attachment(request_id: uuid.UUID, attachment_id: uuid.UUID,
                           auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    return await attachment_response(db, ticket(db, request_id, auth, staff=True), attachment_id)


@router.patch("/admin/support/requests/{request_id}", response_model=SupportOut)
def review_request(request_id: uuid.UUID, payload: SupportReview, request: Request,
                   auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    row = ticket(db, request_id, auth, staff=True, lock=True)
    next_status = "in_progress" if payload.status == "in_review" else payload.status
    if row.status == "closed" and (next_status not in (None, "closed") or payload.reply):
        raise HTTPException(409, "Closed requests cannot be changed.")
    if payload.assigned_to:
        valid = db.query(Membership.id).join(User, User.id == Membership.user_id).filter(
            Membership.user_id == payload.assigned_to, Membership.role == "admin", User.is_active.is_(True)).first()
        if not valid:
            raise HTTPException(422, "Assignee must be an active administrator.")
    if "assigned_to" in payload.model_fields_set:
        row.assigned_to = payload.assigned_to
    if payload.priority:
        row.priority = payload.priority
    old_status = row.status
    if next_status:
        row.status = next_status
        row.resolved_at = (row.resolved_at or now()) if next_status in {"resolved", "closed"} else None
    if payload.reply:
        row.reply = payload.reply
        row.first_response_at = row.first_response_at or now()
        db.add(SupportMessage(request_id=row.id, author_id=auth.user_id, body=payload.reply, staff=True, internal=False))
    if payload.internal_note:
        db.add(SupportMessage(request_id=row.id, author_id=auth.user_id, body=payload.internal_note, staff=True, internal=True))
    row.updated_at = now()
    if payload.reply or old_status != row.status:
        pref = db.query(SupportPreference).filter_by(user_id=row.user_id, organization_id=row.organization_id).first()
        if not pref or pref.notifications_enabled:
            notify_user(db, user_id=row.user_id, organization_id=row.organization_id, kind="support",
                title="Support request updated", body="Open your support request to view the update.",
                link_url="/contact?ticket=" + str(row.id))
    record_audit_log(db, action="support.reviewed", resource_type="support_request", resource_id=str(row.id),
        actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
        metadata={"status": row.status, "reply": bool(payload.reply), "internal_note": bool(payload.internal_note),
                  "assignment_changed": "assigned_to" in payload.model_fields_set})
    db.commit()
    db.refresh(row)
    return row


@router.get("/support/preferences")
def get_preferences(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope_user(db, auth)
    row = db.query(SupportPreference).filter_by(user_id=auth.user_id, organization_id=auth.org_id).first()
    return {"notifications_enabled": row.notifications_enabled if row else True}


class PreferenceInput(Input):
    notifications_enabled: bool


class VoteInput(Input):
    helpful: bool


@router.put("/support/preferences")
def update_preferences(payload: PreferenceInput, auth: AuthContext = Depends(get_current_auth),
                       db: Session = Depends(get_rls_db)):
    scope_user(db, auth)
    row = db.query(SupportPreference).filter_by(user_id=auth.user_id, organization_id=auth.org_id).first()
    if not row:
        row = SupportPreference(user_id=auth.user_id, organization_id=auth.org_id)
        db.add(row)
    row.notifications_enabled = payload.notifications_enabled
    db.commit()
    return {"notifications_enabled": row.notifications_enabled}


def words(value):
    stop = {"how", "do", "i", "the", "a", "an", "to", "my", "can", "with", "is", "for", "what", "in", "and"}
    return set(re.findall(r"[a-z0-9]+", value.lower())) - stop


def ranked_articles(rows, query):
    terms = words(query)
    if not terms:
        return []
    ranked = []
    for row in rows:
        score = 3 * len(terms & words(row.title)) + len(terms & words(row.category + " " + row.body))
        if score:
            ranked.append((score, row))
    return [row for _, row in sorted(ranked, key=lambda pair: (-pair[0], pair[1].title))]


@router.get("/support/articles")
def articles(q: str = Query("", max_length=200), category: str = "", db: Session = Depends(get_rls_db)):
    rows = db.query(SupportArticle).filter_by(state="published", audience="public").order_by(SupportArticle.title).limit(500).all()
    if category:
        rows = [r for r in rows if r.category == category]
    if q.strip():
        rows = ranked_articles(rows, q)
    return {"categories": CATEGORIES, "items": [article_out(r) for r in rows]}


@router.get("/support/articles/{slug}")
def article(slug: str, db: Session = Depends(get_rls_db)):
    row = db.query(SupportArticle).filter_by(slug=slug, state="published", audience="public").first()
    if not row:
        raise HTTPException(404, "Article not found.")
    return article_out(row)


class HelpQuestion(Input):
    question: str = Field(min_length=3, max_length=500)


@router.post("/support/assistant")
def support_assistant(payload: HelpQuestion, db: Session = Depends(get_rls_db)):
    rows = db.query(SupportArticle).filter_by(state="published", audience="public").limit(500).all()
    matches = ranked_articles(rows, payload.question)
    if not matches:
        return {"answer": None, "sources": [], "mode": "article_retrieval"}
    best = matches[0]
    return {"answer": best.body, "sources": [{"slug": best.slug, "title": best.title}],
            "mode": "article_retrieval"}


@router.post("/support/articles/{slug}/vote")
def vote(slug: str, payload: VoteInput, auth: AuthContext = Depends(get_current_auth),
         db: Session = Depends(get_rls_db)):
    scope_user(db, auth)
    article_row = db.query(SupportArticle).filter_by(slug=slug, state="published", audience="public").first()
    if not article_row:
        raise HTTPException(404, "Article not found.")
    row = db.query(SupportArticleVote).filter_by(article_id=article_row.id, user_id=auth.user_id,
                                                organization_id=auth.org_id).first()
    if not row:
        row = SupportArticleVote(article_id=article_row.id, user_id=auth.user_id, organization_id=auth.org_id)
        db.add(row)
    row.helpful = payload.helpful
    db.commit()
    return {"saved": True}


@router.get("/admin/support/articles")
def editor_articles(auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    staff_scope(db, auth)
    return [article_out(r) for r in db.query(SupportArticle).order_by(SupportArticle.title).limit(500).all()]


@router.put("/admin/support/articles/{slug}")
def save_article(slug: str, payload: ArticleInput, request: Request,
                 auth: AuthContext = Depends(require_roles("admin")), db: Session = Depends(get_rls_db)):
    if slug != payload.slug or payload.category not in CATEGORIES:
        raise HTTPException(422, "Invalid article slug or category.")
    staff_scope(db, auth)
    row = db.query(SupportArticle).filter_by(slug=slug).with_for_update().first()
    if row:
        row.revision += 1
        for key, value in payload.model_dump().items():
            setattr(row, key, value)
        row.updated_at = now()
    else:
        row = SupportArticle(**payload.model_dump(), revision=1, updated_at=now())
        db.add(row)
        db.flush()
    db.add(SupportArticleRevision(article_id=row.id, revision=row.revision, snapshot=json.dumps(payload.model_dump()),
                                 editor_id=auth.user_id))
    record_audit_log(db, action="support.article_saved", resource_type="support_article", resource_id=str(row.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
                     metadata={"revision": row.revision, "state": row.state, "audience": row.audience})
    db.commit()
    return article_out(row)


@router.get("/admin/support/articles/{slug}/revisions")
def article_revisions(slug: str, auth: AuthContext = Depends(require_roles("admin")),
                      db: Session = Depends(get_rls_db)):
    staff_scope(db, auth)
    row = db.query(SupportArticle).filter_by(slug=slug).first()
    if not row:
        raise HTTPException(404, "Article not found.")
    return [{"revision": r.revision, "snapshot": json.loads(r.snapshot), "created_at": r.created_at,
             "editor_id": r.editor_id} for r in db.query(SupportArticleRevision).filter_by(
                 article_id=row.id).order_by(SupportArticleRevision.revision.desc()).limit(100).all()]
