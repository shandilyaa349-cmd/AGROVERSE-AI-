"""Organization-scoped business intelligence and local scheduled summaries."""
import csv
import uuid
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert

from app.core.security import get_current_auth, get_rls_db
from app.models.business_intelligence import BIArtifact
from app.models.intelligence import ResearchJob
from app.models.marketplace import Company
from app.models.trade import RFQ, OrderRecord, Quote
from app.services.audit import record_audit_log
from app.services.business_intelligence import (
    WIDGETS,
    Filters,
    access,
    dashboard,
    queries,
    record_page,
    supplier_profiles,
)
from app.services.research_reports import pdf_report
from app.services.workspace_policy import permits, require

router = APIRouter(prefix="/business-intelligence", tags=["Business intelligence"])


def context(response: Response, auth=Depends(get_current_auth), db=Depends(get_rls_db)):
    response.headers["Cache-Control"] = "private, no-store"
    access(auth.membership)
    return auth, db


def filters(start: date | None = None, end: date | None = None, commodity: str = Query("", max_length=80),
            supplier: uuid.UUID | None = None, buyer: uuid.UUID | None = None,
            origin: str = Query("", max_length=80), destination: str = Query("", max_length=80),
            order_status: str = Query("", max_length=30), rfq_status: str = Query("", max_length=30),
            include_demo: bool = False):
    data: dict[str, object] = dict(commodity=commodity, supplier=supplier, buyer=buyer, origin=origin, destination=destination,
                order_status=order_status, rfq_status=rfq_status, include_demo=include_demo)
    if start is not None:
        data["start"] = start
    if end is not None:
        data["end"] = end
    try:
        return Filters.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid reporting filters.") from exc


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class View(Input):
    name: str = Field(min_length=2, max_length=160)
    visibility: Literal["private", "organization"] = "private"
    filters: Filters = Field(default_factory=Filters)
    widgets: list[str] = Field(default_factory=lambda: list(WIDGETS), min_length=1, max_length=len(WIDGETS))

    @model_validator(mode="after")
    def valid_widgets(self):
        if len(set(self.widgets)) != len(self.widgets) or any(w not in WIDGETS for w in self.widgets):
            raise ValueError("Unknown or duplicate widget.")
        return self


class Schedule(Input):
    name: str = Field(min_length=2, max_length=160)
    cadence: Literal["weekly", "every_30_days"] = "weekly"
    insight: Literal["procurement", "suppliers", "trade_lanes", "documents"] = "procurement"
    window_days: int = Field(default=7, ge=1, le=367)
    filters: Filters = Field(default_factory=Filters)


class State(Input):
    status: Literal["active", "paused"]


class Acknowledge(Input):
    key: str = Field(min_length=1, max_length=120)
    filters: Filters = Field(default_factory=Filters)


class Report(Input):
    title: str = Field(min_length=3, max_length=200)
    filters: Filters


def audit(db, auth, action, ident):
    record_audit_log(db, action="bi." + action, resource_type="business_intelligence", resource_id=str(ident),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id)


def artifact(row):
    return {"id": str(row.id), "name": row.name, "visibility": row.visibility, "status": row.status,
            "data": row.data, "next_at": row.next_at, "created_at": row.created_at, "updated_at": row.updated_at}


def owned(db, auth, ident, kind, lock=False):
    q = db.query(BIArtifact).filter_by(id=ident, organization_id=auth.org_id, kind=kind, user_id=auth.user_id)
    row = (q.with_for_update() if lock else q).first()
    if not row:
        raise HTTPException(404, "Item not found.")
    return row


def share_permission(auth, visibility):
    if visibility == "organization":
        require(auth.membership, "workspace.manage")


@router.get("")
def overview(f=Depends(filters), ctx=Depends(context)):
    auth, db = ctx
    return dashboard(db, auth.org_id, auth.user_id, auth.membership, f)


