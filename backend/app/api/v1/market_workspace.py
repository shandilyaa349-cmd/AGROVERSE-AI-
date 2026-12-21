"""Organization-scoped market research workspace."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.categories import AGRI_CATEGORIES
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import MarketWorkspaceEntry, ResearchJob
from app.services.market_workspace import (
    COMTRADE_CODES,
    DISCLAIMER,
    compliance_references,
    export_report,
    fetch_public_preview,
    market_rows,
    research_snapshot,
)
from app.trade_ai.taxonomy import is_agricultural_hs_code

router = APIRouter(prefix="/market-workspace", tags=["market-workspace"])
COMMODITY_CATEGORIES = {"basmati": "rice", "rice": "rice", "wheat": "grains", "turmeric": "spices"}
COMMODITY_CODES = {"basmati": "100630", "rice": "1006", "wheat": "1001", "turmeric": "091030"}


class MarketScope(BaseModel):
    commodity: str = Field(default="", max_length=64, pattern=r"^[a-z0-9_ -]*$")
    hs: str = Field(default="", pattern=r"^(\d{4,10})?$")
    origin: str = Field(default="", pattern=r"^([A-Z]{2})?$")
    destination: str = Field(default="", pattern=r"^([A-Z]{2})?$")
    include_demo: bool = False

    @field_validator("origin", "destination", mode="before")
    @classmethod
    def uppercase_country(cls, value):
        return str(value or "").strip().upper()

    @model_validator(mode="after")
    def validate_commodity(self):
        if self.hs and not is_agricultural_hs_code(self.hs):
            raise ValueError("HS code is outside the agricultural scope.")
        if self.commodity and self.commodity not in COMMODITY_CATEGORIES:
            category = self.commodity.removeprefix("category_")
            if not self.commodity.startswith("category_") or category not in AGRI_CATEGORIES:
                raise ValueError("Unknown agricultural commodity category.")
            rule = AGRI_CATEGORIES[category]
            if self.hs and (not self.hs.startswith(rule.hs_prefixes) or
                            any(self.hs.startswith(p) for p in rule.excluded_hs_prefixes)):
                raise ValueError("HS code does not match the selected category.")
        elif self.commodity and not self.hs.startswith(COMMODITY_CODES[self.commodity]):
            raise ValueError("HS code does not match the selected commodity.")
        return self


class PreviewRequest(BaseModel):
    scope: MarketScope
    year: int = Field(ge=1960, le=2100)


class SaveEntry(BaseModel):
    kind: Literal["lane", "report"]
    title: str = Field(min_length=3, max_length=200)
    scope: MarketScope
    job_id: uuid.UUID | None = None
    price_commodity: str | None = Field(default=None, max_length=80)


def tenant_db(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Session:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return db


def view(db: Session, org_id: uuid.UUID, scope: MarketScope) -> dict:
    category = COMMODITY_CATEGORIES.get(scope.commodity, scope.commodity.removeprefix("category_"))
    # Unknown commodity labels cannot safely identify a dataset.
    if scope.commodity and not category and not scope.hs:
        rows = []
    else:
        rows = market_rows(db, org_id=org_id, hs=scope.hs, category=category, origin=scope.origin,
                           destination=scope.destination, include_demo=scope.include_demo)
    previews = (
        db.query(MarketWorkspaceEntry)
        .filter(MarketWorkspaceEntry.organization_id == org_id, MarketWorkspaceEntry.kind == "preview")
        .order_by(MarketWorkspaceEntry.created_at.desc()).limit(100).all()
    )
    seen = set()
    for entry in previews:
        data = entry.data
        if (data.get("status") != "ok" or not scope.hs or not scope.origin or not scope.destination
                or data.get("hs") != scope.hs or data.get("origin") != scope.origin
                or data.get("destination") != scope.destination or data.get("year") in seen):
            continue
        seen.add(data.get("year"))
        rows.extend(data.get("rows", []))
    return {"filters": scope.model_dump(), "rows": rows,
            "compliance": compliance_references(scope.commodity, scope.hs, scope.origin, scope.destination),
            "disclaimer": DISCLAIMER, "row_limit": 300}


@router.get("")
def get_market(
    commodity: str = Query(default="", max_length=64, pattern=r"^[a-z0-9_ -]*$"),
    hs: str = Query(default="", pattern=r"^(\d{4,10})?$"),
    origin: str = Query(default="", pattern=r"^([A-Z]{2})?$"),
    destination: str = Query(default="", pattern=r"^([A-Z]{2})?$"),
    include_demo: bool = False,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(tenant_db),
) -> dict:
    try:
        scope = MarketScope(commodity=commodity, hs=hs, origin=origin, destination=destination, include_demo=include_demo)
    except ValidationError as exc:
        raise HTTPException(422, "Commodity and HS code do not match.") from exc
    return view(db, auth.org_id, scope)


@router.post("/preview")
def public_preview(payload: PreviewRequest, auth: AuthContext = Depends(get_current_auth),
                   db: Session = Depends(tenant_db)) -> dict:
    scope = payload.scope
    if (len(scope.hs) != 6 or scope.origin not in COMTRADE_CODES or scope.destination not in COMTRADE_CODES
            or scope.origin == scope.destination or payload.year > datetime.now(UTC).year):
        raise HTTPException(422, "Preview requires a six-digit HS code, distinct supported countries and a past or current year.")
    # Serialize requests per organization and record attempts, including failures.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "market-preview:" + str(auth.org_id)})
    recent = (db.query(MarketWorkspaceEntry)
              .filter(MarketWorkspaceEntry.organization_id == auth.org_id, MarketWorkspaceEntry.kind == "preview",
                      MarketWorkspaceEntry.created_at >= datetime.now(UTC) - timedelta(hours=24))
              .order_by(MarketWorkspaceEntry.created_at.desc()).all())
    key = {"hs": scope.hs, "origin": scope.origin, "destination": scope.destination, "year": payload.year}
    for entry in recent:
        if entry.data.get("status") == "ok" and all(entry.data.get(k) == v for k, v in key.items()):
            return {"status": "cached", "count": len(entry.data.get("rows", []))}
    if sum(e.created_at >= datetime.now(UTC) - timedelta(hours=1) for e in recent) >= 6:
        raise HTTPException(429, "Public preview limit reached. Try again in an hour.")
    entry = MarketWorkspaceEntry(organization_id=auth.org_id, created_by=auth.user_id, kind="preview",
                                 title="UN Comtrade preview", data={**key, "status": "pending"})
    db.add(entry)
    db.commit()
    try:
        rows = fetch_public_preview(hs=scope.hs, origin=scope.origin, destination=scope.destination, year=payload.year)
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        entry.data = {**key, "status": "failed"}
        db.commit()
        raise HTTPException(502, "UN Comtrade public preview is unavailable or returned an invalid response.") from exc
    entry.data = {**key, "status": "ok", "rows": rows}
    db.commit()
    return {"status": "ok", "count": len(rows)}


@router.get("/entries")
def list_entries(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(tenant_db)) -> list[dict]:
    from app.services.workspace_policy import require

    require(auth.membership, "research.read")
    entries = (db.query(MarketWorkspaceEntry)
               .filter(MarketWorkspaceEntry.organization_id == auth.org_id, MarketWorkspaceEntry.kind.in_(["lane", "report"]))
               .order_by(MarketWorkspaceEntry.created_at.desc()).limit(100).all())
    return [{"id": str(e.id), "kind": e.kind, "title": e.title, "created_at": e.created_at.isoformat(),
             "data": e.data} for e in entries]


@router.get("/research/{job_id}")
def get_research(job_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
                 db: Session = Depends(tenant_db)) -> dict:
    from app.services.workspace_policy import require

    require(auth.membership, "research.read")
    job = db.get(ResearchJob, job_id)
    if (not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id
            or not job.job_type.startswith("ask_")):
        raise HTTPException(404, "Research job not found.")
    if job.status not in {"completed", "partial"}:
        raise HTTPException(409, "Research is not ready.")
    return research_snapshot(job)


@router.post("/entries", status_code=201)
def save_entry(payload: SaveEntry, auth: AuthContext = Depends(get_current_auth),
               db: Session = Depends(tenant_db)) -> dict:
    data: dict[str, Any] = {"filters": payload.scope.model_dump()}
    if payload.kind == "report":
        data = view(db, auth.org_id, payload.scope)
        data["created_at"] = datetime.now(UTC).isoformat()
        if payload.price_commodity:
            from sqlalchemy import or_

            from app.models.agri_data import AgriCommodity, MarketPrice
            from app.services.agri_data import price_dict
            commodity = db.get(AgriCommodity, payload.price_commodity)
            if not commodity or commodity.hs_code != payload.scope.hs:
                raise HTTPException(422, "Price commodity must match the selected HS code.")
            query = db.query(MarketPrice).filter(MarketPrice.commodity_slug == commodity.slug,
                MarketPrice.export_allowed.is_(True), MarketPrice.review_state != "needs_correction",
                or_(MarketPrice.organization_id.is_(None), MarketPrice.organization_id == auth.org_id))
            if not payload.scope.include_demo:
                query = query.filter(MarketPrice.is_demo.is_(False))
            if payload.scope.origin:
                query = query.filter(MarketPrice.country == payload.scope.origin)
            data["price_rows"] = [price_dict(r) for r in query.order_by(MarketPrice.observed_on.desc()).limit(300).all()]
        if payload.job_id:
            job = db.get(ResearchJob, payload.job_id)
            if (not job or job.organization_id != auth.org_id or job.requested_by_user_id != auth.user_id
                    or not job.job_type.startswith("ask_")):
                raise HTTPException(404, "Research job not found.")
            if job.status not in {"completed", "partial"}:
                raise HTTPException(409, "Research must finish before saving its report.")
            data["research"] = research_snapshot(job)
    entry = MarketWorkspaceEntry(organization_id=auth.org_id, created_by=auth.user_id, kind=payload.kind,
                                 title=payload.title.strip(), data=data)
    db.add(entry)
    db.commit()
    return {"id": str(entry.id), "kind": entry.kind, "title": entry.title}


def owned_entry(db: Session, auth: AuthContext, entry_id: uuid.UUID) -> MarketWorkspaceEntry:
    from app.services.workspace_policy import require

    require(auth.membership, "research.read")
    entry = db.get(MarketWorkspaceEntry, entry_id)
    if not entry or entry.organization_id != auth.org_id or entry.kind not in {"lane", "report"}:
        raise HTTPException(404, "Market workspace entry not found.")
    return entry


@router.delete("/entries/{entry_id}", status_code=204)
def delete_entry(entry_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
                 db: Session = Depends(tenant_db)) -> Response:
    db.delete(owned_entry(db, auth, entry_id))
    db.commit()
    return Response(status_code=204)


@router.get("/entries/{entry_id}/export")
def download_entry(entry_id: uuid.UUID, format: Literal["pdf", "csv"] = "pdf",
                   auth: AuthContext = Depends(get_current_auth), db: Session = Depends(tenant_db)) -> Response:
    entry = owned_entry(db, auth, entry_id)
    if entry.kind != "report":
        raise HTTPException(409, "Only saved reports can be exported.")
    data = dict(entry.data)
    if data.get("rows"):
        from sqlalchemy import or_

        from app.models.intelligence import TradeObservation

        ids = [uuid.UUID(r["id"]) for r in data["rows"]]
        current = {str(r.id): r.retrieved_at.isoformat() for r in db.query(TradeObservation).filter(
            TradeObservation.id.in_(ids), or_(TradeObservation.organization_id.is_(None),
                TradeObservation.organization_id == auth.org_id)).all()
            if isinstance(r.raw_payload, dict) and r.raw_payload.get("export_allowed") is True}
        data["rows"] = [r for r in data["rows"] if current.get(r["id"]) == r.get("retrieved_at")]
    if data.get("price_rows"):
        from app.models.agri_data import MarketPrice

        ids = [uuid.UUID(r["id"]) for r in data["price_rows"]]
        allowed = {str(r.id): r.revision for r in db.query(MarketPrice).filter(MarketPrice.id.in_(ids),
            MarketPrice.export_allowed.is_(True), MarketPrice.review_state != "needs_correction").all()}
        data["price_rows"] = [r for r in data["price_rows"] if allowed.get(r["id"]) == r["revision"]]
    content = export_report(data, format)
    return Response(content, media_type="application/pdf" if format == "pdf" else "text/csv",
                    headers={"Content-Disposition": f'attachment; filename="market-report-{entry_id}.{format}"'})
