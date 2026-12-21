"""Partner API v1 and organization-owned developer management."""
import csv
import io
import time
import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import Company, Product
from app.models.developer import (
    DeveloperApp,
    DeveloperKey,
    DeveloperPolicy,
    DeveloperRequest,
    SandboxResearch,
    SandboxRFQ,
)
from app.models.logistics import Shipment
from app.models.trade import RFQ
from app.services.audit import record_audit_log
from app.services.developer import (
    LIVE_SCOPES,
    SCOPES,
    PartnerContext,
    authenticate,
    bind,
    make_secret,
    now,
    record_request,
    take_window,
)
from app.services.workspace_policy import role_for

management = APIRouter(prefix="/developer", tags=["developer management"])
partner = APIRouter(prefix="/api/partner/v1", tags=["partner v1"])

class MeteredRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def wrapped(request: Request):
            start = time.perf_counter()
            status = 500
            try:
                response = await handler(request)
                status = response.status_code
                response.headers["Cache-Control"] = "no-store"
                return response
            except HTTPException as exc:
                status = exc.status_code
                raise
            except RequestValidationError:
                status = 422
                raise
            finally:
                ctx = getattr(request.state, "partner", None)
                if ctx:
                    try:
                        await run_in_threadpool(record_request, ctx, request.method + " " + self.path, status,
                                                round((time.perf_counter() - start) * 1000))
                    except Exception:
                        # A revoked/deleted key or failed audit store must not expose credentials.
                        import logging
                        logging.getLogger(__name__).warning("Partner usage recording failed")
        return wrapped

partner.route_class = MeteredRoute

class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class AppBody(Body):
    name: str = Field(min_length=2, max_length=100)

class KeyBody(Body):
    app_id: uuid.UUID
    name: str = Field(min_length=2, max_length=100)
    scopes: list[str] = Field(min_length=1, max_length=len(SCOPES))
    environment: Literal["sandbox", "live"] = "sandbox"
    expires_in_days: int = Field(default=90, ge=1, le=365)
    requests_per_minute: int | None = Field(default=None, ge=1, le=10000)

class LimitBody(Body):
    requests_per_minute: int = Field(ge=1, le=100000)

class SandboxRFQBody(Body):
    commodity: str = Field(min_length=2, max_length=100)
    quantity: float = Field(gt=0, le=1000000000, allow_inf_nan=False)
    unit: Literal["kg", "MT"] = "MT"
    destination: str = Field(min_length=2, max_length=80)

class ResearchBody(Body):
    topic: str = Field(min_length=2, max_length=100)

class Page(BaseModel):
    total: int
    limit: int
    offset: int
    synthetic: bool

class ProductItem(BaseModel):
    id: str | uuid.UUID
    title: str
    hs_code: str
    origin_country: str
    moq: str | float
    unit: str
    supplier_id: str | uuid.UUID

class ProductPage(Page):
    items: list[ProductItem]

class CompanyItem(BaseModel):
    id: str | uuid.UUID
    name: str
    country: str
    verification_status: str | None = None

class CompanyPage(Page):
    items: list[CompanyItem]

class RFQItem(BaseModel):
    id: str | uuid.UUID
    title: str | None = None
    commodity: str | None = None
    quantity: str | float
    unit: str
    destination: str
    status: str

class RFQPage(Page):
    items: list[RFQItem]

class ShipmentItem(BaseModel):
    id: str | uuid.UUID
    commodity: str
    status: str
    origin: str
    destination: str
    source: str

class ShipmentPage(Page):
    items: list[ShipmentItem]

class ResearchItem(BaseModel):
    id: str
    title: str
    status: str
    synthetic: bool = True

class ResearchPage(Page):
    items: list[ResearchItem]

class SandboxRFQResult(SandboxRFQBody):
    id: uuid.UUID
    synthetic: bool

class SandboxResearchResult(BaseModel):
    id: uuid.UUID
    status: Literal["completed"]
    synthetic: bool
    result: str

