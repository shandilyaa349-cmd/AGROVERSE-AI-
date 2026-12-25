"""Schemas for AGROVERSE AI V2.5 ASK workspace & Section 7 extensible integrations."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class ASKMode(str, Enum):
    AUTO = "auto"
    AGENT = "agent"
    SEARCH = "search"
    FETCH = "fetch"
    BROWSER = "browser"
    MONITOR = "monitor"
    RESEARCH = "research"
    DATASETS = "datasets"


class ASKDepth(str, Enum):
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"


class ASKRuntimeRole(str, Enum):
    ORCHESTRATOR = "orchestrator"
    BUYER_INTELLIGENCE = "buyer_intelligence"
    SUPPLIER_INTELLIGENCE = "supplier_intelligence"
    BROWSER_EXTRACTION = "browser_extraction"
    VERIFICATION = "verification"
    MATCHING_REPORTING_OUTREACH = "matching_reporting_outreach"


class NullFieldReason(str, Enum):
    NOT_FOUND = "not_found"
    RESTRICTED_MANUAL = "restricted_manual"
    NOT_APPLICABLE = "not_applicable"
    NOT_YET_CHECKED = "not_yet_checked"
    CAPTCHA_GATED = "captcha_gated"


class CompanyVerificationState(str, Enum):
    DISCOVERED = "discovered"
    EVIDENCE_SUPPORTED = "evidence_supported"
    PARTIALLY_VERIFIED = "partially_verified"
    REGISTRY_VERIFIED = "registry_verified"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"
    STALE = "stale"


class BuyerActivityStatus(str, Enum):
    ACTIVE = "active"
    POTENTIAL = "potential"
    UNKNOWN = "unknown"


class ProviderHealthStatus(str, Enum):
    NOT_INSTALLED = "not_installed"
    NOT_CONFIGURED = "not_configured"
    DISABLED = "disabled"
    CONNECTED = "connected"
    DEGRADED = "degraded"
    FAILED = "failed"
    UPDATE_AVAILABLE = "update_available"
    UNSUPPORTED = "unsupported"


class FieldEvidence(BaseModel):
    field_name: str
    field_value: Any
    source_url: str
    source_type: str
    provider_name: str
    excerpt: str | None = None
    record_period: str | None = None
    verification_status: str = "evidence_supported"
    confidence_reason: str = ""
    limitations: str | None = None
    is_conflicting: bool = False
    retrieved_at: datetime = Field(default_factory=utc_now)


class ContactObservation(BaseModel):
    contact_type: str = Field(pattern="^(email|phone|whatsapp|contact_page|social)$")
    normalized_value: str
    label: str = Field(default="general", pattern="^(general|sales|trade|purchase|support)$")
    syntax_valid: bool = True
    mx_checked: bool | None = None  # Explicitly NOT ownership proof
    domain_matches_website: bool | None = None
    is_published_official: bool = False
    source_url: str
    retrieved_at: datetime = Field(default_factory=utc_now)
    opt_out_status: str = Field(default="active", pattern="^(active|opted_out)$")
    notes: str = "Listed on public source; ownership/deliverability not probed."


class RegistryCheckResult(BaseModel):
    registry_type: str
    jurisdiction: str
    identifier_masked: str | None = None
    status: str = Field(pattern="^(verified|not_found|restricted_manual|pending|error|stale)$")
    source_url: str
    limitations: str | None = None
    checked_at: datetime = Field(default_factory=utc_now)
    raw_summary: dict[str, Any] = Field(default_factory=dict)


class LeadScoreBreakdown(BaseModel):
    identity_score: float = Field(ge=0.0, le=1.0)
    product_relevance_score: float = Field(ge=0.0, le=1.0)
    contact_availability_score: float = Field(ge=0.0, le=1.0)
    activity_score: float = Field(ge=0.0, le=1.0)
    freshness_score: float = Field(ge=0.0, le=1.0)
    overall_score: float = Field(ge=0.0, le=1.0)
    explanation: str
    country_score: float = Field(default=0.0, ge=0.0, le=1.0)
    trade_lane_score: float = Field(default=0.0, ge=0.0, le=1.0)
    match_reasons: list[str] = Field(default_factory=list)
    match_warnings: list[str] = Field(default_factory=list)


class DiscoveredCompanyProfile(BaseModel):
    """Section 5.6 field-level evidence company/lead profile (nullable fields + reasons)."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    legal_name: str
    trading_name: str | None = None
    website: str | None = None
    website_verified: bool = False
    address: str | None = None
    city: str | None = None
    state_region: str | None = None
    country_code: str | None = None
    company_type: str = Field(default="buyer", pattern="^(buyer|supplier|both)$")
    buyer_activity_status: BuyerActivityStatus = BuyerActivityStatus.UNKNOWN
    categories: list[str] = Field(default_factory=list)
    hs_codes: list[str] = Field(default_factory=list)
    origin_countries: list[str] = Field(default_factory=list)
    destination_countries: list[str] = Field(default_factory=list)
    moq_summary: str | None = None
    capacity_summary: str | None = None
    price_summary: str | None = None
    cin_llpin: str | None = None
    gstin: str | None = None
    iec: str | None = None
    apeda_rcmc: str | None = None
    fssai_license: str | None = None
    international_registry_id: str | None = None
    certifications: list[str] = Field(default_factory=list)
    documented_rfq: dict[str, Any] | None = None
    documented_shipment_date: str | None = None
    trading_partners: list[str] = Field(default_factory=list)
    verification_state: CompanyVerificationState = CompanyVerificationState.DISCOVERED
    approval_status: str = Field(default="private_research", pattern="^(private_research|pending_review|approved|rejected)$")
    last_verified_at: datetime | None = None
    contacts: list[ContactObservation] = Field(default_factory=list)
    registry_checks: list[RegistryCheckResult] = Field(default_factory=list)
    evidences: list[FieldEvidence] = Field(default_factory=list)
    null_reasons: dict[str, NullFieldReason] = Field(default_factory=dict)
    lead_score: LeadScoreBreakdown | None = None


