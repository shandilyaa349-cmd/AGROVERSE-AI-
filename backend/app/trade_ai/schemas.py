"""Pydantic v2 schemas for AGROVERSE AI Trade Intelligence & AI."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class DataSourceId(str, Enum):
    APEDA = "apeda"
    DGFT = "dgft"
    UN_COMTRADE = "un_comtrade"
    FAOSTAT = "faostat"
    OPT_IN_DIRECTORY = "opt_in_directory"


class AdapterMode(str, Enum):
    MANUAL_IMPORT = "manual_import"
    LIVE_WHEN_CONFIGURED = "live_when_configured"


class DataCategory(str, Enum):
    AGGREGATE_TRADE_FLOW = "aggregate_trade_flow"
    OPT_IN_CONTACT = "opt_in_contact"
    COMPLIANCE_REGISTRY = "compliance_registry"


class VerificationTier(str, Enum):
    UNVERIFIED = "unverified"
    PENDING_REVIEW = "pending_review"
    VERIFIED_REGISTRY = "verified_registry"
    VERIFIED_PREMIUM = "verified_premium"


class AvailabilityStatus(str, Enum):
    IN_STOCK = "in_stock"
    SEASONAL = "seasonal"
    MADE_TO_ORDER = "made_to_order"
    OUT_OF_STOCK = "out_of_stock"
    UNAVAILABLE = "unavailable"


class RateLimitPolicy(BaseModel):
    requests_per_minute: int = Field(ge=1)
    requests_per_day: int = Field(ge=1)
    burst_limit: int = Field(ge=1)
    notes: str = ""


class ProvenanceMetadata(BaseModel):
    source_id: DataSourceId
    source_name: str
    source_url: str
    dataset_id: str
    license_name: str
    terms_summary: str
    mode: AdapterMode
    data_category: DataCategory
    retrieved_at: datetime = Field(default_factory=utc_now)
    is_demo: bool = False
    notes: str | None = None


class AdapterStatus(BaseModel):
    source_id: DataSourceId
    source_name: str
    source_url: str
    data_category: DataCategory
    provides_contact_data: bool
    supports_live_api: bool
    live_configured: bool
    active_mode: AdapterMode
    license_name: str
    terms_summary: str
    rate_limit: RateLimitPolicy
    remaining_minute_quota: int
    remaining_day_quota: int


class AggregateTradeFlow(BaseModel):
    """Macro/aggregate trade observation (never an individual company lead)."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    commodity_name: str = Field(min_length=1, max_length=256)
    hs_code: str = Field(min_length=2, max_length=12)
    category: str = Field(min_length=1, max_length=64)
    reporter_country: str = Field(min_length=2, max_length=64)
    partner_country: str = Field(min_length=2, max_length=64)
    trade_flow: str = Field(pattern="^(export|import|re-export|re-import|production)$")
    period_year: int = Field(ge=1960, le=2100)
    period_month: int | None = Field(default=None, ge=1, le=12)
    quantity: float | None = Field(default=None, ge=0)
    quantity_unit: str | None = Field(default=None, max_length=32)
    value_usd: float | None = Field(default=None, ge=0)
    hs_version: str | None = Field(default=None, max_length=20)
    is_estimate: bool | None = None
    export_allowed: bool = False
    provenance: ProvenanceMetadata

    @field_validator("hs_code")
    @classmethod
    def normalize_hs_code(cls, value: str) -> str:
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) < 2:
            raise ValueError("HS code must contain at least 2 digits")
        return digits


class PermittedContactRecord(BaseModel):
    """Explicitly opt-in or marketplace-permitted business contact.

    Never fabricated; requires verifiable consent basis and opt-out clearance.
    """

    id: str = Field(default_factory=lambda: str(uuid4()))
    company_name: str = Field(min_length=2, max_length=256)
    country: str = Field(min_length=2, max_length=64)
    city: str | None = Field(default=None, max_length=128)
    contact_channel: str = Field(pattern="^(email|marketplace_message)$")
    contact_value: str = Field(min_length=3, max_length=256)
    consent_basis: str = Field(min_length=4, max_length=256)
    opt_in_verified: bool
    opt_out_checked: bool
    hs_codes: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    verification_tier: VerificationTier = VerificationTier.UNVERIFIED
    provenance: ProvenanceMetadata
    is_demo: bool = False