@router.get("/suppliers")
def suppliers(offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
              f=Depends(filters), ctx=Depends(context)):
    auth, db = ctx
    return supplier_profiles(db, auth.org_id, auth.membership, f, offset, limit)


@router.get("/parties")
def parties(ctx=Depends(context)):
    auth, db = ctx
    # Scope choices to the caller's recorded transactions.
    rfqs, quotes, orders = queries(db, auth.org_id, Filters())
    buyers = rfqs.with_entities(RFQ.buyer_org_id).union(orders.with_entities(OrderRecord.buyer_org_id)).subquery()
    sellers = quotes.with_entities(Quote.supplier_org_id).union(orders.with_entities(OrderRecord.supplier_org_id)).subquery()
    def options(ids):
        values = [r[0] for r in db.query(ids.c[0]).order_by(ids.c[0]).limit(100).all()]
        names = dict(db.query(Company.organization_id, Company.display_name).filter(Company.organization_id.in_(values)).all())
        return [{"id": str(v), "name": names.get(v) or str(v)} for v in values]
    return {"buyers": options(buyers), "suppliers": options(sellers)}


@router.get("/records/{kind}")
def records(kind: Literal["rfqs", "quotations", "orders"], offset: int = Query(0, ge=0),
            limit: int = Query(25, ge=1, le=100), f=Depends(filters), ctx=Depends(context)):
    auth, db = ctx
    return record_page(db, auth.org_id, auth.membership, f, kind, offset, limit)


@router.get("/views")
def views(ctx=Depends(context)):
    auth, db = ctx
    rows = db.query(BIArtifact).filter_by(organization_id=auth.org_id, kind="view").filter(
        or_(BIArtifact.user_id == auth.user_id, BIArtifact.visibility == "organization")
    ).order_by(BIArtifact.updated_at.desc()).limit(100).all()
    return [{**artifact(r), "can_edit": r.user_id == auth.user_id} for r in rows]


@router.post("/views", status_code=201)
def create_view(body: View, ctx=Depends(context)):
    auth, db = ctx
    share_permission(auth, body.visibility)
    row = BIArtifact(organization_id=auth.org_id, user_id=auth.user_id, kind="view", key=str(uuid.uuid4()),
                     name=body.name.strip(), visibility=body.visibility, data=body.model_dump(mode="json"))
    db.add(row)
    db.flush()
    audit(db, auth, "view_created", row.id)
    db.commit()
    return artifact(row)


@router.put("/views/{ident}")
def update_view(ident: uuid.UUID, body: View, ctx=Depends(context)):
    auth, db = ctx
    row = owned(db, auth, ident, "view", True)
    share_permission(auth, row.visibility)
    share_permission(auth, body.visibility)
    row.name, row.visibility, row.data = body.name.strip(), body.visibility, body.model_dump(mode="json")
    audit(db, auth, "view_updated", row.id)
    db.commit()
    return artifact(row)