def manager(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    if role_for(auth.membership) not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace owner or admin required.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return auth, db

def audit(db, auth, action, target):
    record_audit_log(db, action="developer." + action, resource_type="developer",
                     resource_id=str(target), actor_user_id=auth.user_id, actor_org_id=auth.org_id)

def key_view(k):
    return {"id": k.id, "app_id": k.app_id, "name": k.name, "prefix": k.prefix,
            "environment": k.environment, "scopes": k.scopes, "expires_at": k.expires_at,
            "revoked_at": k.revoked_at, "last_used_at": k.last_used_at, "created_at": k.created_at,
            "requests_per_minute": k.requests_per_minute}

@management.get("")
def dashboard(ctx=Depends(manager)):
    auth, db = ctx
    policy = db.get(DeveloperPolicy, auth.org_id)
    apps = db.query(DeveloperApp).filter_by(organization_id=auth.org_id).order_by(DeveloperApp.created_at.desc()).limit(100)
    keys = db.query(DeveloperKey).filter_by(organization_id=auth.org_id).order_by(DeveloperKey.created_at.desc()).limit(200)
    return {"apps": [{"id": a.id, "name": a.name, "created_at": a.created_at} for a in apps],
            "keys": [key_view(k) for k in keys], "scopes": list(SCOPES), "live_scopes": sorted(LIVE_SCOPES),
            "live_enabled": get_settings().DEVELOPER_LIVE_KEYS_ENABLED and not auth.org.is_demo,
            "key_rpm": get_settings().DEVELOPER_KEY_REQUESTS_PER_MINUTE,
            "org_rpm": get_settings().DEVELOPER_ORG_REQUESTS_PER_MINUTE,
            "effective_org_rpm": min(policy.requests_per_minute, get_settings().DEVELOPER_ORG_REQUESTS_PER_MINUTE)
                if policy else get_settings().DEVELOPER_ORG_REQUESTS_PER_MINUTE}

@management.put("/limits")
def update_limits(body: LimitBody, ctx=Depends(manager)):
    auth, db = ctx
    if body.requests_per_minute > get_settings().DEVELOPER_ORG_REQUESTS_PER_MINUTE:
        raise HTTPException(422, "Organization limit exceeds the operator maximum.")
    stmt = insert(DeveloperPolicy).values(organization_id=auth.org_id, requests_per_minute=body.requests_per_minute)
    db.execute(stmt.on_conflict_do_update(index_elements=["organization_id"],
        set_={"requests_per_minute": body.requests_per_minute}))
    audit(db, auth, "limits_updated", auth.org_id)
    db.commit()
    return {"requests_per_minute": body.requests_per_minute}

@management.post("/apps", status_code=201)
def create_app(body: AppBody, ctx=Depends(manager)):
    auth, db = ctx
    row = DeveloperApp(organization_id=auth.org_id, name=body.name)
    db.add(row)
    db.flush()
    audit(db, auth, "app_created", row.id)
    db.commit()
    return {"id": row.id, "name": row.name}

@management.post("/keys", status_code=201)
def create_key(body: KeyBody, response: Response, ctx=Depends(manager)):
    auth, db = ctx
    scopes = sorted(set(body.scopes))
    if not set(scopes) <= set(SCOPES):
        raise HTTPException(422, "Unknown API scope.")
    if body.requests_per_minute and body.requests_per_minute > get_settings().DEVELOPER_KEY_REQUESTS_PER_MINUTE:
        raise HTTPException(422, "Key limit exceeds the operator maximum.")
    if body.environment == "live" and (not get_settings().DEVELOPER_LIVE_KEYS_ENABLED or auth.org.is_demo
                                      or not set(scopes) <= LIVE_SCOPES):
        raise HTTPException(403, "Live keys or requested live scopes are disabled.")
    if not db.query(DeveloperApp).filter_by(id=body.app_id, organization_id=auth.org_id).first():
        raise HTTPException(404, "Application not found.")
    prefix, raw, hashed = make_secret(auth.org_id, body.environment)
    row = DeveloperKey(organization_id=auth.org_id, app_id=body.app_id, created_by=auth.user_id,
                       name=body.name, prefix=prefix, secret_hash=hashed, environment=body.environment,
                       scopes=scopes, requests_per_minute=body.requests_per_minute,
                       expires_at=now() + timedelta(days=body.expires_in_days))
    db.add(row)
    db.flush()
    audit(db, auth, "key_created", row.id)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"key": key_view(row), "secret": raw}