class SearchRequest(BaseModel):
    tinyfish_only: bool = False
    allow_web_search: bool = True
    allow_paid_integrations: bool = False
    public_query: str | None = Field(default=None, max_length=400)
    supplier_hs: str | None = None
    query: str = Field(min_length=2, max_length=400)
    allowed_domains: list[str] = Field(default_factory=list)
    blocked_domains: list[str] = Field(default_factory=list)
    country: str | None = None
    language: str = "en"
    limit: int = Field(default=10, ge=1, le=50)
    include_public_web: bool = False


class SearchResultItem(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source_provider: str
    domain: str = ""
    retrieved_at: datetime = Field(default_factory=utc_now)


class SearchResponse(BaseModel):
    query: str
    provider_used: str
    results: list[SearchResultItem] = Field(default_factory=list)
    upstream_errors: list[str] = Field(default_factory=list)
    degraded: bool = False
    retry_after_seconds: float | None = Field(default=None, ge=0)


class FetchRequest(BaseModel):
    allow_paid_integrations: bool = False
    discovery_only: bool = False
    urls: list[str] = Field(min_length=1, max_length=10)
    format: str = Field(default="markdown", pattern="^(markdown|text|json)$")
    cache_preference: str = Field(default="prefer_cache", pattern="^(prefer_cache|bypass_cache)$")
    include_selectors: list[str] = Field(default_factory=list)
    exclude_selectors: list[str] = Field(default_factory=list)
    extract_links: bool = False
    extract_images: bool = False
    extract_metadata: bool = True


class FetchUrlResult(BaseModel):
    url: str
    final_url: str | None = None
    http_status: int | None = None
    ok: bool
    from_cache: bool = False
    format: str = "markdown"
    content: str = ""
    structured_data: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    links: list[str] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list)
    error: str | None = None
    retrieved_at: datetime = Field(default_factory=utc_now)


class FetchResponse(BaseModel):
    results: list[FetchUrlResult] = Field(default_factory=list)
    rejected_urls: list[str] = Field(default_factory=list)


