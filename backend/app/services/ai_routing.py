"""Organization routing policy. Cloud destinations always require per-request consent."""
from __future__ import annotations

import math
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.models import AIProviderCall, AIProviderSetting, AIRoutingSettings
from app.services.ai_providers import MODEL_ID, PROVIDERS, ProviderError

Profile = Literal["auto", "local_only", "fast", "deep", "document", "custom"]
Capability = Literal["text", "vision", "tools", "structured", "long_context"]
RECOVERABLE = {"timeout", "network_error", "rate_limited", "connection_failed",
               "model_unavailable", "incomplete_stream", "invalid_response", "provider_disabled"}


def split_model(value: str) -> tuple[str, str]:
    provider, sep, model = value.partition("|")
    if not sep or provider not in PROVIDERS or not MODEL_ID.fullmatch(model):
        raise ValueError("Invalid provider/model identifier.")
    return provider, model


class RoutingConfig(BaseModel):
    allowed_providers: list[str] = Field(default_factory=lambda: list(PROVIDERS), max_length=16)
    default_model: str = Field(default="", max_length=200)
    fallbacks: list[str] = Field(default_factory=list, max_length=4)
    custom_order: list[str] = Field(default_factory=list, max_length=8)
    local_only: bool = False
    allow_private_cloud: bool = False
    comparison_enabled: bool = False
    timeout_seconds: int = Field(default=180, ge=5, le=300)
    retry_limit: int = Field(default=0, ge=0, le=2)
    daily_budget_usd: float = Field(default=0, ge=0, le=100000)
    monthly_budget_usd: float = Field(default=0, ge=0, le=1000000)
    per_request_usd: float = Field(default=0.5, gt=0, le=1000)
    daily_requests: int = Field(default=100, ge=1, le=100000)
    daily_research_requests: int = Field(default=30, ge=1, le=100000)

    @field_validator("allowed_providers")
    @classmethod
    def providers_valid(cls, value):
        if any(p not in PROVIDERS for p in value) or len(set(value)) != len(value):
            raise ValueError("Unknown or duplicate provider.")
        return value

    @field_validator("default_model", "fallbacks", "custom_order")
    @classmethod
    def models_valid(cls, value):
        for item in ([value] if isinstance(value, str) else value):
            if item or not isinstance(value, str):
                split_model(item)
        return value


class Destination(BaseModel):
    model: str = Field(max_length=200)
    budget_usd: float = Field(gt=0, le=1000)

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        split_model(value)
        return value


class RoutingRequest(BaseModel):
    profile: Profile = "auto"
    allow_fallback: bool = False
    data_class: Literal["private", "synthetic"] = "private"
    destinations: list[Destination] = Field(default_factory=list, max_length=8)


def parse_request(value: object) -> RoutingRequest:
    try:
        return RoutingRequest.model_validate(value or {})
    except ValueError as exc:
        raise ProviderError("invalid_routing_request") from exc


def plan_route(db: Session, org_id: uuid.UUID, request: RoutingRequest, capability: Capability,
               policy: str, primary: str | None = None) -> tuple[str | None, list[str], str, dict[str, float]]:
    cfg = config_for(db, org_id)
    budgets = {d.model: d.budget_usd for d in request.destinations}
    if primary is None:
        primary, reason = select_route(db, org_id, request.profile, capability, request.data_class, policy,
                                       request.destinations)
    else:
        reason = f"Manually selected {primary.replace('|', ':')}."
    available_models = set(available(db, org_id, cfg, capability))
    def permitted(key):
        if key not in available_models:
            return False
        provider, _ = split_model(key)
        return PROVIDERS[provider].local or cloud_eligible(db, org_id, cfg, request.profile, request.data_class,
                                                           policy, budgets.get(key, 0))
    if primary and not permitted(primary):
        return None, [], "Selected model is unavailable or prohibited by routing policy.", budgets
    fallbacks = [key for key in cfg.fallbacks if key != primary and split_model(key)[0] != "agroverse_native"
                 and permitted(key)] if request.allow_fallback else []
    return primary, fallbacks, reason, budgets


def config_for(db: Session, org_id: uuid.UUID) -> RoutingConfig:
    row = db.get(AIRoutingSettings, org_id)
    return RoutingConfig.model_validate(row.config if row else {})


