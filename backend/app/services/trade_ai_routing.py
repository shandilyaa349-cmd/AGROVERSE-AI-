"""Route legacy trade-AI text calls through the organization budget and privacy policy."""
import uuid

from app.core.database import db_session_with_rls
from app.services.ai_providers import ProviderError, complete
from app.services.ai_routing import RoutingRequest, available, config_for, plan_route, split_model
from app.trade_ai.ai_adapter import AIAdapterManager, AIProviderUnavailableError
from app.trade_ai.schemas import AIProviderType, AIStatusResponse


class ScopedTradeAIManager(AIAdapterManager):
    def get_status(self, organization_id: str | None = None) -> AIStatusResponse:
        models = []
        if organization_id:
            org_id = uuid.UUID(organization_id)
            with db_session_with_rls(org_id=org_id, role="system") as db:
                models = [m for m in available(db, org_id, config_for(db, org_id)) if m.startswith("ollama|")]
        return AIStatusResponse(configured_mode=AIProviderType.AUTO,
            active_provider=(models[0].replace("|", ":") if models else
                             "deterministic" if self.allow_deterministic_fallback else "unavailable"),
            ollama_available=bool(models), ollama_model=split_model(models[0])[1] if models else None,
            openai_compatible_configured=False, deterministic_fallback_ready=self.allow_deterministic_fallback,
            requires_api_key_for_core_flows=not models and not self.allow_deterministic_fallback)

    def generate_safe(self, prompt: str, *, system_prompt: str = "", max_tokens: int = 350,
                      use_ai: bool = True, organization_id: str | None = None,
                      request_type: str = "research") -> tuple[str, str]:
        if use_ai and organization_id:
            org_id = uuid.UUID(organization_id)
            try:
                with db_session_with_rls(org_id=org_id, role="system") as db:
                    model, _, _, _ = plan_route(db, org_id, RoutingRequest(), "text", "local_only")
                    if model:
                        provider, name = split_model(model)
                        answer, used, _ = complete(db, org_id, provider, name, False, prompt,
                            system=system_prompt or "Use only supplied agricultural trade facts.",
                            max_tokens=max_tokens, request_type=request_type)
                        return answer, used
            except ProviderError:
                pass
        if use_ai and not self.allow_deterministic_fallback:
            raise AIProviderUnavailableError("No authorized local model completed the request.")
        return super().generate_safe(prompt, system_prompt=system_prompt, max_tokens=max_tokens, use_ai=False)
