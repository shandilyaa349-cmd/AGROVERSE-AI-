"""Source-aware catalog, prices, import review and private price alerts."""
import csv
import io
import os
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, text

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_roles
from app.models.agri_data import (
    AgriCommodity,
    DataImportJob,
    MarketPrice,
    PriceAlertEvent,
    PriceAlertRule,
    PriceRevision,
)
from app.services.agri_data import SOURCES, PriceInput, price_dict
from app.services.audit import record_audit_log
from app.services.market_workspace import COMTRADE_CODES, market_rows
from app.services.marketplace_quality import normalize_country

router = APIRouter(prefix="/agri-data", tags=["agricultural-data"])


def scope(db, auth, staff=False):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=staff)


@router.get("/catalog")
def catalog(q: str = Query("", max_length=100), category: str = Query("", max_length=60),
            offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), db=Depends(get_rls_db)):
    query = db.query(AgriCommodity)
    if q.strip():
        query = query.filter(or_(AgriCommodity.name.ilike("%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%", escape="\\"),
                                 AgriCommodity.slug.contains(q.strip(), autoescape=True),
                                 AgriCommodity.hs_code.startswith(q.strip(), autoescape=True)))
    if category:
        query = query.filter_by(category=category)
    count = query.count()
    rows = query.order_by(AgriCommodity.name).offset(offset).limit(limit).all()
    return {"total": count, "items": [{k: getattr(r, k) for k in ("slug", "name", "category", "varieties", "hs_code",
        "hs_version", "classification_status", "source_url", "description", "unit")} for r in rows]}


@router.get("/sources")
def sources():
    return [{"id": key, **{k: v for k, v in source.items() if k != "hosts"}, "checked_on": "2026-12-16"}
            for key, source in SOURCES.items()]