def cloud_eligible(db: Session, org_id: uuid.UUID, cfg: RoutingConfig, profile: Profile, privacy: str,
                   policy: str, budget: float) -> bool:
    settings = get_settings()
    if (cfg.local_only or profile == "local_only" or policy != "cloud_authorized"
            or privacy != "synthetic" and not cfg.allow_private_cloud
            or not settings.ASK_ALLOW_PAID_PROVIDERS or settings.ASK_CLOUD_MAX_USD_PER_1K_TOKENS <= 0
            or not 0 < budget <= min(cfg.per_request_usd, settings.ASK_MAX_ESTIMATED_COST_USD)):
        return False
    day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    amount = func.greatest(func.coalesce(AIProviderCall.estimated_cost_usd, 0),
                           func.coalesce(AIProviderCall.actual_cost_usd, 0))
    for since, limit in ((day, cfg.daily_budget_usd), (day.replace(day=1), cfg.monthly_budget_usd)):
        spent = db.query(func.coalesce(func.sum(amount), 0)).filter(
            AIProviderCall.organization_id == org_id, AIProviderCall.created_at >= since).scalar()
        if float(spent or 0) >= limit:
            return False
    return True


def available(db: Session, org_id: uuid.UUID, config: RoutingConfig, capability: Capability = "text") -> list[str]:
    choices = []
    for provider in config.allowed_providers:
        row = db.get(AIProviderSetting, (org_id, provider))
        if not row or not row.enabled or row.last_status != "connected":
            continue
        for model in row.catalog:
            ident = model.get("id")
            if not isinstance(ident, str) or not MODEL_ID.fullmatch(ident):
                continue
            key = provider + "|" + ident
            size = model.get("context_length")
            supported = (capability == "text" or model.get(capability) is True or
                         (capability == "long_context" and isinstance(size, int) and size >= 32768))
            if capability == "vision" and row.reviewed_vision and row.model == ident:
                supported = True
            if supported:
                choices.append(key)
    return choices


def select_route(db: Session, org_id: uuid.UUID, profile: Profile, capability: Capability,
                 privacy: str, policy: str, destinations: list[Destination]) -> tuple[str | None, str]:
    cfg = config_for(db, org_id)
    consent = {d.model: d.budget_usd for d in destinations}
    options = []
    for key in available(db, org_id, cfg, capability):
        provider, model = split_model(key)
        # The experimental core remains manual-only until the release gate passes.
        if provider == "agroverse_native":
            continue
        local = PROVIDERS[provider].local
        if not local and not cloud_eligible(db, org_id, cfg, profile, privacy, policy, consent.get(key, 0)):
            continue
        row = db.get(AIProviderSetting, (org_id, provider))
        if row and row.model == model:
            options.append(key)
        elif key in consent or key in cfg.custom_order or key == cfg.default_model or key in cfg.fallbacks:
            options.append(key)
    if not options:
        return None, "No configured model meets the capability, privacy and authorization rules."
    if profile == "fast":
        rows = db.query(AIProviderCall.provider, AIProviderCall.model, func.avg(AIProviderCall.latency_ms)).filter(
            AIProviderCall.organization_id == org_id, AIProviderCall.status == "completed"
        ).group_by(AIProviderCall.provider, AIProviderCall.model).all()
        latency = {p + "|" + m: float(v) for p, m, v in rows if v is not None}
    else:
        latency = {}
    contexts = {}
    if profile in {"deep", "document"}:
        for key in options:
            provider, model = split_model(key)
            row = db.get(AIProviderSetting, (org_id, provider))
            entry: dict = next((m for m in row.catalog if m.get("id") == model), {}) if row else {}
            size = entry.get("context_length")
            contexts[key] = size if isinstance(size, int) and size > 0 else 0
    def rank(key):
        provider, _ = split_model(key)
        order = cfg.custom_order if profile == "custom" else []
        return (0 if key in order else 1, order.index(key) if key in order else 0,
                0 if PROVIDERS[provider].local else 1,
                latency.get(key, math.inf) if profile == "fast" else 0,
                -contexts.get(key, 0) if profile in {"deep", "document"} else 0,
                0 if key == cfg.default_model else 1,
                key)
    chosen = min(options, key=rank)
    return chosen, f"{profile.replace('_', ' ')} selected {chosen.replace('|', ':')} using verified catalog, privacy and availability rules."