@management.post("/keys/{key_id}/revoke")
def revoke(key_id: uuid.UUID, ctx=Depends(manager)):
    auth, db = ctx
    row = db.query(DeveloperKey).filter_by(id=key_id, organization_id=auth.org_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Key not found.")
    if not row.revoked_at:
        row.revoked_at = now()
        audit(db, auth, "key_revoked", row.id)
        db.commit()
    return {"revoked": True}

@management.put("/keys/{key_id}/limit")
def update_key_limit(key_id: uuid.UUID, body: LimitBody, ctx=Depends(manager)):
    auth, db = ctx
    if body.requests_per_minute > get_settings().DEVELOPER_KEY_REQUESTS_PER_MINUTE:
        raise HTTPException(422, "Key limit exceeds the operator maximum.")
    row = db.query(DeveloperKey).filter_by(id=key_id, organization_id=auth.org_id).with_for_update().first()
    if not row or row.revoked_at:
        raise HTTPException(404, "Active key not found.")
    row.requests_per_minute = body.requests_per_minute
    audit(db, auth, "key_limit_updated", row.id)
    db.commit()
    return key_view(row)

@management.post("/keys/{key_id}/rotate")
def rotate(key_id: uuid.UUID, response: Response, ctx=Depends(manager)):
    auth, db = ctx
    old = db.query(DeveloperKey).filter_by(id=key_id, organization_id=auth.org_id).with_for_update().first()
    if not old or old.revoked_at or old.expires_at <= now():
        raise HTTPException(404, "Active key not found.")
    if old.environment == "live" and not get_settings().DEVELOPER_LIVE_KEYS_ENABLED:
        raise HTTPException(403, "Live keys are disabled.")
    prefix, raw, hashed = make_secret(auth.org_id, old.environment)
    row = DeveloperKey(organization_id=auth.org_id, app_id=old.app_id, created_by=auth.user_id,
                       name=old.name, prefix=prefix, secret_hash=hashed, environment=old.environment,
                       scopes=old.scopes, requests_per_minute=old.requests_per_minute, expires_at=old.expires_at)
    db.add(row)
    old.revoked_at = now()
    db.flush()
    audit(db, auth, "key_rotated", old.id)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"key": key_view(row), "secret": raw}

@management.post("/apps/{app_id}/reset")
def reset(app_id: uuid.UUID, ctx=Depends(manager)):
    auth, db = ctx
    if not db.query(DeveloperApp).filter_by(id=app_id, organization_id=auth.org_id).with_for_update().first():
        raise HTTPException(404, "Application not found.")
    n = db.query(SandboxRFQ).filter_by(organization_id=auth.org_id, app_id=app_id).delete()
    db.query(SandboxResearch).filter_by(organization_id=auth.org_id, app_id=app_id).delete()
    audit(db, auth, "sandbox_reset", app_id)
    db.commit()
    return {"removed": n}

@management.get("/usage")
def usage(days: int = Query(30, ge=1, le=365), ctx=Depends(manager)):
    auth, db = ctx
    q = db.query(DeveloperRequest).filter(DeveloperRequest.organization_id == auth.org_id,
                                          DeveloperRequest.created_at >= now() - timedelta(days=days))
    rows = q.with_entities(DeveloperRequest.endpoint, DeveloperRequest.key_id, DeveloperRequest.status,
                           func.count(), func.avg(DeveloperRequest.elapsed_ms)).group_by(
        DeveloperRequest.endpoint, DeveloperRequest.key_id, DeveloperRequest.status).all()
    items = [{"endpoint": e, "key_id": k, "status": s, "count": n, "average_ms": round(float(t or 0), 2)}
             for e, k, s, n, t in rows]
    return {"days": days, "total": sum(r["count"] for r in items),
            "successful": sum(r["count"] for r in items if 200 <= r["status"] < 400),
            "failed": sum(r["count"] for r in items if r["status"] >= 400),
            "rate_limited": sum(r["count"] for r in items if r["status"] == 429), "items": items}

