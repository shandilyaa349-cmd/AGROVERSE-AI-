"""Schemas for evidence-backed agriculture prospect research.

The research slice deliberately reuses ASK evidence/provider contracts. A
publicly observed contact is never treated as consent, ownership, or
deliverability proof.
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

from app.trade_ai.ask.schemas import (
    BuyerActivityStatus,
    CompanyVerificationState,
    ContactObservation,
    FieldEvidence,
    LeadScoreBreakdown,
    NullFieldReason,
    RegistryCheckResult,
    SearchResultItem,
)
from app.trade_ai.taxonomy import validate_agricultural_item


class ResearchRole(str, Enum):
    BUYER = "buyer"
    SUPPLIER = "supplier"
    BOTH = "both"


class ContactResearchState(str, Enum):
    UNKNOWN = "unknown"
    OBSERVED_UNVERIFIED = "observed_unverified"


class ProspectResearchRequest(BaseModel):
    """Agriculture-only discovery input."""

    query: str = Field(min_length=2, max_length=400)
    commodity: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, max_length=64)
    hs_code: str | None = Field(default=None, min_length=2, max_length=12)
    country: str | None = Field(default=None, min_length=2, max_length=64)
    role: ResearchRole = ResearchRole.BUYER
    max_results: int = Field(default=10, ge=1, le=25)
    allowed_domains: list[str] = Field(default_factory=list, max_length=20)
    blocked_domains: list[str] = Field(default_factory=list, max_length=20)
    verify_registry: bool = False
    fetch_pages: bool = True

    @model_validator(mode="after")
    def require_agriculture_signal(self) -> "ProspectResearchRequest":
        validate_agricultural_item(
            hs_code=self.hs_code,
            category=self.category,
            product_name=self.commodity,
        )
        return self

    def resolved_category(self) -> str:
        return validate_agricultural_item(
            hs_code=self.hs_code,
            category=self.category,
            product_name=self.commodity,
        )

    def search_query(self) -> str:
        role = {
            ResearchRole.BUYER: "buyer",
            ResearchRole.SUPPLIER: "supplier",
            ResearchRole.BOTH: "buyer supplier",
        }[self.role]
        parts = [self.query, self.commodity, self.category, self.hs_code]
        return " ".join([*(part.strip() for part in parts if part and part.strip()), role, "agriculture"])


class ResearchProspect(BaseModel):
    """A page-backed prospect with field-level evidence and explicit gaps."""

    prospect_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = Field(min_length=2, max_length=240)
    website: str | None = None
    country_code: str | None = None
    role: ResearchRole
    category: str
    hs_code: str | None = None
    buyer_activity_status: BuyerActivityStatus = BuyerActivityStatus.UNKNOWN
    verification_state: CompanyVerificationState = CompanyVerificationState.EVIDENCE_SUPPORTED
    contact_state: ContactResearchState = ContactResearchState.UNKNOWN
    contacts: list[ContactObservation] = Field(default_factory=list)
    evidences: list[FieldEvidence] = Field(default_factory=list)
    registry_checks: list[RegistryCheckResult] = Field(default_factory=list)
    null_reasons: dict[str, NullFieldReason] = Field(default_factory=dict)
    lead_score: LeadScoreBreakdown | None = None
    limitations: list[str] = Field(default_factory=list)


class ProspectResearchResponse(BaseModel):
    provider_used: str
    prospects: list[ResearchProspect] = Field(default_factory=list)
    search_results: list[SearchResultItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    degraded: bool = False


class ContactResearchRequest(BaseModel):
    """Request a re-fetch of explicitly supplied public pages."""

    company_id: UUID | None = None
    website_url: str | None = None
    urls: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def require_target(self) -> "ContactResearchRequest":
        if not self.company_id and not self.website_url and not self.urls:
            raise ValueError("Provide company_id, website_url, or at least one public URL.")
        return self


class ContactResearchResponse(BaseModel):
    company_id: UUID | None = None
    fetched_urls: list[str] = Field(default_factory=list)
    contacts: list[ContactObservation] = Field(default_factory=list)
    evidences: list[FieldEvidence] = Field(default_factory=list)
    contact_state: ContactResearchState = ContactResearchState.UNKNOWN
    unknown_fields: dict[str, NullFieldReason] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


class ResearchSourceOut(BaseModel):
    source_key: str
    name: str
    jurisdiction: str
    category: str
    base_url: str
    access_mode: str
    license_terms: str
    provides_company_contacts: bool
    provides_registry_verification: bool
    notes: str


class PersistedResearchMetadata(BaseModel):
    """Internal response metadata; no new database table is required."""

    prospect_ids: list[str] = Field(default_factory=list)
    evidence_count: int = 0
    contact_count: int = 0
    details: dict[str, Any] = Field(default_factory=dict)
