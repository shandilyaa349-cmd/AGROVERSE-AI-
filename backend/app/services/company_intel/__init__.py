"""Autonomous Company Intelligence Engine — provider adapters, matching, scoring, and queue."""

from .base import (
    BaseIntelProvider,
    CompanyCandidate,
    EvidenceRef,
    ProviderCapabilities,
    ProviderQueryResult,
    ProviderStatus,
    VerificationState,
)
from .registry import IntelProviderRegistry, get_intel_provider_registry

__all__ = [
    "BaseIntelProvider",
    "CompanyCandidate",
    "EvidenceRef",
    "IntelProviderRegistry",
    "ProviderCapabilities",
    "ProviderQueryResult",
    "ProviderStatus",
    "VerificationState",
    "get_intel_provider_registry",
]
