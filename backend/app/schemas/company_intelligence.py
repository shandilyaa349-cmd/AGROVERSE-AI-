"""Pydantic v2 schemas for the Autonomous Company Intelligence Engine API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

VerificationState = Literal["verified", "estimated", "unverified", "unavailable"]


class EvidenceRefOut(BaseModel):
    source_id: str
    source_name: str
    url: str
    retrieved_at: str
    license_note: str = ""
    snippet: str = ""
    state: VerificationState = "verified"


class ProviderStatusOut(BaseModel):
    provider_id: str
    name: str
    status: Literal["available", "preview", "unavailable", "degraded"]
    configured: bool
    keyless: bool
    license_note: str
    official_docs_url: str
    reason: str
    capabilities: dict[str, bool]
    checked_at: str


class PublicApiCatalogItemOut(BaseModel):
    id: str
    name: str
    base_url: str
    auth: str
    domain: str
    license: str
    adapter_present: bool
    runtime_status: str


class ProvidersOverviewOut(BaseModel):
    providers: list[ProviderStatusOut]
    discovered_public_apis: list[PublicApiCatalogItemOut]


class CompanyCandidateIn(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    country: str | None = Field(default=None, max_length=4)
    jurisdiction: str | None = None
    registration_number: str | None = None
    lei: str | None = None
    cik: str | None = None
    iec: str | None = None
    gstin: str | None = None
    apeda_rcmc: str | None = None
    website: str | None = None
    address: str | None = None
    entity_status: str | None = None
    role_hint: str | None = None
    source_type: Literal["internal", "external"] = "external"
    verification_state: VerificationState = "unverified"
    public_emails: list[str] = Field(default_factory=list)
    public_phones: list[str] = Field(default_factory=list)
    commodities: list[str] = Field(default_factory=list)
    identifiers: dict[str, str] = Field(default_factory=dict)
    evidence: list[EvidenceRefOut] = Field(default_factory=list)


class CompanyCandidateOut(CompanyCandidateIn):
    confidence_score: float = 0.0
    raw_summary: dict[str, Any] = Field(default_factory=dict)


class DiscoverRequest(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    product: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=120)
    role_hint: str | None = Field(default=None, max_length=32)
    limit: int = Field(default=10, ge=1, le=25)
    provider_ids: list[str] | None = None
    persist: bool = True


class ProviderRunSummaryOut(BaseModel):
    provider_id: str
    status: VerificationState
    candidate_count: int
    message: str
    from_cache: bool
    http_status: int | None = None
    elapsed_ms: float = 0.0


class DiscoverResponse(BaseModel):
    query: str
    candidates: list[CompanyCandidateOut]
    matches: list[dict[str, Any]]
    providers: list[ProviderRunSummaryOut]


class VerifyCompanyRequest(BaseModel):
    name: str | None = Field(default=None, max_length=240)
    identifier: str | None = Field(default=None, max_length=80)
    identifier_type: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    provider_ids: list[str] | None = None
    persist: bool = True


class VerifyCompanyResponse(BaseModel):
    overall_status: VerificationState
    candidates: list[CompanyCandidateOut]
    evidence: list[EvidenceRefOut]
    providers: list[ProviderRunSummaryOut]


class EntityMatchRequest(BaseModel):
    candidates: list[CompanyCandidateIn] = Field(min_length=1, max_length=100)
    similarity_threshold: float = Field(default=0.85, ge=0.5, le=1.0)
    max_age_days: int = Field(default=30, ge=1, le=365)


class EntityMatchResponse(BaseModel):
    input_count: int
    deduplicated_count: int
    entities: list[CompanyCandidateOut]
    matches: list[dict[str, Any]]


class PublicContactRequest(BaseModel):
    website_url: str = Field(min_length=8, max_length=500)


class LeadScoreRequest(BaseModel):
    candidate: CompanyCandidateIn
    target_commodities: list[str] = Field(default_factory=list)
    target_countries: list[str] = Field(default_factory=list)


class ResearchJobCreateRequest(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    commodities: list[str] = Field(default_factory=list)
    provider_ids: list[str] | None = None
    use_ollama_summary: bool = True
    run_sync: bool = False