@management.get("/usage.csv")
def usage_csv(days: int = Query(30, ge=1, le=365), ctx=Depends(manager)):
    data = usage(days, ctx)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["endpoint", "key_id", "status", "count", "average_ms"])
    for r in data["items"]:
        writer.writerow([r[k] for k in ("endpoint", "key_id", "status", "count", "average_ms")])
    return Response(out.getvalue(), media_type="text/csv", headers={"Cache-Control": "no-store",
                    "Content-Disposition": 'attachment; filename="api-usage.csv"'})

def scoped(scope):
    def dependency(ctx: PartnerContext = Depends(authenticate)):
        if scope not in ctx.scopes:
            raise HTTPException(403, "API key lacks the required scope.")
        return ctx
    return dependency

def partner_db(ctx: PartnerContext = Depends(authenticate)):
    db = SessionLocal()
    try:
        bind(db, ctx.org_id)
        yield db
    finally:
        db.close()

SAMPLES: dict[str, list[dict[str, Any]]] = {
    "products": [{"id": "sample-rice", "title": "1121 Basmati rice", "hs_code": "100630",
                  "origin_country": "India", "moq": 20, "unit": "MT", "supplier_id": "sample-supplier"}],
    "suppliers": [{"id": "sample-supplier", "name": "Example Rice Exporter", "country": "India",
                   "verification_status": "unverified"}],
    "buyers": [{"id": "sample-buyer", "name": "Example UAE Importer", "country": "UAE"}],
    "rfqs": [{"id": "sample-rfq", "title": "Basmati rice procurement", "quantity": 20,
              "unit": "MT", "destination": "UAE", "status": "sample"}],
    "shipments": [{"id": "sample-shipment", "commodity": "Basmati rice", "status": "planned",
                   "origin": "IN", "destination": "AE", "source": "synthetic manual milestone"}],
    "research": [{"id": "sample-research", "status": "completed", "title": "Synthetic India–UAE rice example"}],
}

def page(items, limit, offset, synthetic):
    return {"items": items[offset:offset + limit], "total": len(items), "limit": limit,
            "offset": offset, "synthetic": synthetic}

def sandbox_page(query, samples, limit, offset, serialize):
    count = query.count()
    items = [serialize(row) for row in query.offset(offset).limit(limit).all()]
    if len(items) < limit:
        start = max(0, offset - count)
        items.extend(samples[start:start + limit - len(items)])
    return {"items": items, "total": count + len(samples), "limit": limit, "offset": offset, "synthetic": True}

def check_sandbox_capacity(query):
    if query.count() >= 1000:
        raise HTTPException(409, "Sandbox capacity reached. Reset the application to continue.")

# Each route has an explicit scope and only returns a deliberately limited projection.
@partner.get("/products", summary="Search agricultural products", tags=["Marketplace"], response_model=ProductPage)
def products(q: str = Query("", max_length=100), limit: int = Query(20, ge=1, le=100),
             offset: int = Query(0, ge=0, le=100000), ctx=Depends(scoped("marketplace:read")),
             db=Depends(partner_db)):
    if ctx.environment == "sandbox":
        return page([r for r in SAMPLES["products"] if q.lower() in (r["title"] + r["hs_code"]).lower()], limit, offset, True)
    query = db.query(Product).join(Company, Product.company_id == Company.id).filter(
        Product.moderation_status == "approved", Company.moderation_status == "approved",
        Product.is_demo.is_(False), Company.is_demo.is_(False))
    if q:
        query = query.filter((Product.title.ilike("%" + q + "%")) | (Product.hs_code.ilike("%" + q + "%")))
    total = query.count()
    rows = query.order_by(Product.id).offset(offset).limit(limit).all()
    return {"items": [{"id": r.id, "title": r.title, "hs_code": r.hs_code, "origin_country": r.origin_country,
                       "moq": str(r.moq), "unit": r.unit, "supplier_id": r.company_id} for r in rows],
            "total": total, "limit": limit, "offset": offset, "synthetic": False}