class AdapterFetchResult(BaseModel):
    source_id: DataSourceId
    status: str = Field(pattern="^(ok|not_configured|rate_limited|rejected|error)$")
    mode: AdapterMode
    message: str
    flows: list[AggregateTradeFlow] = Field(default_factory=list)
    contacts: list[PermittedContactRecord] = Field(default_factory=list)
    rejected_count: int = 0
    errors: list[str] = Field(default_factory=list)
    persisted_count: int = 0


class ManualFlowImportRequest(BaseModel):
    source_id: DataSourceId
    dataset_id: str | None = Field(default=None, max_length=128)
    is_demo: bool = False
    records: list[dict[str, Any]] = Field(min_length=1, max_length=1000)


class LiveFlowQueryRequest(BaseModel):
    source_id: DataSourceId
    hs_code: str = Field(min_length=2, max_length=12)
    reporter_country: str = Field(min_length=2, max_length=64)
    partner_country: str | None = Field(default=None, max_length=64)
    period_year: int = Field(default=2025, ge=1960, le=2100)


class MatchCandidate(BaseModel):
    """Supplier/product or buyer/RFQ candidate passed to the matching engine."""

    candidate_id: str
    company_id: str | None = None
    org_id: str
    company_name: str
    role: str = Field(pattern="^(supplier|buyer)$")
    product_name: str
    category: str
    hs_code: str
    origin_country: str
    destination_countries: list[str] = Field(default_factory=list)
    moq: float = Field(ge=0)
    unit: str = Field(min_length=1, max_length=32)
    availability: AvailabilityStatus = AvailabilityStatus.IN_STOCK
    verification_tier: VerificationTier = VerificationTier.UNVERIFIED
    certifications: list[str] = Field(default_factory=list)
    is_demo: bool = False

    @model_validator(mode="before")
    @classmethod
    def normalize_backend_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "product_name" not in normalized and "product_title" in normalized:
            normalized["product_name"] = normalized["product_title"]
        if "origin_country" not in normalized and "country" in normalized:
            normalized["origin_country"] = normalized["country"]
        if "hs_code" not in normalized and isinstance(normalized.get("hs_codes"), list) and normalized["hs_codes"]:
            normalized["hs_code"] = str(normalized["hs_codes"][0])
        if "destination_countries" not in normalized and "destination_markets" in normalized:
            normalized["destination_countries"] = normalized["destination_markets"]
        if "availability" not in normalized and "availability_status" in normalized:
            normalized["availability"] = normalized["availability_status"]
        return normalized


class MatchRequest(BaseModel):
    """Query or RFQ criteria to match against marketplace candidates."""

    rfq_id: str | None = None
    query_text: str | None = Field(default=None, max_length=256)
    category: str | None = Field(default=None, max_length=64)
    category_slug: str | None = Field(default=None, max_length=64)
    hs_code: str | None = Field(default=None, max_length=12)
    origin_country: str | None = Field(default=None, max_length=64)
    destination_country: str | None = Field(default=None, max_length=64)
    target_quantity: float | None = Field(default=None, gt=0)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=32)
    require_verified: bool = False
    include_demo: bool = True
    limit: int = Field(default=20, ge=1, le=100)

    def resolved_category(self) -> str | None:
        return self.category or self.category_slug

    def resolved_quantity(self) -> float | None:
        return self.target_quantity if self.target_quantity is not None else self.quantity


class MatchScoreBreakdown(BaseModel):
    hs_score: float = Field(ge=0.0, le=1.0)
    product_score: float = Field(ge=0.0, le=1.0)
    geo_score: float = Field(ge=0.0, le=1.0)
    moq_score: float = Field(ge=0.0, le=1.0)
    verification_score: float = Field(ge=0.0, le=1.0)
    total_score: float = Field(ge=0.0, le=1.0)


class MatchResult(BaseModel):
    candidate_id: str
    company_id: str | None = None
    org_id: str
    company_name: str
    product_name: str
    category: str
    hs_code: str
    origin_country: str
    moq: float
    unit: str
    availability: AvailabilityStatus
    verification_tier: VerificationTier
    is_demo: bool
    qualified: bool
    breakdown: MatchScoreBreakdown
    reasons: list[str] = Field(default_factory=list)
    disqualified_reasons: list[str] = Field(default_factory=list)


