"""AGROVERSE AI — Role 4: Trade Intelligence & AI package.

Provides:
- Authorized trade data source adapters (APEDA, DGFT, UN Comtrade, FAOSTAT, opt-in directories)
- Strict agriculture-only HS code & category taxonomy validation
- Buyer-supplier discovery & explainable matching engine
- Research queue job runner with provenance tracking
- Optional AI adapter (local Ollama, OpenAI-compatible, deterministic zero-key fallback)
- User-controlled outreach draft generation with mandatory manual approval gate
- FastAPI router & dependency injection hooks for @backend integration
"""

from .adapters import (
    APEDAAdapter,
    BaseTradeDataAdapter,
    DGFTAdapter,
    FAOSTATAdapter,
    OptInDirectoryAdapter,
    SlidingWindowRateLimiter,
    TradeDataAdapterRegistry,
    UNComtradeAdapter,
)
from .ai_adapter import (
    AIAdapterManager,
    BaseAIAdapter,
    DeterministicFallbackAIAdapter,
    OllamaAIAdapter,
    OpenAICompatibleAIAdapter,
)
from .matching import MatchingEngine, matching_service
from .outreach import (
    ApprovalRequiredError,
    BulkOutreachProhibitedError,
    OptOutViolationError,
    OutreachDraftService,
    OutreachPermissionError,
    OutreachTransport,
)
from .research_runner import (
    InMemoryResearchJobStore,
    ResearchJobRunner,
    ResearchJobStore,
)
from .router import TradeAIContext, TradeAIDependencies, create_trade_ai_router, router
from .taxonomy import (
    AgricultureTaxonomy,
    NonAgriculturalGoodsError,
    is_agricultural_hs_code,
    resolve_hs_suggestions,
    validate_agricultural_item,
)

__all__ = [
    "AIAdapterManager",
    "APEDAAdapter",
    "AgricultureTaxonomy",
    "ApprovalRequiredError",
    "BaseAIAdapter",
    "BaseTradeDataAdapter",
    "BulkOutreachProhibitedError",
    "DGFTAdapter",
    "DeterministicFallbackAIAdapter",
    "FAOSTATAdapter",
    "InMemoryResearchJobStore",
    "MatchingEngine",
    "NonAgriculturalGoodsError",
    "OllamaAIAdapter",
    "OpenAICompatibleAIAdapter",
    "OptInDirectoryAdapter",
    "OptOutViolationError",
    "OutreachDraftService",
    "OutreachPermissionError",
    "OutreachTransport",
    "ResearchJobRunner",
    "ResearchJobStore",
    "SlidingWindowRateLimiter",
    "TradeAIContext",
    "TradeAIDependencies",
    "TradeDataAdapterRegistry",
    "UNComtradeAdapter",
    "create_trade_ai_router",
    "is_agricultural_hs_code",
    "matching_service",
    "resolve_hs_suggestions",
    "router",
    "validate_agricultural_item",
]