def reserve_budget(org_id: uuid.UUID, provider: str, model: str, request_type: str,
                   estimated: float | None, requested_budget: float) -> uuid.UUID:
    # Separate committed transaction makes reservations visible before any network call.
    with db_session_with_rls(org_id=org_id, role="system") as db:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                   {"key": f"ai-budget:{org_id}"})
        cfg = config_for(db, org_id)
        now = datetime.now(timezone.utc)
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month = day.replace(day=1)
        calls = db.query(AIProviderCall).filter(AIProviderCall.organization_id == org_id)
        if calls.filter(AIProviderCall.created_at >= day).count() >= cfg.daily_requests:
            raise ProviderError("daily_request_limit")
        if request_type == "research" and calls.filter(AIProviderCall.created_at >= day,
                AIProviderCall.request_type == "research").count() >= cfg.daily_research_requests:
            raise ProviderError("research_limit")
        row = db.get(AIProviderSetting, (org_id, provider))
        if not row or calls.filter(AIProviderCall.provider == provider,
                                  AIProviderCall.created_at >= day).count() >= row.daily_limit:
            raise ProviderError("usage_limit")
        if not PROVIDERS[provider].local:
            if cfg.local_only or provider not in cfg.allowed_providers:
                raise ProviderError("local_only_policy")
            if (estimated is None or not math.isfinite(estimated) or estimated <= 0
                    or not math.isfinite(requested_budget) or requested_budget <= 0
                    or estimated > min(requested_budget, cfg.per_request_usd)):
                raise ProviderError("cost_limit")
            for since, limit, code in ((day, cfg.daily_budget_usd, "daily_budget"),
                                      (month, cfg.monthly_budget_usd, "monthly_budget")):
                spent = db.query(func.coalesce(func.sum(func.greatest(
                    func.coalesce(AIProviderCall.estimated_cost_usd, 0),
                    func.coalesce(AIProviderCall.actual_cost_usd, 0))), 0)).filter(
                    AIProviderCall.organization_id == org_id, AIProviderCall.created_at >= since).scalar()
                if limit <= 0 or float(spent or 0) + estimated > limit:
                    raise ProviderError(code)
        elif provider not in cfg.allowed_providers:
            raise ProviderError("provider_disabled")
        call = AIProviderCall(organization_id=org_id, provider=provider, model=model, status="reserved",
                              estimated_cost_usd=estimated, request_type=request_type[:32])
        db.add(call)
        db.flush()
        return call.id


def finish_budget(org_id: uuid.UUID, call_id: uuid.UUID, status: str, tokens: int | None, latency: int,
                  details: dict) -> None:
    with db_session_with_rls(org_id=org_id, role="system") as db:
        call = db.get(AIProviderCall, call_id)
        if call:
            call.status, call.total_tokens, call.latency_ms = status[:32], tokens or None, latency
            call.input_tokens = details.get("input_tokens")
            call.output_tokens = details.get("output_tokens")
            call.actual_cost_usd = details.get("actual_cost_usd")


def run_with_recovery(primary: str, fallbacks: list[str], cfg: RoutingConfig, execute, on_delta=None):
    """Retry local transient failures before output. Never replay a possibly billed cloud request."""
    last = None
    for key in dict.fromkeys([primary, *fallbacks]):
        provider, _ = split_model(key)
        attempts = 1 + (cfg.retry_limit if PROVIDERS[provider].local else 0)
        for attempt in range(attempts):
            emitted = False
            def delta(value):
                nonlocal emitted
                emitted = True
                if on_delta:
                    on_delta(value)
            try:
                return execute(key, delta if on_delta else None), key
            except ProviderError as exc:
                last = exc
                if emitted or not PROVIDERS[provider].local or str(exc) not in RECOVERABLE:
                    raise
                if attempt + 1 < attempts:
                    time.sleep(min(2 ** attempt * 0.25, 2))
    raise last or ProviderError("model_unavailable")