@router.delete("/views/{ident}", status_code=204)
def delete_view(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    row = owned(db, auth, ident, "view", True)
    share_permission(auth, row.visibility)
    audit(db, auth, "view_deleted", row.id)
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.post("/alerts/ack", status_code=204)
def acknowledge(body: Acknowledge, ctx=Depends(context)):
    auth, db = ctx
    data = dashboard(db, auth.org_id, auth.user_id, auth.membership, body.filters, financial=False)
    if body.key not in {a["key"] for a in data["alerts"]}:
        raise HTTPException(404, "Alert is no longer available.")
    db.execute(insert(BIArtifact).values(id=uuid.uuid4(), organization_id=auth.org_id, user_id=auth.user_id,
        kind="alert", key=body.key, name="Acknowledged alert", status="acknowledged", visibility="private", data={}
    ).on_conflict_do_nothing(constraint="uq_bi_artifact_key"))
    db.commit()
    return Response(status_code=204)


@router.get("/schedules")
def schedules(ctx=Depends(context)):
    auth, db = ctx
    rows = db.query(BIArtifact).filter_by(organization_id=auth.org_id, user_id=auth.user_id).filter(
        BIArtifact.kind.in_(["schedule", "run"])).order_by(BIArtifact.created_at.desc()).limit(100).all()
    job_ids = [uuid.UUID(r.data["job_id"]) for r in rows if r.kind == "run" and r.data.get("job_id")]
    jobs = {str(j.id): j for j in db.query(ResearchJob).filter(ResearchJob.id.in_(job_ids),
        ResearchJob.organization_id == auth.org_id, ResearchJob.requested_by_user_id == auth.user_id).all()}
    result = []
    for r in rows:
        if not all(permits(auth.membership, p) for p in r.data.get("required", [])):
            continue
        item = {"kind": r.kind, **artifact(r)}
        if r.kind == "run":
            job = jobs.get(r.data.get("job_id"))
            item["status"] = job.status if job else "unavailable"
        result.append(item)
    return result


@router.post("/schedules", status_code=201)
def create_schedule(body: Schedule, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    if body.insight == "documents":
        require(auth.membership, "documents.read")
    interval = 10080 if body.cadence == "weekly" else 43200
    row = BIArtifact(organization_id=auth.org_id, user_id=auth.user_id, kind="schedule", key=str(uuid.uuid4()),
        name=body.name.strip(), data=body.model_dump(mode="json"), interval_minutes=interval,
        next_at=datetime.now(UTC) + timedelta(minutes=interval))
    db.add(row)
    db.flush()
    audit(db, auth, "schedule_created", row.id)
    db.commit()
    return artifact(row)


@router.patch("/schedules/{ident}")
def change_schedule(ident: uuid.UUID, body: State, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = owned(db, auth, ident, "schedule", True)
    row.status = body.status
    if body.status == "active":
        row.next_at = datetime.now(UTC) + timedelta(minutes=row.interval_minutes)
    audit(db, auth, "schedule_changed", row.id)
    db.commit()
    return artifact(row)


@router.delete("/schedules/{ident}", status_code=204)
def delete_schedule(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = owned(db, auth, ident, "schedule", True)
    audit(db, auth, "schedule_deleted", row.id)
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.post("/runs/{ident}/{action}")
def control_run(ident: uuid.UUID, action: Literal["cancel", "retry"], ctx=Depends(context)):
    from app.core.state_machine import apply_state_transition

    auth, db = ctx
    require(auth.membership, "research.run")
    run = owned(db, auth, ident, "run")
    job = db.query(ResearchJob).filter_by(id=uuid.UUID(run.data["job_id"]), organization_id=auth.org_id,
        requested_by_user_id=auth.user_id, job_type="bi_summary").with_for_update().first()
    if not job:
        raise HTTPException(404, "Summary job not found.")
    if action == "cancel":
        if job.status not in {"queued", "running"}:
            raise HTTPException(409, "This summary is already finished.")
        job.cancel_requested = True
    else:
        if job.status not in {"failed", "cancelled"}:
            raise HTTPException(409, "Only failed or canceled summaries can be retried.")
        schedule = db.query(BIArtifact).filter_by(id=uuid.UUID(run.data["schedule_id"]),
            organization_id=auth.org_id, user_id=auth.user_id, kind="schedule", status="active").first()
        if not schedule:
            raise HTTPException(409, "Resume the schedule before retrying.")
        apply_state_transition(db, job, "status", "queued", workflow="ask_job", actor_role=auth.role,
            resource_type="research_job", resource_id=job.id, actor_user_id=auth.user_id,
            actor_org_id=auth.org_id, metadata={"trigger": "bi_retry"})
        job.cancel_requested, job.execution_attempts, job.next_attempt_at = False, 0, None
        job.error_message, job.completed_at = None, None
        run.status = "active"
    audit(db, auth, "run_" + action, run.id)
    db.commit()
    return {"status": job.status, "cancel_requested": job.cancel_requested}


def report_sections(data):
    source_numbers = {s["url"]: s["number"] for s in report_sources(data) if s.get("url")}
    trade_lines = [f"{r['reporter']} / {r['partner']} · {r['flow']} · {r['year']} · {r.get('value_usd')} USD "
                   f"· {r.get('quantity')} {r.get('unit') or ''} · {r['source']} · retrieved {r['retrieved_at']}" +
                   (f" [{source_numbers[r['source_url']]}]" if r.get("source_url") else "")
                   for r in data["external_trade"]]
    if data.get("restricted_trade_count"):
        trade_lines.append(f"{data['restricted_trade_count']} observations excluded pending redistribution permission.")
    return [{"title": "Reporting scope", "body": str(data["filters"]) + "\nGenerated " + data["generated_at"]},
            {"title": "Procurement metrics", "body": "\n".join(f"{k}: {v}" for k, v in data["metrics"].items()) + " [1]"},
            {"title": "Weekly RFQs", "body": "\n".join(f"{r['week']}: {r['rfqs']}" for r in data["trend"]) or "No observations."},
            {"title": "Recorded quantities", "body": "\n".join(
                f"{r['commodity']}: {r['quantity']} {r['unit']} (n={r['observations']})" for r in data["volume"]
            ) or "No observations."},
            {"title": "Supplier performance", "body": "First 50 supplier profiles. " + "\n".join(
                f"{r['name']} · {r['verification_status'] or 'unknown'} · response hours {r['response_hours']} "
                f"(n={r['response_observations']}) · accepted {r['accepted_quotations']}/{r['quotation_observations']} "
                f"· delivered {r['delivered_orders']}/{r['orders']} · on-time {r['on_time_pct']}% "
                f"(n={r['delivery_observations']}) · document checks {r['verified_documents']}/{r['document_observations']} "
                f"· quantity issues {r['recorded_quantity_issues']}" for r in data.get("supplier_profiles", [])
            )},
            {"title": "External trade observations", "body": "\n".join(trade_lines) or "No redistributable external observations."},
            {"title": "Definitions and limitations", "body": "\n".join(f"{k}: {v}" for k, v in data["definitions"].items())
             + "\nCounts reflect authorized records and current recorded statuses. Missing values are unavailable."}]


def add_supplier_profiles(data, db, auth, filters):
    data["supplier_profiles"] = supplier_profiles(db, auth.org_id, auth.membership, filters, limit=50)["items"]


def exportable_data(data):
    # Source records must explicitly permit redistribution into reports and downloads.
    rows = data["external_trade"]
    return {**data, "external_trade": [r for r in rows if r.get("export_allowed") is True],
            "restricted_trade_count": sum(r.get("export_allowed") is not True for r in rows)}


def report_sources(data):
    sources = [{"number": 1, "title": "Authorized workspace metrics", "source_type": "bi_snapshot",
                "private": True, "url": "/business-intelligence", "retrieved_at": data["generated_at"]}]
    seen = set()
    for row in data["external_trade"]:
        url = row.get("source_url")
        if url and url not in seen:
            seen.add(url)
            sources.append({"number": len(sources) + 1, "title": row["source"], "source_type": "external_trade",
                            "url": url, "retrieved_at": row["retrieved_at"]})
    return sources


@router.post("/reports", status_code=201)
def save_report(body: Report, ctx=Depends(context)):
    from app.api.v1.research_reports import audit as report_audit
    from app.api.v1.research_reports import out, version_record
    from app.models.research_report import ResearchReport

    auth, db = ctx
    require(auth.membership, "research.run")
    # Financial data is excluded from shareable reports even for billing administrators.
    data = exportable_data(dashboard(db, auth.org_id, auth.user_id, auth.membership, body.filters, financial=False))
    add_supplier_profiles(data, db, auth, body.filters)
    sections = [{"id": str(uuid.uuid4()), "title": s["title"], "body": s["body"], "edited": False}
                for s in report_sections(data)]
    sources = report_sources(data)
    sources[0]["required"] = [p for p in ("documents.read", "research.read") if permits(auth.membership, p)]
    row = ResearchReport(organization_id=auth.org_id, owner_id=auth.user_id, title=body.title.strip(),
        commodity=body.filters.commodity, country=body.filters.destination, template="market", status="draft",
        sections=sections, sources=sources, grants={}, version=1)
    db.add(row)
    db.flush()
    version_record(db, row, auth)
    report_audit(db, auth, "created", row)
    db.commit()
    return out(row, "owner")


@router.get("/export")
def export(format: Literal["csv", "pdf"] = "csv", f=Depends(filters), ctx=Depends(context)):
    auth, db = ctx
    data = exportable_data(dashboard(db, auth.org_id, auth.user_id, auth.membership, f))
    add_supplier_profiles(data, db, auth, f)
    if format == "pdf":
        report = SimpleNamespace(title="Business intelligence summary", created_at=datetime.now(UTC), version=1,
            status="Recorded data", sections=report_sections(data) + [{"title": "Financial activity",
                "body": str(data["financial"])}], sources=report_sources(data))
        content, media = pdf_report(report), "application/pdf"
    else:
        stream = StringIO(newline="")
        writer = csv.writer(stream)
        def safe(value):
            text = "" if value is None else str(value)
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text
        writer.writerow(["Start UTC", "End UTC", "Metric", "Value", "Definition"])
        if data["restricted_trade_count"]:
            writer.writerow([f.start, f.end, "Restricted external observations", data["restricted_trade_count"],
                             "Excluded from export pending source permission"])
        for key, value in data["metrics"].items():
            writer.writerow([f.start, f.end, key, safe(value), safe(data["definitions"].get(key))])
        for row in data["financial"]["order_values"] or []:
            writer.writerow([f.start, f.end, safe("Agreed order value " + row["currency"] + " " + row["commodity"]), safe(row["amount"]),
                             "Recorded order value, not collected revenue"])
        for row in data["volume"]:
            writer.writerow([f.start, f.end, safe("Volume " + row["commodity"]), safe(row["quantity"]), safe(row["unit"])])
        for row in data["trend"]:
            writer.writerow([f.start, f.end, "RFQs week " + row["week"], row["rfqs"], "Created in UTC week"])
        for row in data["supplier_profiles"]:
            for key in ("response_hours", "response_observations", "accepted_quotations", "quotation_observations",
                        "orders", "delivered_orders", "on_time_pct", "delivery_observations", "document_observations",
                        "verified_documents", "recorded_quantity_issues", "verification_status"):
                writer.writerow([f.start, f.end, safe("Supplier " + row["name"] + " " + key), safe(row[key]),
                                 "First 50 authorized supplier profiles"])
        for row in data["external_trade"]:
            writer.writerow([f.start, f.end, safe(f"External trade {row['reporter']} / {row['partner']} {row['year']}"),
                safe(row.get("value_usd")), safe(f"USD · {row['source']} · {row.get('source_url') or ''} · retrieved {row['retrieved_at']}")])
        for kind in ("logistics_costs", "paid_invoices", "ai_costs"):
            for row in data["financial"][kind] or []:
                unit_label = " (minor units)" if kind == "paid_invoices" else ""
                writer.writerow([f.start, f.end, safe(kind + " " + row["currency"] + unit_label),
                    safe(row.get("amount", row.get("amount_minor", row.get("estimated")))),
                    safe("Simulated" if row.get("simulated") else row.get("basis") or "Recorded or estimated as labeled")])
        content, media = stream.getvalue(), "text/csv"
    audit(db, auth, "exported", format)
    db.commit()
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="agroverse-bi.{format}"',
                             "Cache-Control": "private, no-store"})
