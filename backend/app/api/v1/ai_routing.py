"""Protected routing, usage and private model-comparison workspace."""
import hashlib
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column
from sqlalchemy.exc import IntegrityError

from app.api.v1.ai_providers import context, manager
from app.core.config import get_settings
from app.models import AIComparison, AIProviderCall, AIProviderSetting, AIRoutingSettings
from app.services.ai_evaluation import assess, fixture_context
from app.services.ai_providers import PROVIDERS, SYSTEM, ProviderError, complete, public_provider_error_code
from app.services.ai_routing import (
    Capability,
    RoutingConfig,
    RoutingRequest,
    available,
    config_for,
    plan_route,
    split_model,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/ai-routing", tags=["AI routing"])


@router.get("/policy")
def get_policy(ctx=Depends(context)):
    auth, db = ctx
    cfg = config_for(db, auth.org_id)
    return {"config": cfg.model_dump(), "models": available(db, auth.org_id, cfg)}


@router.put("/policy")
def put_policy(body: RoutingConfig, ctx=Depends(manager)):
    auth, db = ctx
    for key in [body.default_model, *body.fallbacks, *body.custom_order]:
        if key:
            provider, _ = split_model(key)
            if provider not in body.allowed_providers:
                raise HTTPException(422, "Policy references a disallowed provider.")
    row = db.get(AIRoutingSettings, auth.org_id)
    if not row:
        row = AIRoutingSettings(organization_id=auth.org_id)
        db.add(row)
    row.config = body.model_dump()
    record_audit_log(db, action="ai_routing.configure", resource_type="ai_routing",
                     resource_id=str(auth.org_id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return row.config


class Preview(BaseModel):
    routing: RoutingRequest
    capability: Capability = "text"
    policy_mode: Literal["local_only", "cloud_authorized"] = "local_only"
    primary: str | None = None


@router.post("/preview")
def preview(body: Preview, ctx=Depends(context)):
    auth, db = ctx
    try:
        key, fallbacks, reason, _ = plan_route(db, auth.org_id, body.routing, body.capability,
                                              body.policy_mode, body.primary)
        return {"selected": key, "fallbacks": fallbacks, "reason": reason}
    except ValueError as exc:
        raise HTTPException(422, "Invalid model identifier.") from exc


@router.get("/health")
def health(ctx=Depends(manager)):
    auth, db = ctx
    rows = []
    for provider in PROVIDERS:
        setting = db.get(AIProviderSetting, (auth.org_id, provider))
        calls = db.query(AIProviderCall).filter_by(organization_id=auth.org_id, provider=provider)
        last = calls.order_by(AIProviderCall.created_at.desc()).first()
        success = calls.filter(AIProviderCall.status == "completed").order_by(AIProviderCall.created_at.desc()).first()
        errors = calls.filter(AIProviderCall.status.notin_(["completed", "reserved"])).order_by(
            AIProviderCall.created_at.desc()).limit(5).all()
        rows.append({"provider": provider, "enabled": bool(setting and setting.enabled),
            "catalog_status": setting.last_status if setting else "not_configured",
            "catalog_checked_at": setting.last_checked_at if setting else None,
            "models": len(setting.catalog) if setting else 0,
            "last_success": success.created_at if success else None,
            "last_latency_ms": last.latency_ms if last else None,
            "recent_errors": [{"status": e.status, "at": e.created_at} for e in errors],
            "rate_limit_events": calls.filter(AIProviderCall.status == "rate_limited").count()})
    return {"providers": rows, "checked_at": datetime.now(timezone.utc),
            "note": "Recorded events only. No provider inference was requested."}


@router.get("/usage")
def usage(days: int = 30, ctx=Depends(manager)):
    auth, db = ctx
    if not 1 <= days <= 366:
        raise HTTPException(422, "Days must be between 1 and 366.")
    since = datetime.now(timezone.utc) - timedelta(days=days)
    date = func.date_trunc(literal_column("'day'"), AIProviderCall.created_at)
    rows = (db.query(date, AIProviderCall.provider, AIProviderCall.model, AIProviderCall.request_type,
        func.count(), func.sum(AIProviderCall.input_tokens), func.sum(AIProviderCall.output_tokens),
        func.sum(AIProviderCall.total_tokens), func.sum(AIProviderCall.estimated_cost_usd),
        func.sum(AIProviderCall.actual_cost_usd), func.count(AIProviderCall.actual_cost_usd))
        .filter(AIProviderCall.organization_id == auth.org_id, AIProviderCall.created_at >= since)
        .group_by(date, AIProviderCall.provider, AIProviderCall.model, AIProviderCall.request_type)
        .order_by(date.desc()).all())
    now = datetime.now(timezone.utc)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    reserved = func.greatest(func.coalesce(AIProviderCall.estimated_cost_usd, 0),
                             func.coalesce(AIProviderCall.actual_cost_usd, 0))
    def spent(since):
        return float(db.query(func.coalesce(func.sum(reserved), 0)).filter(
            AIProviderCall.organization_id == auth.org_id, AIProviderCall.created_at >= since).scalar() or 0)
    return {"organization_id": auth.org_id, "config": config_for(db, auth.org_id).model_dump(),
            "budget_usage": {"daily_usd": spent(day), "monthly_usd": spent(day.replace(day=1))},
            "rows": [{"date": d, "provider": p, "model": m, "type": t, "requests": n,
                      "input_tokens": i, "output_tokens": o, "total_tokens": total,
                      "estimated_usd": est, "actual_usd": actual, "actual_reported_count": reported}
                     for d, p, m, t, n, i, o, total, est, actual, reported in rows]}


class ComparisonBody(BaseModel):
    request_key: uuid.UUID
    fixture: Literal["rice", "turmeric", "document", "rfq", "shipment"] | None = "rice"
    question: str = Field(default="", max_length=4000)
    models: list[str] = Field(min_length=2, max_length=4)
    destinations: dict[str, float] = Field(default_factory=dict)
    approved: bool = False


def comparison_view(row):
    return {"id": row.id, "question": row.question, "results": row.results, "status": row.status,
            "preferred": row.preferred, "saved": row.saved, "created_at": row.created_at}


@router.post("/comparisons/preview")
def preview_comparison(body: ComparisonBody, ctx=Depends(manager)):
    auth, db = ctx
    cfg = config_for(db, auth.org_id)
    if not cfg.comparison_enabled:
        raise HTTPException(403, "Enable comparisons in routing settings first.")
    if len(set(body.models)) != len(body.models) or any(m not in available(db, auth.org_id, cfg) for m in body.models):
        raise HTTPException(422, "Select distinct connected models.")
    question, evidence, _ = fixture_context(body.fixture) if body.fixture else (body.question.strip(), "", [])
    if not question:
        raise HTTPException(422, "Enter a question.")
    prompt = question + ("\n" + evidence if evidence else "")
    rate = get_settings().ASK_CLOUD_MAX_USD_PER_1K_TOKENS
    return {"models": [{"model": key, "local": PROVIDERS[split_model(key)[0]].local,
        "estimated_max_usd": (None if PROVIDERS[split_model(key)[0]].local or rate <= 0 else
                              (len((SYSTEM + prompt).encode("utf-8")) + 512 + 256) / 1000 * rate)}
        for key in body.models], "note": "Conservative estimate using the server-configured rate. Provider billing may differ."}


@router.post("/comparisons")
def compare(body: ComparisonBody, ctx=Depends(manager)):
    auth, db = ctx
    cfg = config_for(db, auth.org_id)
    if not cfg.comparison_enabled or not body.approved:
        raise HTTPException(403, "Comparison requires workspace enablement and explicit approval.")
    if len(set(body.models)) != len(body.models) or any(m not in available(db, auth.org_id, cfg) for m in body.models):
        raise HTTPException(422, "Select distinct connected models.")
    if body.fixture:
        question, evidence, sources = fixture_context(body.fixture)
        data_class = "synthetic"
    else:
        question, evidence, sources = body.question.strip(), "", []
        data_class = "private"
    if not question:
        raise HTTPException(422, "Enter a question or select a fixture.")
    for key in body.models:
        provider, _ = split_model(key)
        if not PROVIDERS[provider].local and (not 0 < body.destinations.get(key, 0) <= cfg.per_request_usd
                or (data_class == "private" and not cfg.allow_private_cloud)):
            raise HTTPException(422, "Each cloud model needs an approved budget and private-data permission.")
    fingerprint = hashlib.sha256(json.dumps(body.model_dump(mode="json", exclude={"request_key"}),
                                            sort_keys=True).encode()).hexdigest()
    def existing():
        return db.query(AIComparison).filter_by(organization_id=auth.org_id, user_id=auth.user_id,
                                                 request_key=str(body.request_key)).first()
    prior = existing()
    if prior:
        if prior.fingerprint != fingerprint:
            raise HTTPException(409, "Request key already used for another comparison.")
        if prior.status == "running" and prior.created_at < datetime.now(timezone.utc) - timedelta(
                seconds=cfg.timeout_seconds * len(body.models) + 60):
            prior.status = "interrupted"
            db.commit()
        return comparison_view(prior)
    row = AIComparison(organization_id=auth.org_id, user_id=auth.user_id, request_key=str(body.request_key),
                       fingerprint=fingerprint, question=question, results=[], status="running")
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        prior = existing()
        if not prior or prior.fingerprint != fingerprint:
            raise HTTPException(409, "Comparison request conflict.") from exc
        return comparison_view(prior)
    results = []
    for key in body.models:
        provider, model = split_model(key)
        started = time.monotonic()
        usage: dict = {}
        try:
            answer, used, tokens = complete(db, auth.org_id, provider, model, not PROVIDERS[provider].local,
                question + ("\n" + evidence if evidence else ""), max_tokens=512,
                cloud_budget_usd=body.destinations.get(key, 0), request_type="comparison", data_class=data_class,
                usage_out=usage)
            results.append({"model": key, "provider_used": used, "status": "completed", "answer": answer,
                "tokens": tokens or None, "usage": usage, "latency_ms": round((time.monotonic() - started) * 1000),
                "quality": assess(answer, sources, body.fixture)})
        except ProviderError as exc:
            results.append({"model": key, "status": public_provider_error_code(exc), "latency_ms": round((time.monotonic() - started) * 1000)})
        row.results = list(results)
        db.commit()
    row.results, row.status = results, "completed" if all(r["status"] == "completed" for r in results) else "partial"
    db.commit()
    return comparison_view(row)


class SaveComparison(BaseModel):
    preferred: str | None = Field(default=None, max_length=200)


@router.get("/comparisons")
def comparisons(ctx=Depends(manager)):
    auth, db = ctx
    rows = db.query(AIComparison).filter_by(organization_id=auth.org_id, user_id=auth.user_id, saved=True
        ).order_by(AIComparison.created_at.desc()).limit(50).all()
    return [comparison_view(row) for row in rows]


@router.put("/comparisons/{comparison_id}")
def save_comparison(comparison_id: uuid.UUID, body: SaveComparison, ctx=Depends(manager)):
    auth, db = ctx
    row = db.query(AIComparison).filter_by(id=comparison_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not row or row.status == "running":
        raise HTTPException(404, "Completed comparison not found.")
    if body.preferred and not any(r["model"] == body.preferred and r["status"] == "completed" for r in row.results):
        raise HTTPException(422, "Select a completed answer.")
    row.saved, row.preferred = True, body.preferred
    db.commit()
    return comparison_view(row)


@router.delete("/comparisons/{comparison_id}", status_code=204)
def delete_comparison(comparison_id: uuid.UUID, ctx=Depends(manager)):
    auth, db = ctx
    row = db.query(AIComparison).filter_by(id=comparison_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not row or row.status == "running":
        raise HTTPException(404, "Completed comparison not found.")
    db.delete(row)
    db.commit()