class ResearchJobType(str, Enum):
    AGGREGATE_TRADE_FLOW = "aggregate_trade_flow"
    RFQ_SUPPLIER_DISCOVERY = "rfq_supplier_discovery"
    HS_CORRIDOR_ANALYSIS = "hs_corridor_analysis"


class ResearchJobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ResearchJobCreate(BaseModel):
    job_type: ResearchJobType
    title: str = Field(min_length=3, max_length=200)
    hs_code: str | None = Field(default=None, max_length=12)
    category: str | None = Field(default=None, max_length=64)
    product_query: str | None = Field(default=None, max_length=256)
    origin_country: str | None = Field(default="IN", max_length=64)
    destination_country: str | None = Field(default=None, max_length=64)
    target_quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=32)
    use_ai_summary: bool = False


class ResearchFinding(BaseModel):
    finding_type: str = Field(pattern="^(aggregate_flow|candidate_match|taxonomy_insight)$")
    summary: str
    data: dict[str, Any]
    provenance: ProvenanceMetadata | None = None


class ResearchJobRecord(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid4()))
    org_id: str
    created_by_user_id: str
    job_type: ResearchJobType
    title: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: ResearchJobStatus = ResearchJobStatus.QUEUED
    findings: list[ResearchFinding] = Field(default_factory=list)
    ai_summary: str | None = None
    ai_provider_used: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AIProviderType(str, Enum):
    AUTO = "auto"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    DETERMINISTIC = "deterministic"


class AIStatusResponse(BaseModel):
    configured_mode: AIProviderType
    active_provider: str
    ollama_available: bool
    ollama_model: str | None = None
    openai_compatible_configured: bool
    deterministic_fallback_ready: bool = True
    requires_api_key_for_core_flows: bool = False


class OutreachChannel(str, Enum):
    EMAIL = "email"
    MARKETPLACE_MESSAGE = "marketplace_message"


class OutreachDraftStatus(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SENT = "sent"
    CANCELLED = "cancelled"


class OutreachDraftCreate(BaseModel):
    """Create a single-recipient outreach draft requiring manual approval."""

    recipient_org_id: str | None = Field(default=None, max_length=128)
    recipient_company: str = Field(min_length=2, max_length=256)
    recipient_contact: str = Field(min_length=3, max_length=256)
    channel: OutreachChannel = OutreachChannel.EMAIL
    consent_basis: str = Field(min_length=4, max_length=256)
    opt_in_verified: bool
    product_name: str = Field(min_length=2, max_length=256)
    hs_code: str = Field(min_length=2, max_length=12)
    rfq_id: str | None = Field(default=None, max_length=128)
    quantity_summary: str | None = Field(default=None, max_length=128)
    destination_country: str | None = Field(default=None, max_length=64)
    custom_notes: str | None = Field(default=None, max_length=1000)
    use_ai: bool = False
    is_bulk: bool = False


class OutreachDraftEdit(BaseModel):
    subject: str | None = Field(default=None, min_length=3, max_length=256)
    body: str | None = Field(default=None, min_length=10, max_length=8000)


class OutreachApprovalRequest(BaseModel):
    approval_confirmed: bool = False
    action: str | None = Field(default=None, pattern="^(approve|reject)$")
    approval_note: str | None = Field(default=None, max_length=500)

    def resolved_confirmed(self) -> bool:
        if self.action == "approve":
            return True
        if self.action == "reject":
            return False
        return self.approval_confirmed


class OutreachDraftRecord(BaseModel):
    draft_id: str = Field(default_factory=lambda: str(uuid4()))
    org_id: str
    created_by_user_id: str
    recipient_org_id: str | None = None
    recipient_company: str
    recipient_contact: str
    channel: OutreachChannel
    consent_basis: str
    opt_in_verified: bool
    product_name: str
    hs_code: str
    rfq_id: str | None = None
    subject: str
    body: str
    status: OutreachDraftStatus = OutreachDraftStatus.PENDING_APPROVAL
    ai_provider_used: str = "deterministic"
    manual_approval_required: bool = True
    approval_confirmed: bool = False
    approved_by_user_id: str | None = None
    approved_at: datetime | None = None
    approval_note: str | None = None
    rejected_by_user_id: str | None = None
    rejection_reason: str | None = None
    sent_at: datetime | None = None
    transport_receipt_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class OutreachSendResult(BaseModel):
    draft_id: str
    status: OutreachDraftStatus
    sent_at: datetime
    transport_receipt_id: str
    channel: OutreachChannel
    recipient_company: str
