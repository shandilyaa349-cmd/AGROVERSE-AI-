"""Catalog, company public vs private projections, product search, and category schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CategoryOut(BaseModel):
    slug: str
    name: str
    description: str
    hs_prefixes: list[str]
    sample_hs_codes: list[str]
    allowed_units: list[str]


class CompanyPublicOut(BaseModel):
    """Strictly approved public fields only. Never leaks private personal PII or raw docs."""

    id: uuid.UUID
    organization_id: uuid.UUID
    display_name: str
    company_type: str
    country: str
    state_province: Optional[str] = None
    city: Optional[str] = None
    description: Optional[str] = None
    primary_categories: list[str]
    export_markets: list[str]
    website: Optional[str] = None
    public_contact_email: Optional[str] = None
    public_contact_phone: Optional[str] = None
    show_public_rfqs: bool = False
    verification_status: str
    moderation_status: str
    is_demo: bool
    product_count: int = 0
    verified_badges: list[str] = Field(default_factory=list)
    verification_checked_at: Optional[datetime] = None
    verification_claims: list["PublicVerificationClaim"] = Field(default_factory=list)
    created_at: datetime


class PublicVerificationClaim(BaseModel):
    type: str
    scope: str
    status: str
    checked_at: datetime
    expires_at: Optional[date] = None
    source_url: Optional[str] = None


CompanyPublicOut.model_rebuild()


class CompanyPrivateOut(CompanyPublicOut):
    legal_name: str
    show_contact_publicly: bool
    iec_number: Optional[str] = None
    gstin_number: Optional[str] = None
    apeda_rcmc_number: Optional[str] = None


class CompanyCreateOrUpdate(BaseModel):
    legal_name: Optional[str] = Field(default=None, min_length=2, max_length=220)
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    company_type: Optional[str] = Field(default=None, pattern="^(buyer|supplier|both)$")
    country: Optional[str] = Field(default=None, min_length=2, max_length=80)
    state_province: Optional[str] = Field(default=None, max_length=100)
    city: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = Field(default=None, max_length=4000)
    primary_categories: Optional[list[str]] = None
    export_markets: Optional[list[str]] = None
    website: Optional[str] = Field(default=None, max_length=255)
    public_contact_email: Optional[str] = Field(default=None, max_length=255)
    public_contact_phone: Optional[str] = Field(default=None, max_length=40)
    show_contact_publicly: Optional[bool] = None
    show_public_rfqs: Optional[bool] = None
    iec_number: Optional[str] = Field(default=None, max_length=40)
    gstin_number: Optional[str] = Field(default=None, max_length=40)
    apeda_rcmc_number: Optional[str] = Field(default=None, max_length=60)


Incoterm = Literal["EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"]
IncotermsEdition = Literal["2010", "2020"]


class ProductTradeDetails(BaseModel):
    # Quantity uses the listing's unit. All values are supplier-declared.
    available_quantity: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    gst_rate_percent: Optional[Decimal] = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    incoterm: Optional[Incoterm] = None
    incoterms_edition: Optional[IncotermsEdition] = None
    named_place: Optional[str] = Field(default=None, max_length=160)
    lead_time_days: Optional[int] = Field(default=None, ge=0, le=3650)
    payment_terms: Optional[str] = Field(default=None, max_length=255)


class ProductCreate(ProductTradeDetails):
    title: str = Field(min_length=3, max_length=220)
    category_slug: str = Field(min_length=2, max_length=80)
    hs_code: str = Field(min_length=4, max_length=20)
    variety_grade: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=4000)
    origin_country: str = Field(default="IN", min_length=2, max_length=80)
    origin_state: Optional[str] = Field(default=None, max_length=100)
    destination_markets: list[str] = Field(default_factory=lambda: ["GLOBAL"])
    moq: Decimal = Field(gt=0)
    unit: str = Field(default="mt", min_length=1, max_length=30)
    price_min_usd: Optional[Decimal] = Field(default=None, ge=0)
    price_max_usd: Optional[Decimal] = Field(default=None, ge=0)
    availability_status: str = Field(
        default="in_stock",
        pattern="^(in_stock|seasonal|made_to_order|out_of_stock)$",
    )
    harvest_season: Optional[str] = Field(default=None, max_length=120)
    packaging_details: Optional[str] = Field(default=None, max_length=255)
    certifications: list[str] = Field(default_factory=list)


class ProductUpdate(ProductTradeDetails):
    title: Optional[str] = Field(default=None, min_length=3, max_length=220)
    category_slug: Optional[str] = Field(default=None, min_length=2, max_length=80)
    hs_code: Optional[str] = Field(default=None, min_length=4, max_length=20)
    variety_grade: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=4000)
    origin_country: Optional[str] = Field(default=None, min_length=2, max_length=80)
    origin_state: Optional[str] = Field(default=None, max_length=100)
    destination_markets: Optional[list[str]] = None
    moq: Optional[Decimal] = Field(default=None, gt=0)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=30)
    price_min_usd: Optional[Decimal] = Field(default=None, ge=0)
    price_max_usd: Optional[Decimal] = Field(default=None, ge=0)
    availability_status: Optional[str] = Field(
        default=None,
        pattern="^(in_stock|seasonal|made_to_order|out_of_stock)$",
    )
    harvest_season: Optional[str] = Field(default=None, max_length=120)
    packaging_details: Optional[str] = Field(default=None, max_length=255)
    certifications: Optional[list[str]] = None


class ProductDisclosureOut(BaseModel):
    """Explicitly describes what a marketplace product listing does not prove."""

    listing_type: str = "marketplace_listing"
    availability_basis: str = "supplier_declared"
    price_basis: str = "supplier_indicative_or_quote"
    government_record_status: str = "not_automatically_verified"
    claims_note: str = (
        "Listing details are marketplace/supplier claims. Supplier verification, government statistics, "
        "manual evidence, buyer demand, and agreed orders are separate records."
    )


class ProductOut(ProductTradeDetails):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    organization_id: uuid.UUID
    title: str
    slug: str
    category_slug: str
    hs_code: str
    variety_grade: Optional[str] = None
    description: Optional[str] = None
    origin_country: str
    origin_state: Optional[str] = None
    destination_markets: list[str]
    moq: Decimal
    unit: str
    price_min_usd: Optional[Decimal] = None
    price_max_usd: Optional[Decimal] = None
    availability_status: str
    harvest_season: Optional[str] = None
    packaging_details: Optional[str] = None
    certifications: list[str]
    moderation_status: str
    is_demo: bool
    supplier_name: Optional[str] = None
    supplier_verification_status: Optional[str] = None
    company_name: Optional[str] = None
    company_country: Optional[str] = None
    company_verification_status: Optional[str] = None
    company_type: Optional[str] = None
    disclosure: ProductDisclosureOut = Field(default_factory=ProductDisclosureOut)
    created_at: datetime