@router.get("/trade")
def trade(commodity: str = Query("", max_length=80), hs: str = Query("", pattern=r"^(\d{4,10})?$"),
          origin: str = Query("", max_length=2), destination: str = Query("", max_length=2),
          flow: Literal["", "import", "export"] = "", year_from: int | None = Query(None, ge=1960, le=2100),
          year_to: int | None = Query(None, ge=1960, le=2100), demo: bool = False,
          offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
          auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    try:
        origin = normalize_country(origin) if origin else ""
        destination = normalize_country(destination) if destination else ""
    except ValueError as exc:
        raise HTTPException(422, "Unsupported country.") from exc
    if year_from and year_to and year_from > year_to:
        raise HTTPException(422, "Start year must precede end year.")
    if commodity:
        item = db.get(AgriCommodity, commodity)
        if not item:
            raise HTTPException(422, "Unknown commodity.")
        hs = hs or item.hs_code
    rows = market_rows(db, org_id=auth.org_id, hs=hs, category="", origin=origin, destination=destination,
                       include_demo=demo, year_from=year_from, year_to=year_to, flow=flow, offset=offset, limit=limit + 1)
    return {"items": rows[:limit], "has_more": len(rows) > limit}


def price_query(db, auth, commodity, country, start, end, demo):
    scope(db, auth)
    q = db.query(MarketPrice).filter(or_(MarketPrice.organization_id.is_(None), MarketPrice.organization_id == auth.org_id))
    q = q.filter(MarketPrice.review_state != "needs_correction")
    if commodity:
        q = q.filter_by(commodity_slug=commodity)
    if country:
        try:
            q = q.filter_by(country=normalize_country(country))
        except ValueError as exc:
            raise HTTPException(422, "Unsupported country.") from exc
    if start:
        q = q.filter(MarketPrice.observed_on >= start)
    if end:
        q = q.filter(MarketPrice.observed_on <= end)
    if not demo:
        q = q.filter(MarketPrice.is_demo.is_(False))
    return q


@router.get("/prices")
def prices(commodity: str = Query("", max_length=80), country: str = Query("", max_length=64),
           start: date | None = None, end: date | None = None, demo: bool = False,
           offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
           auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end.")
    q = price_query(db, auth, commodity, country, start, end, demo)
    total = q.count()
    rows = q.order_by(MarketPrice.observed_on.desc(), MarketPrice.id).offset(offset).limit(limit).all()
    return {"total": total, "items": [{**price_dict(r), "stale": (date.today() - r.observed_on).days > 30} for r in rows]}


@router.get("/prices/export")
def export_prices(commodity: str = "", country: str = "", demo: bool = False,
                  auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    rows = price_query(db, auth, commodity, country, None, None, demo).filter(
        MarketPrice.export_allowed.is_(True)).order_by(MarketPrice.observed_on.desc()).limit(5000).all()
    stream = io.StringIO()
    fields = ("commodity_slug", "country", "market", "observed_on", "price", "currency", "unit", "kind", "source_id",
              "dataset_id", "source_url", "license_terms", "retrieved_at", "is_demo")
    writer = csv.writer(stream)
    writer.writerow(fields)
    for row in rows:
        values = price_dict(row)
        writer.writerow([("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v)
                         for v in (values.get(k, "") for k in fields)])
    return Response(stream.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="market-prices.csv"',
                                                                        "Cache-Control": "private, no-store"})


class ImportRequest(BaseModel):
    records: list[PriceInput] = Field(min_length=1, max_length=500)
    private: bool = True
    rights_reviewed: bool = False


class OgdRequest(BaseModel):
    commodity_slug: str = Field(max_length=80, pattern=r"^[a-z0-9-]+$")
    source_url: str = Field(max_length=500)
    license_terms: str = Field(min_length=3, max_length=300)
    rights_reviewed: bool = False
    private: bool = True
    repeat_minutes: int | None = Field(default=None, ge=60, le=43200)


class ComtradeRequest(BaseModel):
    commodity_slug: str = Field(max_length=80)
    reporter: str = Field(max_length=2)
    partner: str = Field(max_length=2)
    year: int = Field(ge=1960, le=2100)
    flow: Literal["import", "export"]
    rights_reviewed: bool = False
    export_allowed: bool = False
    broad_code_acknowledged: bool = False


class FaostatRequest(BaseModel):
    commodity_slug: str = Field(max_length=80)
    item_code: str = Field(pattern=r"^\d{1,8}$")
    records: list[dict] = Field(min_length=1, max_length=500)
    rights_reviewed: bool = False
    export_allowed: bool = False
    mapping_reviewed: bool = False
    is_demo: bool = True


@router.post("/admin/faostat-matrix", status_code=202)
def import_faostat(payload: FaostatRequest, request: Request, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    if not payload.rights_reviewed or not payload.mapping_reviewed or not db.get(AgriCommodity, payload.commodity_slug):
        raise HTTPException(422, "Review source rights and the FAOSTAT item-to-HS mapping first.")
    return queue(db, auth, {"adapter": "faostat_matrix", "private": False, "records": payload.records,
        "config": {"commodity_slug": payload.commodity_slug, "item_code": payload.item_code, "is_demo": payload.is_demo,
                   "export_allowed": payload.export_allowed}}, request)


@router.post("/admin/comtrade", status_code=202)
def import_comtrade(payload: ComtradeRequest, request: Request, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    item = db.get(AgriCommodity, payload.commodity_slug)
    if (not payload.rights_reviewed or not item or len(item.hs_code) != 6
            or (item.classification_status != "heading" and not payload.broad_code_acknowledged)
            or payload.reporter not in COMTRADE_CODES or payload.partner not in COMTRADE_CODES
            or payload.reporter == payload.partner or payload.year > date.today().year):
        raise HTTPException(422, "Review source rights, use a supported country pair and a reviewed six-digit classification.")
    return queue(db, auth, {"adapter": "comtrade", "private": False, "config": {
        "commodity_slug": item.slug, "hs": item.hs_code, "reporter": payload.reporter, "partner": payload.partner,
        "year": payload.year, "flow": payload.flow, "export_allowed": payload.export_allowed}}, request)


def queue(db, auth, payload, request, repeat_minutes=None):
    if repeat_minutes:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "agri-schedule:" + str(auth.org_id)})
        if db.query(DataImportJob.id).filter_by(organization_id=auth.org_id, payload=payload).filter(
                DataImportJob.repeat_minutes.is_not(None), DataImportJob.status.in_(["queued", "running"])).first():
            raise HTTPException(409, "This import schedule already exists.")
    job = DataImportJob(organization_id=auth.org_id, actor_id=auth.user_id, payload=payload, repeat_minutes=repeat_minutes)
    db.add(job)
    db.flush()
    record_audit_log(db, action="agri.import_queued", resource_type="agri_data_import_job", resource_id=str(job.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return {"id": str(job.id), "status": job.status}


@router.post("/admin/imports", status_code=202)
def import_prices(payload: ImportRequest, request: Request, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    if not payload.rights_reviewed:
        raise HTTPException(422, "Confirm source rights and data quality before importing.")
    scope(db, auth, staff=True)
    try:
        for item in payload.records:
            item.check_source()
            normalize_country(item.country)
            if not db.get(AgriCommodity, item.commodity_slug):
                raise ValueError("Unknown commodity.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return queue(db, auth, {"adapter": "manual", "private": payload.private,
                           "records": [r.model_dump(mode="json") for r in payload.records]}, request)


@router.post("/admin/agmarknet", status_code=202)
def import_ogd(payload: OgdRequest, request: Request, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    if not payload.rights_reviewed or not os.getenv("AGMARKNET_OGD_API_KEY") or not os.getenv("AGMARKNET_OGD_RESOURCE_ID"):
        raise HTTPException(422, "Configure the OGD resource and key, and confirm its terms first.")
    scope(db, auth, staff=True)
    if not db.get(AgriCommodity, payload.commodity_slug):
        raise HTTPException(422, "Unknown commodity.")
    try:
        PriceInput(commodity_slug=payload.commodity_slug, country="IN", market="validation", observed_on=date.today(),
            price=Decimal(1), currency="INR", unit="quintal", source_id="agmarknet", dataset_id="validation",
            source_url=payload.source_url, license_terms=payload.license_terms).check_source()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return queue(db, auth, {"adapter": "agmarknet", "private": payload.private, "config": {
        "commodity_slug": payload.commodity_slug, "resource_id": os.getenv("AGMARKNET_OGD_RESOURCE_ID"),
        "source_url": payload.source_url, "license_terms": payload.license_terms}}, request, payload.repeat_minutes)


@router.get("/admin/imports")
def import_jobs(auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth)
    rows = db.query(DataImportJob).filter_by(organization_id=auth.org_id).order_by(DataImportJob.created_at.desc()).limit(100).all()
    return [{"id": str(r.id), "status": r.status, "attempts": r.attempts, "result": r.result,
             "repeat_minutes": r.repeat_minutes, "paused": r.paused, "next_attempt_at": r.next_attempt_at,
             "created_at": r.created_at, "completed_at": r.completed_at} for r in rows]


class JobUpdate(BaseModel):
    paused: bool


@router.patch("/admin/imports/{job_id}")
def pause_import(job_id: uuid.UUID, payload: JobUpdate, request: Request,
                 auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    job = db.query(DataImportJob).filter_by(id=job_id, organization_id=auth.org_id).with_for_update().first()
    if not job or not job.repeat_minutes:
        raise HTTPException(404, "Scheduled import not found.")
    job.paused = payload.paused
    record_audit_log(db, action="agri.import_schedule_updated", resource_type="agri_data_import_job",
        resource_id=str(job.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request,
        metadata={"paused": job.paused})
    db.commit()
    return {"paused": job.paused}


@router.post("/admin/imports/{job_id}/retry", status_code=202)
def retry_import(job_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    job = db.query(DataImportJob).filter_by(id=job_id, organization_id=auth.org_id).with_for_update().first()
    if not job or job.status != "failed":
        raise HTTPException(404, "Failed import not found.")
    job.status, job.attempts, job.paused, job.next_attempt_at, job.lease_until = "queued", 0, False, datetime.now(UTC), None
    record_audit_log(db, action="agri.import_retried", resource_type="agri_data_import_job", resource_id=str(job.id),
        actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return {"status": "queued"}


class AlertInput(BaseModel):
    commodity_slug: str = Field(max_length=80)
    threshold: Decimal = Field(gt=0, le=1000, decimal_places=2)


class AlertUpdate(BaseModel):
    paused: bool


@router.post("/alerts", status_code=201)
def create_alert(payload: AlertInput, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    if not db.get(AgriCommodity, payload.commodity_slug):
        raise HTTPException(422, "Unknown commodity.")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": "price-alert:" + str(auth.user_id)})
    if db.query(PriceAlertRule).filter_by(user_id=auth.user_id, organization_id=auth.org_id).count() >= 20:
        raise HTTPException(429, "Maximum of 20 price alerts.")
    if db.query(PriceAlertRule).filter_by(user_id=auth.user_id, organization_id=auth.org_id,
            commodity_slug=payload.commodity_slug, threshold=payload.threshold).first():
        raise HTTPException(409, "This alert already exists.")
    row = PriceAlertRule(user_id=auth.user_id, organization_id=auth.org_id, **payload.model_dump())
    db.add(row)
    db.commit()
    return {"id": str(row.id)}


@router.get("/alerts")
def list_alerts(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    rules = db.query(PriceAlertRule).filter_by(user_id=auth.user_id, organization_id=auth.org_id).all()
    events = db.query(PriceAlertEvent).join(PriceAlertRule).filter(PriceAlertRule.user_id == auth.user_id,
        PriceAlertRule.organization_id == auth.org_id).order_by(PriceAlertEvent.created_at.desc()).limit(100).all()
    return {"rules": [{"id": str(r.id), "commodity_slug": r.commodity_slug, "threshold": str(r.threshold), "paused": r.paused} for r in rules],
            "events": [{"id": str(e.id), "rule_id": str(e.rule_id), "change_percent": str(e.change_percent),
                        "created_at": e.created_at, "price_id": str(e.price_id)} for e in events]}


@router.patch("/alerts/{alert_id}")
def update_alert(alert_id: uuid.UUID, payload: AlertUpdate, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    row = db.query(PriceAlertRule).filter_by(id=alert_id, user_id=auth.user_id, organization_id=auth.org_id).first()
    if not row:
        raise HTTPException(404, "Alert not found.")
    row.paused = payload.paused
    db.commit()
    return {"paused": row.paused}


@router.delete("/alerts/{alert_id}", status_code=204)
def delete_alert(alert_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    row = db.query(PriceAlertRule).filter_by(id=alert_id, user_id=auth.user_id, organization_id=auth.org_id).first()
    if not row:
        raise HTTPException(404, "Alert not found.")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/quality")
def quality(auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    rows = db.query(MarketPrice).filter(or_(MarketPrice.organization_id.is_(None),
        MarketPrice.organization_id == auth.org_id)).order_by(MarketPrice.retrieved_at.desc()).limit(500).all()
    return {"items": [{**price_dict(r), "review_state": r.review_state} for r in rows
                      if (r.flags or (date.today() - r.observed_on).days > 30) and r.review_state == "pending"]}


class ReviewInput(BaseModel):
    decision: Literal["accepted", "needs_correction"]
    note: str = Field(min_length=5, max_length=1000)


@router.post("/admin/prices/{price_id}/review")
def review_price(price_id: uuid.UUID, payload: ReviewInput, request: Request,
                 auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    row = db.query(MarketPrice).filter(MarketPrice.id == price_id, or_(MarketPrice.organization_id.is_(None),
        MarketPrice.organization_id == auth.org_id)).with_for_update().first()
    if not row:
        raise HTTPException(404, "Price not found.")
    row.review_state, row.review_note = payload.decision, payload.note
    row.reviewed_by, row.reviewed_at = auth.user_id, datetime.now(UTC)
    record_audit_log(db, action="agri.price_reviewed", resource_type="market_price", resource_id=str(row.id),
        actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request, metadata={"decision": payload.decision})
    db.commit()
    return {"review_state": row.review_state}


@router.get("/admin/prices/{price_id}/revisions")
def revisions(price_id: uuid.UUID, auth: AuthContext = Depends(require_roles("admin")), db=Depends(get_rls_db)):
    scope(db, auth, staff=True)
    if not db.query(MarketPrice.id).filter(MarketPrice.id == price_id, or_(MarketPrice.organization_id.is_(None),
            MarketPrice.organization_id == auth.org_id)).first():
        raise HTTPException(404, "Price not found.")
    return [{"revision": r.revision, "snapshot": r.snapshot, "created_at": r.created_at}
            for r in db.query(PriceRevision).filter_by(price_id=price_id).order_by(PriceRevision.revision.desc()).all()]
