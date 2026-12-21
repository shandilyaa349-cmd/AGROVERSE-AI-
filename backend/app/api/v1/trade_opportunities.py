"""Global trade opportunity comparisons, reports and private monitoring."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, text

from app.api.v1.market_workspace import tenant_db
from app.core.country_reference import COUNTRIES
from app.core.security import AuthContext, get_current_auth
from app.models import MarketWorkspaceEntry, TradeObservation, TradeOpportunityAccess, TradeOpportunityMonitor
from app.services.audit import record_audit_log
from app.services.market_workspace import export_report
from app.services.trade_opportunities import (
    WEIGHTS,
    access_assessments,
    access_dict,
    compare,
    listing_counts,
    load_rows,
    refresh_comtrade,
)
from app.services.workspace_policy import require, role_for
from app.trade_ai.taxonomy import is_agricultural_hs_code

router = APIRouter(prefix="/trade-opportunities", tags=["trade opportunities"])


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hs: str = Field(pattern=r"^\d{6}$")
    origin: str = Field(min_length=2, max_length=2)
    markets: list[str] = Field(default_factory=list, max_length=4)
    year: int = Field(ge=1960)
    include_demo: bool = False
    weights: dict[str, int] = Field(default_factory=lambda: dict(WEIGHTS))

    @model_validator(mode="after")
    def valid(self):
        if not is_agricultural_hs_code(self.hs) or self.year > datetime.now(UTC).year:
            raise ValueError("Select an agricultural HS code and a current or past reporting year.")
        if self.origin not in COUNTRIES or any(m not in COUNTRIES or m == self.origin for m in self.markets):
            raise ValueError("Select supported countries distinct from the origin.")
        if len(set(self.markets)) != len(self.markets):
            raise ValueError("Markets must be unique.")
        if set(self.weights) != set(WEIGHTS) or any(v < 0 or v > 100 for v in self.weights.values()) or not any(self.weights.values()):
            raise ValueError("Provide all factor weights between 0 and 100, with at least one nonzero weight.")
        return self


class Refresh(BaseModel):
    hs: str = Field(pattern=r"^\d{6}$")
    market: str = Field(min_length=2, max_length=2)
    year: int = Field(ge=1961)
    partner: str | None = None

    @model_validator(mode="after")
    def valid(self):
        if (not is_agricultural_hs_code(self.hs) or self.market not in COUNTRIES or self.year > datetime.now(UTC).year
                or (self.partner is not None and (self.partner not in COUNTRIES or self.partner == self.market))):
            raise ValueError("Select a supported agricultural classification, market and year.")
        return self


class ReportBody(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    scope: Scope


class MonitorBody(Refresh):
    interval_hours: int = Field(default=168, ge=6, le=720)
    refresh_public: bool = False
    include_demo: bool = False

    @model_validator(mode="after")
    def interval(self):
        if self.partner:
            raise ValueError("Monitor world imports without a partner filter.")
        if self.refresh_public and self.interval_hours < 24:
            raise ValueError("Public source checks must be at least 24 hours apart.")
        return self


class AccessBody(BaseModel):
    hs: str = Field(pattern=r"^\d{6}$")
    origin: str
    market: str
    constraint_level: Literal["low", "moderate", "high"]
    source_url: str = Field(max_length=500)
    note: str = Field(min_length=10, max_length=500)
    reviewed_on: date
    reviewed: bool

    @model_validator(mode="after")
    def valid(self):
        url = urlsplit(self.source_url)
        if (not is_agricultural_hs_code(self.hs) or self.origin not in COUNTRIES or self.market not in COUNTRIES
                or self.origin == self.market or url.scheme != "https" or not url.hostname or url.username
                or url.password or self.reviewed_on > datetime.now(UTC).date() or not self.reviewed):
            raise ValueError("Provide a reviewed lane, HTTPS source and a non-future review date.")
        return self


def calculate(db, auth, scope: Scope):
    try:
        rows = load_rows(db, auth.org_id, scope.hs, scope.year, scope.include_demo,
                         markets=scope.markets, origin=scope.origin)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    markets = scope.markets
    if not markets:
        # Discovery selects from one common dataset/version, never from a bilateral flow.
        from app.services.trade_opportunities import WORLD, comparable_rows, country
        groups: dict[tuple, dict[str, float]] = {}
        for r in comparable_rows(rows, scope.hs, scope.include_demo):
            c = country(r["reporter"])
            if (not c or c == scope.origin or r["flow"] != "import"
                    or str(r["partner"]).upper() not in WORLD or r["year"] != scope.year):
                continue
            key = (r["source_id"], r["dataset_id"], r["hs_version"], r["is_demo"])
            groups.setdefault(key, {})[c] = r["value_usd"]
        group = max(groups.values(), key=lambda g: len(g), default={})
        markets = sorted(group, key=lambda c: (-group[c], c))[:4]
    result = compare(rows, hs=scope.hs, origin=scope.origin, markets=markets, weights=scope.weights,
                     include_demo=scope.include_demo, supplier_counts=listing_counts(db, scope.hs, scope.origin, markets),
                     year=scope.year, access=access_assessments(db, auth.org_id, scope.hs, scope.origin))
    result["scope"] = scope.model_dump()
    result["discovered"] = not bool(scope.markets)
    return result


@router.post("/compare")
def compare_markets(scope: Scope, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    return calculate(db, auth, scope)


@router.get("/countries")
def countries(auth: AuthContext = Depends(get_current_auth)):
    require(auth.membership, "research.read")
    return [{"code": code, "name": name} for code, name in sorted(COUNTRIES.items(), key=lambda x: x[1])]


@router.get("/guidance")
def access_guidance(hs: str, origin: str, destination: str, auth: AuthContext = Depends(get_current_auth)):
    from app.services.trade_opportunities import guidance

    require(auth.membership, "research.read")
    if (len(hs) != 6 or not hs.isdigit() or not is_agricultural_hs_code(hs)
            or origin not in COUNTRIES or destination not in COUNTRIES or origin == destination):
        raise HTTPException(422, "Invalid trade lane.")
    return guidance(hs, origin, destination)


@router.get("/access")
def list_access(hs: str, origin: str, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    return {"can_manage": role_for(auth.membership) in {"owner", "admin"},
            "assessments": access_assessments(db, auth.org_id, hs, origin)}


@router.put("/access")
def save_access(payload: AccessBody, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    if role_for(auth.membership) not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace owner or admin required.")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
               {"key": "trade-access:" + str(auth.org_id) + ":" + payload.hs + ":" + payload.origin + ":" + payload.market})
    record = db.query(TradeOpportunityAccess).filter_by(organization_id=auth.org_id, hs=payload.hs,
        origin=payload.origin, market=payload.market).first()
    if not record:
        record = TradeOpportunityAccess(organization_id=auth.org_id, hs=payload.hs,
                                        origin=payload.origin, market=payload.market)
        db.add(record)
    record.constraint_level = payload.constraint_level
    record.source_url = payload.source_url
    record.note = payload.note
    record.reviewed_on = payload.reviewed_on
    record.reviewed_by = auth.user_id
    db.flush()
    record_audit_log(db, action="trade_opportunity.access_reviewed", resource_type="trade_access",
                     resource_id=str(record.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return access_dict(record)


@router.delete("/access", status_code=204)
def delete_access(hs: str, origin: str, market: str, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    if role_for(auth.membership) not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace owner or admin required.")
    record = db.query(TradeOpportunityAccess).filter_by(organization_id=auth.org_id, hs=hs,
                                                       origin=origin, market=market).first()
    if not record:
        raise HTTPException(404, "Assessment not found.")
    record_audit_log(db, action="trade_opportunity.access_removed", resource_type="trade_access",
                     resource_id=str(record.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.get("/observations")
def observations(hs: str, year: int, origin: str = "", destination: str = "",
                 flow: str = "all", include_demo: bool = False,
                 auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    from app.services.trade_opportunities import country

    require(auth.membership, "research.read")
    if (len(hs) != 6 or not hs.isdigit() or not is_agricultural_hs_code(hs)
            or not 1961 <= year <= datetime.now(UTC).year or flow not in {"all", "import", "export"}
            or (origin and origin not in COUNTRIES) or (destination and destination not in COUNTRIES)):
        raise HTTPException(422, "Invalid observation filters.")
    try:
        rows = load_rows(db, auth.org_id, hs, year, include_demo, years=5,
                         markets=[destination] if destination else None, origin=origin or None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    def matches(r):
        reporter, partner = country(r["reporter"]), country(r["partner"])
        world_import = (r["flow"] == "import" and reporter == destination
                        and str(r["partner"]).upper() in {"WLD", "WORLD", "0", "000"})
        lane = ((reporter == origin and partner == destination) or
                (reporter == destination and partner == origin)) if origin and destination else True
        return (flow == "all" or r["flow"] == flow) and (world_import or lane)
    return [r for r in rows if matches(r)]


@router.get("/reports")
def reports(auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    entries = (db.query(MarketWorkspaceEntry).filter_by(organization_id=auth.org_id, kind="report")
               .order_by(MarketWorkspaceEntry.created_at.desc()).limit(100).all())
    return [{"id": str(e.id), "title": e.title, "created_at": e.created_at.isoformat()}
            for e in entries if "opportunity" in e.data]


@router.post("/refresh")
def refresh(payload: Refresh, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.run")
    # Persist attempts before making the network request, including failed attempts.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "trade-refresh:" + str(auth.org_id)})
    count = (db.query(MarketWorkspaceEntry).filter(MarketWorkspaceEntry.organization_id == auth.org_id,
        MarketWorkspaceEntry.kind == "preview", MarketWorkspaceEntry.created_at >= datetime.now(UTC) - timedelta(hours=1))
        .count())
    if count >= 12:
        raise HTTPException(429, "Public preview request limit reached. Try again later.")
    entry = MarketWorkspaceEntry(organization_id=auth.org_id, created_by=auth.user_id, kind="preview",
        title="Trade opportunity public preview", data={"type": "opportunity", "status": "pending", **payload.model_dump()})
    db.add(entry)
    db.commit()
    try:
        total = refresh_comtrade(db, auth.org_id, **payload.model_dump())
        entry.data = {**entry.data, "status": "ok", "count": total}
        db.commit()
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        db.rollback()
        entry.data = {**entry.data, "status": "failed"}
        db.commit()
        raise HTTPException(502, "Public Comtrade preview is unavailable or invalid.") from exc
    return {"count": total}


@router.post("/reports", status_code=201)
def save_report(payload: ReportBody, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.run")
    result = calculate(db, auth, payload.scope)
    evidence = {r["id"]: r for m in result["markets"] for r in m.get("evidence", [])}
    entry = MarketWorkspaceEntry(organization_id=auth.org_id, created_by=auth.user_id, kind="report",
        title=payload.title.strip(), data={"filters": {"hs": payload.scope.hs, "origin": payload.scope.origin},
        "created_at": datetime.now(UTC).isoformat(), "rows": list(evidence.values()), "opportunity": result})
    db.add(entry)
    db.flush()
    record_audit_log(db, action="trade_opportunity.report_saved", resource_type="market_report",
                     resource_id=str(entry.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return {"id": str(entry.id)}


@router.get("/reports/{report_id}")
def get_report(report_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    entry = db.query(MarketWorkspaceEntry).filter_by(id=report_id, organization_id=auth.org_id, kind="report").first()
    if not entry or "opportunity" not in entry.data:
        raise HTTPException(404, "Report not found.")
    return {"id": str(entry.id), "title": entry.title, "comparison": entry.data["opportunity"]}


@router.get("/reports/{report_id}/export")
def export_opportunity(report_id: uuid.UUID, format: str = "pdf", auth: AuthContext = Depends(get_current_auth),
                       db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    if format not in {"pdf", "csv"}:
        raise HTTPException(422, "Choose PDF or CSV.")
    entry = db.query(MarketWorkspaceEntry).filter_by(id=report_id, organization_id=auth.org_id, kind="report").first()
    if not entry or "opportunity" not in entry.data:
        raise HTTPException(404, "Report not found.")
    data = dict(entry.data)
    rows = data.get("rows", [])
    ids = [uuid.UUID(r["id"]) for r in rows]
    current = {str(r.id): r.retrieved_at.isoformat() for r in db.query(TradeObservation).filter(
        TradeObservation.id.in_(ids), or_(TradeObservation.organization_id.is_(None),
        TradeObservation.organization_id == auth.org_id)).all() if (r.raw_payload or {}).get("export_allowed") is True}
    allowed = [r for r in rows if r.get("export_allowed") and current.get(r["id"]) == r["retrieved_at"]]
    data["rows"] = allowed
    result = data["opportunity"]
    lines = ["Methodology: " + json.dumps(result["weights"], sort_keys=True), *result["limitations"]]
    if len(allowed) == len(rows) and rows:
        lines.extend(f"{m['country']}: score {m['score']}; missing: {', '.join(m['missing'])}" for m in result["markets"])
    else:
        lines.append("Scores omitted because supporting observations are unavailable for redistribution.")
    from app.services.market_workspace import safe_source_url

    citations = [{"title": r.get("source"), "url": safe_source_url(r.get("source_url")),
                  "retrieved_at": r.get("retrieved_at"), "source_type": "statistical source"}
                 for r in rows if safe_source_url(r.get("source_url"))]
    data["research"] = {"answer": "\n".join(lines), "citations": citations, "limitations": []}
    content = export_report(data, format)
    return Response(content, media_type="application/pdf" if format == "pdf" else "text/csv",
                    headers={"Content-Disposition": f'attachment; filename="trade-opportunity-{report_id}.{format}"'})


def monitor_dict(m):
    return {"id": str(m.id), **m.config, "status": m.status, "interval_hours": m.interval_hours,
            "refresh_public": m.refresh_public, "next_at": m.next_at.isoformat(),
            "last_checked": m.last_checked.isoformat() if m.last_checked else None,
            "last_error": m.last_error}


@router.get("/monitors")
def monitors(auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.read")
    return [monitor_dict(m) for m in db.query(TradeOpportunityMonitor).filter_by(
        organization_id=auth.org_id, user_id=auth.user_id).order_by(TradeOpportunityMonitor.created_at.desc()).limit(100)]


@router.post("/monitors", status_code=201)
def create_monitor(payload: MonitorBody, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.run")
    config = payload.model_dump(include={"hs", "market", "year", "include_demo"})
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "trade-monitor:" + str(auth.user_id)})
    existing = db.query(TradeOpportunityMonitor).filter_by(organization_id=auth.org_id, user_id=auth.user_id).all()
    for m in existing:
        if m.config == config:
            raise HTTPException(409, "A monitor already exists for this market and period.")
    if len(existing) >= 10:
        raise HTTPException(409, "The limit is ten monitors per user.")
    m = TradeOpportunityMonitor(organization_id=auth.org_id, user_id=auth.user_id, config=config, status="active",
        interval_hours=payload.interval_hours, refresh_public=payload.refresh_public, next_at=datetime.now(UTC))
    db.add(m)
    db.flush()
    record_audit_log(db, action="trade_opportunity.monitor_created", resource_type="trade_monitor",
                     resource_id=str(m.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return monitor_dict(m)


@router.patch("/monitors/{monitor_id}")
def update_monitor(monitor_id: uuid.UUID, status: str, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.run")
    if status not in {"active", "paused"}:
        raise HTTPException(422, "Choose active or paused.")
    m = db.query(TradeOpportunityMonitor).filter_by(id=monitor_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not m:
        raise HTTPException(404, "Monitor not found.")
    m.status = status
    if status == "active":
        m.failures = 0
        m.last_error = None
        m.next_at = datetime.now(UTC)
    record_audit_log(db, action="trade_opportunity.monitor_" + status, resource_type="trade_monitor",
                     resource_id=str(m.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return monitor_dict(m)


@router.delete("/monitors/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(tenant_db)):
    require(auth.membership, "research.run")
    m = db.query(TradeOpportunityMonitor).filter_by(id=monitor_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not m:
        raise HTTPException(404, "Monitor not found.")
    db.delete(m)
    record_audit_log(db, action="trade_opportunity.monitor_deleted", resource_type="trade_monitor",
                     resource_id=str(monitor_id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return Response(status_code=204)

