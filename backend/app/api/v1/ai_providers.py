"""Organization AI provider configuration and connection checks."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, SecretStr

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_trade_capability
from app.models import AIProviderCall, AIProviderSetting
from app.schemas.trade import RFQDraftFields
from app.services.ai_providers import (
    MODEL_ID,
    PROVIDERS,
    ProviderError,
    catalog,
    complete,
    environment_credential,
    public_provider_error_code,
    save_credential,
    stored_credential,
    validate_local_url,
    validate_request_selection,
)
from app.services.audit import record_audit_log
from app.services.workspace_policy import role_for

router = APIRouter(prefix="/ai-providers", tags=["AI providers"])
ProviderId = Literal["gemini", "groq", "nvidia", "openrouter", "openai", "anthropic", "ollama", "agroverse_native"]


def context(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return auth, db


def manager(ctx=Depends(context)):
    auth, db = ctx
    if role_for(auth.membership) not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace owner or admin required.")
    return auth, db


class SettingsUpdate(BaseModel):
    enabled: bool = False
    model: str = Field(default="", max_length=160)
    base_url: str = Field(default="", max_length=250)
    daily_limit: int = Field(default=20, ge=1, le=1000)
    reviewed_vision: bool = False
    api_key: SecretStr | None = None
    remove_key: bool = False


def view(db, org_id, provider, row):
    local = PROVIDERS[provider].local
    source = ("local" if local else "vault" if stored_credential(db, org_id, provider)
              else "environment" if environment_credential(org_id, provider) else "none")
    return {"id": provider, "name": PROVIDERS[provider].name, "local": local,
            "enabled": bool(row and row.enabled), "model": row.model if row else "",
            "base_url": row.base_url if row else "", "daily_limit": row.daily_limit if row else 20,
            "status": row.last_status if row else "not_tested",
            "last_checked_at": row.last_checked_at if row else None,
            "configured": source != "none", "credential_source": source,
            "reviewed_vision": bool(row and row.reviewed_vision),
            "models": [{**m, "vision": True, "vision_source": "admin_review"} if row.reviewed_vision and m["id"] == row.model
                       else m for m in row.catalog] if row else []}


@router.get("")
def list_providers(response: Response, ctx=Depends(context)):
    from app.core.config import get_settings

    auth, db = ctx
    response.headers["Cache-Control"] = "no-store"
    settings = get_settings()
    return {"can_manage": role_for(auth.membership) in {"owner", "admin"},
            "cloud_inference_enabled": bool(settings.ASK_ALLOW_PAID_PROVIDERS
                and settings.ASK_CLOUD_MAX_USD_PER_1K_TOKENS > 0 and settings.ASK_MAX_ESTIMATED_COST_USD > 0),
            "providers": [view(db, auth.org_id, p, db.get(AIProviderSetting, (auth.org_id, p)))
                          for p in PROVIDERS]}


@router.put("/{provider}")
def update_provider(provider: ProviderId, body: SettingsUpdate, ctx=Depends(manager)):
    auth, db = ctx
    if body.model and not MODEL_ID.fullmatch(body.model):
        raise HTTPException(422, "Invalid model ID.")
    if body.base_url and provider != "ollama":
        raise HTTPException(422, "Custom URLs are available only for Ollama.")
    try:
        url = validate_local_url(body.base_url) if body.base_url else ""
    except ProviderError as exc:
        raise HTTPException(422, str(exc)) from exc
    key = body.api_key.get_secret_value().strip() if body.api_key else ""
    if len(key) > 4096 or (key and PROVIDERS[provider].local) or (key and body.remove_key):
        raise HTTPException(422, "Invalid credential update.")
    row = db.get(AIProviderSetting, (auth.org_id, provider))
    previous_url = row.base_url if row else None
    if row is None:
        row = AIProviderSetting(organization_id=auth.org_id, provider=provider, catalog=[])
        db.add(row)
    row.enabled, row.model, row.base_url, row.daily_limit = body.enabled, body.model, url, body.daily_limit
    row.reviewed_vision = body.reviewed_vision
    # A model change within the last verified catalog needs no new network test.
    # Credential and endpoint changes always invalidate the previous result.
    if key or body.remove_key or previous_url != url or not row.catalog:
        row.last_status, row.last_checked_at, row.catalog = "not_tested", None, []
    elif row.last_status == "connected" and body.model and not any(m["id"] == body.model for m in row.catalog):
        row.last_status = "model_unavailable"
    elif row.last_status == "model_unavailable" and body.model and any(m["id"] == body.model for m in row.catalog):
        row.last_status = "connected"
    if key or body.remove_key:
        save_credential(db, auth.org_id, provider, key or None)
    record_audit_log(db, action="ai_provider.configure", resource_type="ai_provider",
                     resource_id=provider, actor_user_id=auth.user_id, actor_org_id=auth.org_id)
    db.commit()
    return view(db, auth.org_id, provider, row)


@router.post("/{provider}/test")
def test_provider(provider: ProviderId, ctx=Depends(manager)):
    auth, db = ctx
    row = db.get(AIProviderSetting, (auth.org_id, provider))
    if row is None:
        raise HTTPException(409, "Save provider settings first.")
    try:
        models = catalog(db, auth.org_id, provider, row)
        row.catalog = models
        row.last_status = ("model_unavailable" if not models or
                           (row.model and not any(m["id"] == row.model for m in models)) else "connected")
    except ProviderError as exc:
        row.catalog = []
        row.last_status = public_provider_error_code(exc)
    row.last_checked_at = datetime.now(timezone.utc)
    record_audit_log(db, action="ai_provider.test", resource_type="ai_provider", resource_id=provider,
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, metadata={"status": row.last_status})
    db.commit()
    return view(db, auth.org_id, provider, row)


@router.get("/usage/summary")
def usage(ctx=Depends(manager)):
    from sqlalchemy import func
    auth, db = ctx
    rows = (db.query(AIProviderCall.provider, AIProviderCall.model, AIProviderCall.status,
                     func.count(AIProviderCall.id), func.sum(AIProviderCall.total_tokens),
                     func.avg(AIProviderCall.latency_ms), func.sum(AIProviderCall.estimated_cost_usd))
            .filter(AIProviderCall.organization_id == auth.org_id)
            .group_by(AIProviderCall.provider, AIProviderCall.model, AIProviderCall.status).all())
    return {"calls": [{"provider": p, "model": m, "status": s, "count": n, "tokens": tokens,
                       "average_latency_ms": round(latency) if latency is not None else None,
                       "estimated_cost_usd": cost} for p, m, s, n, tokens, latency, cost in rows]}


class DraftAssistance(BaseModel):
    fields: RFQDraftFields
    selection: dict


class RFQSuggestion(BaseModel):
    description: str = Field(min_length=1, max_length=4000)


@router.post("/rfq-draft")
def assist_draft(body: DraftAssistance, auth=Depends(require_trade_capability("buyer")), db=Depends(get_rls_db)):
    import json

    from app.services.ai_routing import config_for, parse_request, plan_route, run_with_recovery, split_model
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if not (body.fields.title or body.fields.category_slug):
        raise HTTPException(422, "Enter a commodity or title first.")
    try:
        validate_request_selection(db, auth.org_id, body.selection)
        provider, model = body.selection.get("selected_provider"), body.selection.get("selected_model")
        prompt = ("Draft an editable RFQ description using only these supplied fields. Do not publish.\n"
                  + json.dumps(body.fields.model_dump(mode="json", exclude_none=True)))
        if body.fields.quantity is not None and body.fields.unit:
            # Keep the quantity and unit adjacent for literal evidence validation.
            # JSON separates them into different properties.
            prompt += f"\nRequested quantity: {body.fields.quantity:f} {body.fields.unit}."
        prompt += "\nDo not add prices, quantities, contacts or other facts that were not supplied."
        if "routing" in body.selection:
            routing = parse_request(body.selection["routing"]).model_copy(update={"data_class": "private"})
            manual = provider + "|" + model if provider and model else None
            primary, fallbacks, _, budgets = plan_route(db, auth.org_id, routing, "text",
                body.selection.get("policy_mode", "local_only"), manual)
            if not primary:
                if manual:
                    raise ProviderError("model_unavailable")
                commodity = body.fields.title or body.fields.category_slug
                description = f"We are seeking {commodity}"
                if body.fields.quantity:
                    description += f" in a quantity of {body.fields.quantity} {body.fields.unit or ''}".rstrip()
                if body.fields.destination_country:
                    description += f" for delivery to {body.fields.destination_country}"
                return {"description": description + ". Please confirm grade, packaging, quality certificates and availability.",
                        "provider": "template"}
            def execute(key, delta):
                p, m = split_model(key)
                setting = db.get(AIProviderSetting, (auth.org_id, p))
                structured = bool(setting and any(x.get("id") == m and x.get("structured") is True
                                                  for x in setting.catalog))
                instruction = ('\nReturn only a JSON object with a "description" string.' if structured else "")
                def validate(answer: str) -> str:
                    try:
                        return RFQSuggestion.model_validate_json(answer).description
                    except ValueError as exc:
                        raise ProviderError("invalid_response") from exc
                return complete(db, auth.org_id, p, m, key in budgets, prompt + instruction,
                    max_tokens=180, cloud_budget_usd=budgets.get(key, 0), request_type="rfq", data_class="private",
                    validate_output=validate if structured else None,
                    output_schema=RFQSuggestion.model_json_schema() if structured and p == "agroverse_native" else None)
            (answer, used, _), _ = run_with_recovery(primary, fallbacks, config_for(db, auth.org_id), execute)
        else:
            if not provider or not model:
                raise ProviderError("invalid_selection")
            def validate_manual(answer: str) -> str:
                try:
                    return RFQSuggestion.model_validate_json(answer).description
                except ValueError as exc:
                    raise ProviderError("invalid_response") from exc
            answer, used, _ = complete(db, auth.org_id, provider, model,
                body.selection.get("cloud_consent") is True, prompt, max_tokens=180,
                cloud_budget_usd=body.selection.get("cloud_budget_usd") or 0, request_type="rfq",
                validate_output=validate_manual if provider == "agroverse_native" else None,
                output_schema=RFQSuggestion.model_json_schema() if provider == "agroverse_native" else None)
        db.commit()
        return {"description": answer[:4000], "provider": used}
    except ProviderError as exc:
        db.commit()
        raise HTTPException(422, f"AI provider: {exc}") from exc
