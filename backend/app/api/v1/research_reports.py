"""Private report builder. Generation reuses authorized, completed research."""
import re
import uuid
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import AskDocument, AskMessage, Company, MarketWorkspaceEntry, Product, ResearchJob
from app.models.logistics import Shipment, ShipmentEvent
from app.models.organization import Membership, User
from app.models.research_report import ResearchReport, ResearchReportTemplate, ResearchReportVersion
from app.services.audit import record_audit_log
from app.services.market_workspace import research_sources, safe_source_url
from app.services.research_reports import TEMPLATES, citation_review, csv_report, markdown_report, pdf_report
from app.services.workspace_policy import require

router = APIRouter(prefix="/research-reports", tags=["research-reports"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(Input):
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(default="", max_length=50000)
    edited: bool = False


class SourceInput(Input):
    kind: Literal["ask", "market", "suppliers", "shipment"]
    ids: list[uuid.UUID] = Field(min_length=1, max_length=4)


class Create(Input):
    title: str = Field(min_length=3, max_length=200)
    template: str = Field(default="market", max_length=60)
    commodity: str = Field(default="", max_length=100)
    country: str = Field(default="", max_length=100)
    source: SourceInput | None = None


class Update(Input):
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=200)
    commodity: str = Field(default="", max_length=100)
    country: str = Field(default="", max_length=100)
    status: Literal["draft", "finalized"]
    review_confirmed: bool = False
    sections: list[Section] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def unique_sections(self):
        if len({s.id for s in self.sections}) != len(self.sections):
            raise ValueError("Section IDs must be unique.")
        return self


class Grant(Input):
    user_id: uuid.UUID
    role: Literal["viewer", "editor"] | None = None
    confirm: bool = False


class Restore(Input):
    version: int = Field(ge=1)


class TemplateCreate(Input):
    name: str = Field(min_length=3, max_length=160)
    share_with_organization: bool = False
    confirm: bool = False


def context(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    require(auth.membership, "research.read")
    return auth, db


def access(db, auth, ident, *, write=False, owner=False, lock=False):
    q = db.query(ResearchReport).filter_by(id=ident, organization_id=auth.org_id)
    row = (q.with_for_update() if lock else q).first()
    if not row:
        raise HTTPException(404, "Report not found.")
    role = "owner" if row.owner_id == auth.user_id else (row.grants or {}).get(str(auth.user_id))
    if not role:
        raise HTTPException(404, "Report not found.")
    if (write and role not in ("owner", "editor")) or (owner and role != "owner"):
        raise HTTPException(403, "Report permission required.")
    if write:
        require(auth.membership, "research.run")
    check_sources(db, auth, row.sources)
    return row, role


def check_sources(db, auth, sources):
    for source in sources:
        if source.get("source_type") == "bi_snapshot":
            from app.services.business_intelligence import access as bi_access
            bi_access(auth.membership)
            for permission in source.get("required", []):
                require(auth.membership, permission)
        if source.get("source_type") == "uploaded_document":
            from app.services.workspace_documents import document_visibility

            require(auth.membership, "documents.read")
            try:
                document_id = uuid.UUID(str(source.get("document_id")))
            except (ValueError, TypeError):
                raise HTTPException(404, "A private source is unavailable.") from None
            if not db.query(AskDocument.id).filter(AskDocument.id == document_id,
                AskDocument.organization_id == auth.org_id, document_visibility(auth.org_id, auth.user_id)).first():
                raise HTTPException(404, "A private source was removed. This report is unavailable.")
        if source.get("source_type") in ("shipment", "trade_shipment"):
            require(auth.membership, "order.read")


def snapshot(row):
    return {"title": row.title, "commodity": row.commodity, "country": row.country, "template": row.template,
            "status": row.status, "sections": row.sections, "sources": row.sources}


def version_record(db, row, auth):
    db.add(ResearchReportVersion(organization_id=row.organization_id, report_id=row.id, actor_id=auth.user_id,
                                 version=row.version, snapshot=snapshot(row)))


def audit(db, auth, action, row):
    record_audit_log(db, action="research_report." + action, resource_type="research_report",
                     resource_id=str(row.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)


def out(row, role):
    return {"id": row.id, **snapshot(row), "version": row.version, "owner_id": row.owner_id,
            "created_at": row.created_at, "updated_at": row.updated_at, "role": role,
            "citation_review": citation_review(row.sections, row.sources),
            "grants": row.grants if role == "owner" else {}}


def source_material(db, auth, source):
    """Return recorded content only. Private records remain marked private."""
    if not source:
        return "", []
    if source.kind in ("ask", "market", "shipment") and len(source.ids) != 1:
        raise HTTPException(422, "Select one source record.")
    if source.kind == "ask":
        job = db.query(ResearchJob).filter_by(id=source.ids[0], organization_id=auth.org_id,
            requested_by_user_id=auth.user_id).first()
        if not job or not job.job_type.startswith("ask_"):
            raise HTTPException(404, "Research not found.")
        if job.status not in ("completed", "partial"):
            raise HTTPException(409, "Research has not completed.")
        summary = job.result_summary or {}
        message = db.query(AskMessage).filter_by(job_id=job.id, organization_id=auth.org_id,
                                                  role="assistant").first()
        citations = message.citations_json if message else research_sources(summary)
        sources = []
        document_numbers = {}
        url_numbers = {}
        for c in (citations or [])[:100]:
            url = safe_source_url(c.get("url"))
            if url and (urlsplit(url).username is not None or urlsplit(url).password is not None):
                url = None
            private = not url or c.get("source_type") in ("uploaded_document", "shipment", "trade_shipment") or bool(c.get("document_id"))
            number = len(sources) + 1
            for original in c.get("citation_numbers") or []:
                if isinstance(original, int):
                    document_numbers[original] = number
            if url:
                url_numbers[url] = number
            sources.append({"number": number, "title": str(c.get("title") or "Source")[:300],
                "url": url, "source_type": c.get("source_type") or "recorded", "private": private,
                "retrieved_at": c.get("retrieved_at"), "published_at": c.get("published_at"),
                "document_id": c.get("document_id"), "location": c.get("location"), "chunk_index": c.get("chunk_index"),
                "page_number": c.get("page_number"), "provider": job.provider_used,
                "excerpt": str(c.get("excerpt") or "")[:500]})
        # Record private inputs even when the generated answer omitted their citations.
        params = job.query_params or {}
        for document_id in (params.get("document_ids") or [])[:5]:
            if not any(s.get("document_id") == str(document_id) for s in sources):
                sources.append({"number": len(sources)+1, "title": "Attached private document",
                    "source_type": "uploaded_document", "document_id": str(document_id), "private": True})
        if (params.get("extra_params") or {}).get("trade_shipment_id") and not any(
            s.get("source_type") in ("shipment", "trade_shipment") for s in sources
        ):
            sources.append({"number": len(sources)+1, "title": "Private shipment context",
                            "source_type": "trade_shipment", "private": True})
        body = str(summary.get("answer_markdown") or (message.content if message else ""))[:50000]
        # Only map references that the original message explicitly identifies.
        def reference(m):
            if m[2]:
                return m[1] + (f" [{url_numbers[m[2]]}]" if m[2] in url_numbers else " [unverified link]")
            number = int(m[3])
            return f"[{document_numbers[number]}]" if number in document_numbers else f"[unverified reference {number}]"

        body = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)|\[(\d+)\]", reference, body)
        return body, sources
    if source.kind == "market":
        entry = db.query(MarketWorkspaceEntry).filter_by(id=source.ids[0], organization_id=auth.org_id,
                                                          kind="report").first()
        if not entry:
            raise HTTPException(404, "Market report not found.")
        from app.services.market_workspace import report_lines
        data = dict(entry.data)
        # Respect the same redistribution and revision checks as the market export.
        from app.models.agri_data import MarketPrice
        from app.models.intelligence import TradeObservation
        if data.get("rows"):
            ids = [uuid.UUID(r["id"]) for r in data["rows"]]
            current = {str(r.id): r.retrieved_at.isoformat() for r in db.query(TradeObservation).filter(
                TradeObservation.id.in_(ids), or_(TradeObservation.organization_id.is_(None),
                    TradeObservation.organization_id == auth.org_id)).all()
                if isinstance(r.raw_payload, dict) and r.raw_payload.get("export_allowed") is True}
            data["rows"] = [r for r in data["rows"] if current.get(r["id"]) == r.get("retrieved_at")]
        if data.get("price_rows"):
            ids = [uuid.UUID(r["id"]) for r in data["price_rows"]]
            allowed = {str(r.id): r.revision for r in db.query(MarketPrice).filter(MarketPrice.id.in_(ids),
                MarketPrice.export_allowed.is_(True), MarketPrice.review_state != "needs_correction",
                or_(MarketPrice.organization_id.is_(None), MarketPrice.organization_id == auth.org_id)).all()}
            data["price_rows"] = [r for r in data["price_rows"] if allowed.get(r["id"]) == r.get("revision")]
        return "\n".join(report_lines(data))[:50000], [{"number": 1, "title": entry.title,
            "source_type": "market_snapshot", "private": True, "retrieved_at": entry.created_at.isoformat()}]
    if source.kind == "shipment":
        require(auth.membership, "order.read")
        row = db.query(Shipment).filter(Shipment.id == source.ids[0],
            or_(Shipment.buyer_org_id == auth.org_id, Shipment.supplier_org_id == auth.org_id)).first()
        if not row:
            raise HTTPException(404, "Shipment not found.")
        events = db.query(ShipmentEvent).filter_by(shipment_id=row.id).order_by(ShipmentEvent.occurred_at).limit(100).all()
        body = (f"{row.commodity} · {row.quantity} {row.unit}\n{row.origin} → {row.destination}\n"
                f"Recorded status: {row.status}\n" + "\n".join(
                    f"- {e.occurred_at.isoformat()} · {e.status} ({e.source})" for e in events))
        return body, [{"number": 1, "title": "Recorded shipment " + str(row.id), "private": True,
                        "source_type": "shipment", "retrieved_at": datetime.now(UTC).isoformat()}]
    ids = list(dict.fromkeys(source.ids))
    products = db.query(Product, Company).join(Company, Product.company_id == Company.id).filter(
        Product.id.in_(ids), Product.moderation_status == "approved", Company.moderation_status == "approved").all()
    if len(products) != len(ids):
        raise HTTPException(404, "A public supplier listing was not found.")
    lines = ["| Company | Commodity | Origin | MOQ | Price (USD) | Verification | Specifications | Listing updated |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    sources = []
    def clean(x):
        return str(x).replace("|", "/").replace("\n", " ")

    for p, c in products:
        price = f"{p.price_min_usd}–{p.price_max_usd}" if p.price_min_usd is not None and p.price_max_usd is not None else (
            str(p.price_min_usd) if p.price_min_usd is not None else "Not provided")
        lines.append("| " + " | ".join(map(clean, [c.display_name + f" [{len(sources)+1}]", p.title, p.origin_country,
            f"{p.moq} {p.unit}", price, c.verification_status + (" · DEMO" if p.is_demo or c.is_demo else ""),
            p.variety_grade or "Not provided", p.updated_at.isoformat()])) + " |")
        sources.append({"number": len(sources)+1, "title": p.title, "url": f"/products/{p.id}",
            "source_type": "marketplace_listing", "private": False, "retrieved_at": datetime.now(UTC).isoformat()})
    return "\n".join(lines), sources


@router.get("/templates")
def templates(ctx=Depends(context)):
    auth, db = ctx
    custom = db.query(ResearchReportTemplate).filter(ResearchReportTemplate.organization_id == auth.org_id,
        or_(ResearchReportTemplate.owner_id == auth.user_id, ResearchReportTemplate.visibility == "organization")).all()
    return [{"id": k, "name": v[0], "sections": v[1]} for k, v in TEMPLATES.items()] + [
        {"id": str(t.id), "name": t.name, "sections": t.sections} for t in custom]


def report_template(db, auth, key):
    if key in TEMPLATES:
        return TEMPLATES[key][1]
    try:
        ident = uuid.UUID(key)
    except ValueError:
        raise HTTPException(422, "Unknown report template.") from None
    template = db.query(ResearchReportTemplate).filter(ResearchReportTemplate.id == ident,
        ResearchReportTemplate.organization_id == auth.org_id,
        or_(ResearchReportTemplate.owner_id == auth.user_id, ResearchReportTemplate.visibility == "organization")).first()
    if not template:
        raise HTTPException(404, "Report template not found.")
    return template.sections


@router.get("/members")
def share_members(ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "shares.write")
    from app.services.workspace_policy import permits
    rows = db.query(Membership, User).join(User, Membership.user_id == User.id).filter(
        Membership.organization_id == auth.org_id, Membership.user_id != auth.user_id, User.is_active.is_(True)
    ).order_by(User.full_name).all()
    return [{"id": u.id, "name": u.full_name, "can_edit": permits(m, "research.run")}
            for m, u in rows if permits(m, "research.read")]


@router.get("/sources")
def available_sources(kind: Literal["ask", "market", "suppliers", "shipment"],
                      q: str = Query("", max_length=200), offset: int = Query(0, ge=0),
                      ctx=Depends(context)):
    auth, db = ctx
    if kind == "ask":
        query = db.query(ResearchJob).filter(ResearchJob.organization_id == auth.org_id,
            ResearchJob.requested_by_user_id == auth.user_id, ResearchJob.status.in_(["completed", "partial"]),
            ResearchJob.job_type.startswith("ask_"))
        if q:
            query = query.filter(ResearchJob.query_params["goal"].astext.contains(q, autoescape=True))
        rows = query.order_by(ResearchJob.created_at.desc()).offset(offset).limit(50).all()
        return [{"id": r.id, "title": str((r.query_params or {}).get("goal") or r.id)[:200]} for r in rows]
    if kind == "market":
        query = db.query(MarketWorkspaceEntry).filter_by(organization_id=auth.org_id, kind="report")
        if q:
            query = query.filter(MarketWorkspaceEntry.title.contains(q, autoescape=True))
        rows = query.order_by(MarketWorkspaceEntry.created_at.desc()).offset(offset).limit(50).all()
        return [{"id": r.id, "title": r.title} for r in rows]
    if kind == "shipment":
        require(auth.membership, "order.read")
        query = db.query(Shipment).filter(or_(Shipment.buyer_org_id == auth.org_id,
                                               Shipment.supplier_org_id == auth.org_id))
        if q:
            query = query.filter(Shipment.commodity.contains(q, autoescape=True))
        rows = query.order_by(Shipment.created_at.desc()).offset(offset).limit(50).all()
        return [{"id": r.id, "title": f"{r.commodity} · {r.status} · {r.id}"} for r in rows]
    require(auth.membership, "marketplace.read")
    query = db.query(Product).join(Company, Product.company_id == Company.id).filter(
        Product.moderation_status == "approved", Company.moderation_status == "approved")
    if q:
        query = query.filter(Product.title.contains(q, autoescape=True))
    rows = query.order_by(Product.updated_at.desc()).offset(offset).limit(50).all()
    return [{"id": r.id, "title": r.title + (" · DEMO" if r.is_demo else "")} for r in rows]


@router.get("")
def list_reports(q: str = Query("", max_length=200), commodity: str = Query("", max_length=100),
                 country: str = Query("", max_length=100), status: Literal["draft", "finalized"] | None = None,
                 since: datetime | None = None, until: datetime | None = None,
                 offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), ctx=Depends(context)):
    auth, db = ctx
    query = db.query(ResearchReport).filter(ResearchReport.organization_id == auth.org_id,
        or_(ResearchReport.owner_id == auth.user_id, ResearchReport.grants[str(auth.user_id)].astext.in_(["viewer", "editor"])))
    if q:
        query = query.filter(ResearchReport.title.icontains(q, autoescape=True))
    for col, value in ((ResearchReport.commodity, commodity), (ResearchReport.country, country)):
        if value:
            query = query.filter(col.icontains(value, autoescape=True))
    if status:
        query = query.filter(ResearchReport.status == status)
    if since:
        query = query.filter(ResearchReport.updated_at >= since)
    if until:
        query = query.filter(ResearchReport.updated_at <= until)
    total = query.count()
    rows = query.order_by(ResearchReport.updated_at.desc(), ResearchReport.id).offset(offset).limit(limit).all()
    owners = dict(db.query(User.id, User.full_name).filter(User.id.in_({r.owner_id for r in rows})).all()) if rows else {}
    return {"total": total, "items": [{"id": r.id, "title": r.title, "commodity": r.commodity, "country": r.country,
        "status": r.status, "version": r.version, "updated_at": r.updated_at, "owner": owners.get(r.owner_id),
        "role": "owner" if r.owner_id == auth.user_id else r.grants.get(str(auth.user_id))} for r in rows]}


@router.post("", status_code=201)
def create_report(body: Create, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    titles = report_template(db, auth, body.template)
    if not body.title.strip():
        raise HTTPException(422, "A report title is required.")
    content, sources = source_material(db, auth, body.source)
    check_sources(db, auth, sources)
    sections = [{"id": str(uuid.uuid4()), "title": title, "body": "", "edited": False}
                for title in titles]
    if content:
        sections[min(3, len(sections)-1)]["body"] = content
    row = ResearchReport(organization_id=auth.org_id, owner_id=auth.user_id, title=body.title.strip(),
        commodity=body.commodity.strip(), country=body.country.strip(), template=body.template,
        status="draft", sections=sections, sources=sources, grants={}, version=1)
    db.add(row)
    db.flush()
    version_record(db, row, auth)
    audit(db, auth, "created", row)
    db.commit()
    return out(row, "owner")


@router.post("/{ident}/template", status_code=201)
def save_template(ident: uuid.UUID, body: TemplateCreate, ctx=Depends(context)):
    auth, db = ctx
    row, _ = access(db, auth, ident, write=True)
    if not body.name.strip():
        raise HTTPException(422, "Template name is required.")
    if body.share_with_organization:
        require(auth.membership, "shares.write")
        if row.owner_id != auth.user_id or not body.confirm:
            raise HTTPException(403, "Owner confirmation is required to share a template.")
    template = ResearchReportTemplate(organization_id=auth.org_id, owner_id=auth.user_id, name=body.name.strip(),
        visibility="organization" if body.share_with_organization else "private",
        sections=[s["title"] for s in row.sections])
    db.add(template)
    db.flush()
    audit(db, auth, "template_created", template)
    db.commit()
    return {"id": str(template.id), "name": template.name, "sections": template.sections}


@router.get("/{ident}")
def get_report(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    row, role = access(db, auth, ident)
    return out(row, role)


@router.put("/{ident}")
def update_report(ident: uuid.UUID, body: Update, ctx=Depends(context)):
    auth, db = ctx
    row, role = access(db, auth, ident, write=True, lock=True)
    if row.version != body.version:
        raise HTTPException(409, "A newer version exists. Reload before editing.")
    if not body.title.strip() or any(not s.title.strip() for s in body.sections):
        raise HTTPException(422, "Report and section titles are required.")
    if row.status == "finalized" and body.status != "draft":
        raise HTTPException(409, "Reopen the finalized report as a draft before editing.")
    old = {s["id"]: s for s in row.sections}
    sections = []
    for s in body.sections:
        previous = old.get(s.id)
        changed = not previous or previous["body"] != s.body or previous["title"] != s.title
        sections.append({**s.model_dump(), "edited": changed or bool(previous and previous.get("edited"))})
    if body.status == "finalized" and any(r["unknown"] for r in citation_review(sections, row.sources)):
        raise HTTPException(422, "Resolve unknown citation numbers before finalizing.")
    if body.status == "finalized" and not body.review_confirmed:
        raise HTTPException(422, "Confirm evidence review before finalizing.")
    row.title, row.commodity, row.country = body.title.strip(), body.commodity.strip(), body.country.strip()
    row.sections, row.status, row.version = sections, body.status, row.version + 1
    row.updated_at = datetime.now(UTC)
    version_record(db, row, auth)
    audit(db, auth, "finalized" if body.status == "finalized" else "updated", row)
    db.commit()
    return out(row, role)


@router.get("/{ident}/versions")
def versions(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    row, _ = access(db, auth, ident)
    versions = db.query(ResearchReportVersion).filter_by(organization_id=auth.org_id, report_id=row.id).order_by(
        ResearchReportVersion.version.desc()).all()
    for v in versions:
        check_sources(db, auth, v.snapshot.get("sources", []))
    names = dict(db.query(User.id, User.full_name).filter(User.id.in_({v.actor_id for v in versions if v.actor_id})).all())
    return [{"version": v.version, "actor_id": v.actor_id, "actor_name": names.get(v.actor_id),
             "created_at": v.created_at, "snapshot": v.snapshot}
            for v in versions]


@router.post("/{ident}/versions/{version}/restore")
def restore(ident: uuid.UUID, version: int, body: Restore, ctx=Depends(context)):
    auth, db = ctx
    row, role = access(db, auth, ident, write=True, lock=True)
    if not body or body.version != row.version:
        raise HTTPException(409, "Current version required to restore.")
    v = db.query(ResearchReportVersion).filter_by(organization_id=auth.org_id, report_id=row.id, version=version).first()
    if not v:
        raise HTTPException(404, "Version not found.")
    check_sources(db, auth, v.snapshot.get("sources", []))
    if row.grants and any(s.get("private") for s in v.snapshot["sources"]):
        raise HTTPException(409, "Revoke sharing before restoring private sources.")
    for key in ("title", "commodity", "country", "template", "sections", "sources"):
        setattr(row, key, v.snapshot[key])
    row.status, row.version, row.updated_at = "draft", row.version + 1, datetime.now(UTC)
    version_record(db, row, auth)
    audit(db, auth, "restored", row)
    db.commit()
    return out(row, role)


@router.post("/{ident}/sharing")
def share(ident: uuid.UUID, body: Grant, ctx=Depends(context)):
    auth, db = ctx
    row, role = access(db, auth, ident, write=True, owner=True, lock=True)
    require(auth.membership, "shares.write")
    if not body.confirm:
        raise HTTPException(422, "Confirm the sharing change.")
    if body.user_id == auth.user_id:
        raise HTTPException(422, "The owner already has access.")
    grants = dict(row.grants or {})
    if body.role:
        member = db.query(Membership).filter_by(organization_id=auth.org_id, user_id=body.user_id).first()
        if not member:
            raise HTTPException(404, "Workspace member not found.")
        from app.services.workspace_policy import require as require_permission
        require_permission(member, "research.read")
        if body.role == "editor":
            require_permission(member, "research.run")
        # History is visible to recipients too.
        snapshots = db.query(ResearchReportVersion.snapshot).filter_by(
            organization_id=auth.org_id, report_id=row.id).all()
        if any(s.get("private") for (snap,) in snapshots for s in snap.get("sources", [])):
            raise HTTPException(409, "Reports containing private source records cannot be shared.")
        grants[str(body.user_id)] = body.role
    else:
        grants.pop(str(body.user_id), None)
    row.grants = grants
    audit(db, auth, "sharing_changed", row)
    db.commit()
    return out(row, role)


@router.get("/{ident}/export")
def export(ident: uuid.UUID, format: Literal["pdf", "csv", "md"] = "pdf", ctx=Depends(context)):
    auth, db = ctx
    row, _ = access(db, auth, ident)
    try:
        content = pdf_report(row) if format == "pdf" else csv_report(row) if format == "csv" else markdown_report(row)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, auth, "exported", row)
    db.commit()
    return Response(content, media_type={"pdf": "application/pdf", "csv": "text/csv", "md": "text/markdown"}[format],
        headers={"Content-Disposition": f'attachment; filename="agroverse-report-{row.id}.{format}"',
                 "Cache-Control": "private, no-store"})