@partner.get("/suppliers", summary="List public suppliers", tags=["Marketplace"], response_model=CompanyPage)
def suppliers(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
              ctx=Depends(scoped("suppliers:read")), db=Depends(partner_db)):
    if ctx.environment == "sandbox":
        return page(SAMPLES["suppliers"], limit, offset, True)
    q = db.query(Company).filter(Company.moderation_status == "approved", Company.is_demo.is_(False),
                                  Company.company_type.in_(["supplier", "both"]))
    total = q.count()
    return {"items": [{"id": r.id, "name": r.display_name, "country": r.country,
                       "verification_status": r.verification_status}
                      for r in q.order_by(Company.id).offset(offset).limit(limit)],
            "total": total, "limit": limit, "offset": offset, "synthetic": False}

@partner.get("/buyers", summary="List public buyers", tags=["Marketplace"], response_model=CompanyPage)
def buyers(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
           ctx=Depends(scoped("buyers:read")), db=Depends(partner_db)):
    if ctx.environment == "sandbox":
        return page(SAMPLES["buyers"], limit, offset, True)
    q = db.query(Company).filter(Company.moderation_status == "approved", Company.is_demo.is_(False),
                                  Company.show_public_rfqs.is_(True), Company.company_type.in_(["buyer", "both"]))
    total = q.count()
    return {"items": [{"id": r.id, "name": r.display_name, "country": r.country}
                      for r in q.order_by(Company.id).offset(offset).limit(limit)],
            "total": total, "limit": limit, "offset": offset, "synthetic": False}

@partner.get("/rfqs", summary="Read organization RFQs", tags=["Trade"], response_model=RFQPage)
def rfqs(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
         ctx=Depends(scoped("rfqs:read")), db=Depends(partner_db)):
    if ctx.environment == "sandbox":
        rows = db.query(SandboxRFQ).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id).order_by(
            SandboxRFQ.created_at.desc(), SandboxRFQ.id)
        return sandbox_page(rows, SAMPLES["rfqs"], limit, offset,
                            lambda r: {"id": str(r.id), **r.payload, "status": "sample"})
    q = db.query(RFQ).filter(RFQ.buyer_org_id == ctx.org_id, RFQ.is_demo.is_(False))
    total = q.count()
    return {"items": [{"id": r.id, "title": r.title, "quantity": str(r.quantity), "unit": r.unit,
                       "destination": r.destination_country, "status": r.status}
                      for r in q.order_by(RFQ.id).offset(offset).limit(limit)],
            "total": total, "limit": limit, "offset": offset, "synthetic": False}

@partner.post("/rfqs", status_code=201, summary="Create a synthetic sandbox RFQ", tags=["Trade"], response_model=SandboxRFQResult)
def create_sandbox_rfq(body: SandboxRFQBody, idempotency_key: str = Header(min_length=8, max_length=100),
                       ctx=Depends(scoped("rfqs:write")), db=Depends(partner_db)):
    if ctx.environment != "sandbox":
        raise HTTPException(403, "Writes are only available in the sandbox.")
    db.query(DeveloperApp).filter_by(id=ctx.app_id, organization_id=ctx.org_id).with_for_update().one()
    existing = db.query(SandboxRFQ).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id)
    if not existing.filter_by(idempotency_key=idempotency_key).first():
        check_sandbox_capacity(existing)
    payload = body.model_dump()
    stmt = insert(SandboxRFQ).values(id=uuid.uuid4(), organization_id=ctx.org_id, app_id=ctx.app_id,
                                       idempotency_key=idempotency_key, payload=payload, created_at=now())
    db.execute(stmt.on_conflict_do_nothing(index_elements=["app_id", "idempotency_key"]))
    row = db.query(SandboxRFQ).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id,
                                         idempotency_key=idempotency_key).one()
    if row.payload != payload:
        raise HTTPException(409, "Idempotency key was used with a different request.")
    db.commit()
    return {"id": row.id, **row.payload, "synthetic": True}