class DatasetSchemaField(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    field_type: str = Field(default="string", pattern="^(string|number|boolean|url|email|list)$")
    required: bool = False
    description: str = ""


class DatasetRow(BaseModel):
    row_id: str = Field(default_factory=lambda: str(uuid4()))
    dedupe_key: str
    row_data: dict[str, Any]
    cell_provenance: dict[str, dict[str, Any]] = Field(default_factory=dict)
    null_reasons: dict[str, str] = Field(default_factory=dict)
    approval_status: str = Field(default="private", pattern="^(private|approved_for_marketplace|rejected)$")


class DatasetRunResult(BaseModel):
    dataset_name: str
    schema_fields: list[DatasetSchemaField]
    rows: list[DatasetRow] = Field(default_factory=list)
    partial: bool = False
    warnings: list[str] = Field(default_factory=list)


class MonitorEvalResult(BaseModel):
    rule_id: str
    target_value: str
    status: str = Field(pattern="^(unchanged|changed|failed)$")
    snapshot_hash: str | None = None
    diff_summary: str = ""
    snapshot_excerpt: str = ""
    alert_dedupe_key: str | None = None
    should_notify: bool = False
    error: str | None = None
    checked_at: datetime = Field(default_factory=utc_now)


class ASKBudgeConfig(BaseModel):
    max_records: int = Field(default=10, ge=1, le=50)
    max_time_seconds: int = Field(default=60, ge=5, le=900)
    max_llm_tokens: int = Field(default=2048, ge=128, le=16384)
    max_fetch_urls: int = Field(default=5, ge=1, le=600)


class RequirementFilters(BaseModel):
    buyer_country: str | None = Field(default=None, pattern="^[A-Z]{2}$")
    destination_country: str | None = Field(default=None, pattern="^[A-Z]{2}$")
    published_from: date | None = None
    published_to: date | None = None
    closing_from: date | None = None
    closing_to: date | None = None
    min_quantity_kg: float | None = Field(default=None, gt=0, le=1e15)

    @model_validator(mode="after")
    def validate_ranges(self) -> RequirementFilters:
        from app.core.country_reference import COUNTRIES
        for country in (self.buyer_country, self.destination_country):
            if country and country not in COUNTRIES:
                raise ValueError("Unsupported country code")
        if self.published_from and self.published_to and self.published_from > self.published_to:
            raise ValueError("Publication date range is reversed")
        if self.closing_from and self.closing_to and self.closing_from > self.closing_to:
            raise ValueError("Closing date range is reversed")
        return self


class ASKRunRequest(BaseModel):
    goal: str = Field(min_length=2, max_length=4000)
    public_leads_only: bool = False
    public_fetch_only: bool = False
    local_evidence_only: bool = False
    workspace_bounded: bool = False
    response_language: str | None = Field(default=None, pattern="^(en|hi|ar|fr|es|pt)$")
    document_context: str = Field(default="", max_length=8000)
    memory_context: str = Field(default="", max_length=1500)
    conversation_context: str = Field(default="", max_length=6000)
    listing_context: str = Field(default="", max_length=6000)
    previous_question: str = Field(default="", max_length=4000)
    prior_public_pages: list[FetchUrlResult] = Field(default_factory=list, max_length=10, exclude=True)
    prior_companies: list[DiscoveredCompanyProfile] = Field(default_factory=list, max_length=100, exclude=True)
    prior_buying_requirements: list[dict[str, Any]] = Field(default_factory=list, max_length=50, exclude=True)
    prior_search_requirements: dict[str, Any] = Field(default_factory=dict, exclude=True)
    sourcing_preferences: dict[str, str] = Field(default_factory=dict, exclude=True)
    mode: ASKMode = ASKMode.AUTO
    depth: ASKDepth = ASKDepth.STANDARD
    country: str | None = None
    countries: list[str] = Field(default_factory=list, max_length=50)
    origin_country: str | None = None
    commodity: str | None = None
    hs_code: str | None = None
    category_slug: str | None = None
    urls: list[str] = Field(default_factory=list)
    output_schema: list[DatasetSchemaField] = Field(default_factory=list)
    include_sites: list[str] = Field(default_factory=list)
    exclude_sites: list[str] = Field(default_factory=list)
    budget: ASKBudgeConfig = Field(default_factory=ASKBudgeConfig)
    ollama_model: str | None = None
    selected_provider: str | None = Field(default=None, max_length=32)
    selected_model: str | None = Field(default=None, max_length=160)
    cloud_consent: bool = False
    web_consent: bool = False
    directory_search_consent: bool = False
    requirement_filters: RequirementFilters | None = None
    cloud_budget_usd: float = Field(default=0, ge=0, le=1000)
    routing_blocked: bool = False
    has_images: bool = False
    policy_mode: str = Field(default="local_only", pattern="^(local_only|auto_local_first|plugin_mcp|cloud_authorized)$")
    agent_template: str | None = Field(default=None, max_length=64)
    reasoning_effort: str | None = Field(default=None, pattern="^(low|medium|high)$")


class ASKEvent(BaseModel):
    seq: int
    event_type: str = Field(
        pattern="^(plan|tool_start|tool_result|evidence|warning|budget|completed|failed|cancelled)$"
    )
    role: ASKRuntimeRole | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class ASKRunResult(BaseModel):
    goal: str
    mode_requested: ASKMode
    mode_executed: ASKMode
    language_detected: str = "en"
    status: str = Field(pattern="^(completed|partial|failed|cancelled)$")
    provider_used: str = "deterministic"
    degraded: bool = False
    agent_template: str | None = None
    sub_questions: list[str] = Field(default_factory=list)
    citation_audit: dict[str, Any] | None = None
    mcp_executions: list[dict[str, Any]] = Field(default_factory=list)
    contract_tracker: dict[str, Any] | None = None
    support_escalation: dict[str, Any] | None = None
    document_citations: list[dict[str, Any]] = Field(default_factory=list)
    plan_steps: list[str] = Field(default_factory=list)
    search_requirements: dict[str, Any] = Field(default_factory=dict)
    public_price_rows: list[dict[str, Any]] = Field(default_factory=list)
    answer_markdown: str
    search_results: list[SearchResultItem] = Field(default_factory=list)
    fetch_results: list[FetchUrlResult] = Field(default_factory=list)
    discovered_companies: list[DiscoveredCompanyProfile] = Field(default_factory=list)
    buying_requirements: list[dict[str, Any]] = Field(default_factory=list)
    evidences: list[FieldEvidence] = Field(default_factory=list)
    dataset_result: DatasetRunResult | None = None
    outreach_draft_preview: dict[str, Any] | None = None
    limitations: list[str] = Field(default_factory=list)
    usage_summary: dict[str, Any] = Field(default_factory=dict)
    events: list[ASKEvent] = Field(default_factory=list)


class PluginManifestV1(BaseModel):
    schema_version: str = Field(default="agroverse.plugin.v1", pattern="^agroverse\\.plugin\\.v1$")
    id: str = Field(min_length=2, max_length=80, pattern="^[a-z0-9][a-z0-9_-]*$")
    publisher: str = Field(min_length=2, max_length=100)
    semver: str = Field(min_length=5, max_length=32, pattern="^\\d+\\.\\d+\\.\\d+.*$")
    description: str = Field(min_length=4, max_length=500)
    license: str = Field(min_length=2, max_length=80)
    integration_type: str = Field(
        pattern="^(local_model|cloud_model|mcp_remote|mcp_stdio|plugin_manifest|business_connector)$"
    )
    capabilities: list[str] = Field(default_factory=list)
    config_schema: dict[str, Any] = Field(default_factory=dict)
    required_auth_scopes: list[str] = Field(default_factory=list)
    network_allowlist: list[str] = Field(default_factory=list)
    write_permissions: list[str] = Field(default_factory=list)
    min_agroverse_version: str = "1.0.0"
    checksum_sha256: str | None = None
    entrypoint_module: str | None = None