@partner.get("/shipments", summary="Read recorded shipment milestones", tags=["Logistics"], response_model=ShipmentPage)
def shipments(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
              ctx=Depends(scoped("shipments:read")), db=Depends(partner_db)):
    if ctx.environment == "sandbox":
        return page(SAMPLES["shipments"], limit, offset, True)
    q = db.query(Shipment).filter((Shipment.buyer_org_id == ctx.org_id) | (Shipment.supplier_org_id == ctx.org_id))
    total = q.count()
    return {"items": [{"id": r.id, "commodity": r.commodity, "status": r.status, "origin": r.origin,
                       "destination": r.destination, "source": "manually recorded"}
                      for r in q.order_by(Shipment.id).offset(offset).limit(limit)],
            "total": total, "limit": limit, "offset": offset, "synthetic": False}

@partner.get("/research", summary="Read synthetic research examples", tags=["Research"], response_model=ResearchPage)
def research(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
             ctx=Depends(scoped("research:read")), db=Depends(partner_db)):
    if ctx.environment != "sandbox":
        raise HTTPException(403, "Research is available only in the sandbox.")
    rows = db.query(SandboxResearch).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id).order_by(
        SandboxResearch.created_at.desc(), SandboxResearch.id)
    return sandbox_page(rows, SAMPLES["research"], limit, offset,
                        lambda r: {"id": str(r.id), "title": r.topic, "status": "completed", "synthetic": True})

@partner.post("/research", status_code=201, summary="Run a deterministic synthetic research example",
              tags=["Research"], response_model=SandboxResearchResult)
def start_research(body: ResearchBody, idempotency_key: str = Header(min_length=8, max_length=100),
                   ctx=Depends(scoped("research:run")), db=Depends(partner_db)):
    if ctx.environment != "sandbox":
        raise HTTPException(403, "Research runs are available only in the sandbox.")
    db.query(DeveloperApp).filter_by(id=ctx.app_id, organization_id=ctx.org_id).with_for_update().one()
    existing = db.query(SandboxResearch).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id)
    if not existing.filter_by(idempotency_key=idempotency_key).first():
        check_sandbox_capacity(existing)
        take_window(db, ctx.org_id, "research", get_settings().DEVELOPER_RESEARCH_REQUESTS_PER_MINUTE,
                    int(time.time()) // 60)
    stmt = insert(SandboxResearch).values(id=uuid.uuid4(), organization_id=ctx.org_id, app_id=ctx.app_id,
                                         idempotency_key=idempotency_key, topic=body.topic, created_at=now())
    db.execute(stmt.on_conflict_do_nothing(index_elements=["app_id", "idempotency_key"]))
    row = db.query(SandboxResearch).filter_by(organization_id=ctx.org_id, app_id=ctx.app_id,
                                              idempotency_key=idempotency_key).one()
    if row.topic != body.topic:
        raise HTTPException(409, "Idempotency key was used with a different request.")
    db.commit()
    return {"id": row.id, "status": "completed", "synthetic": True,
            "result": "Synthetic example only. No external research was performed."}

@partner.get("/openapi.json", include_in_schema=False)
def public_schema(request: Request):
    schema = request.app.openapi()
    paths = {p: v for p, v in schema["paths"].items() if p.startswith("/api/partner/v1/")}
    # Include only schemas reachable from the public operations.
    components = schema.get("components", {}).get("schemas", {})
    needed = {}
    def visit(value):
        if isinstance(value, dict):
            ref = value.get("$ref", "")
            if ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[-1]
                if name not in needed and name in components:
                    needed[name] = components[name]
                    visit(components[name])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(paths)
    return JSONResponse({"openapi": schema["openapi"], "info": {"title": "AGROVERSE Partner API",
                         "version": "1.0.0"}, "paths": paths, "components": {"schemas": needed,
                         "securitySchemes": {"APIKeyHeader": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}}})

