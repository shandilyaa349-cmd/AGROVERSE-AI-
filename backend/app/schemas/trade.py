"""Trade workflow schemas: RFQs, quotes, inquiries, messages, orders, shipments."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.trade_execution import TRADE_EXECUTION_DISCLAIMER


class RFQCreate(BaseModel):
    title: str = Field(min_length=4, max_length=220)
    category_slug: str = Field(min_length=2, max_length=80)
    hs_code: Optional[str] = Field(default=None, min_length=4, max_length=20)
    description: Optional[str] = Field(default=None, max_length=4000)
    quantity: Decimal = Field(gt=0)
    unit: str = Field(default="mt", min_length=1, max_length=30)
    target_price_usd: Optional[Decimal] = Field(default=None, ge=0)
    origin_country_preference: Optional[str] = Field(default=None, max_length=80)
    destination_country: str = Field(min_length=2, max_length=80)
    incoterm: str = Field(default="FOB", min_length=2, max_length=20)
    delivery_timeline: Optional[str] = Field(default=None, max_length=120)
    is_public_to_suppliers: bool = True
    turnstile_token: Optional[str] = None


class RFQUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=4, max_length=220)
    description: Optional[str] = Field(default=None, max_length=4000)
    quantity: Optional[Decimal] = Field(default=None, gt=0)
    target_price_usd: Optional[Decimal] = Field(default=None, ge=0)
    delivery_timeline: Optional[str] = Field(default=None, max_length=120)
    status: Optional[str] = Field(
        default=None, pattern="^(open|quoted|negotiating|awarded|closed|cancelled)$"
    )


class RFQOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    buyer_org_id: uuid.UUID
    buyer_user_id: uuid.UUID
    title: str
    category_slug: str
    hs_code: Optional[str] = None
    description: Optional[str] = None
    quantity: Decimal
    unit: str
    target_price_usd: Optional[Decimal] = None
    origin_country_preference: Optional[str] = None
    destination_country: str
    incoterm: str
    delivery_timeline: Optional[str] = None
    status: str
    is_public_to_suppliers: bool
    is_demo: bool
    created_at: datetime


class QuoteCreate(BaseModel):
    product_id: Optional[uuid.UUID] = None
    unit_price_usd: Decimal = Field(gt=0)
    quantity_offered: Decimal = Field(gt=0)
    unit: str = Field(default="mt", min_length=1, max_length=30)
    moq_offered: Decimal = Field(default=Decimal("1.000"), gt=0)
    incoterm: str = Field(default="FOB", min_length=2, max_length=20)
    lead_time_days: int = Field(default=14, ge=1, le=365)
    valid_until: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class QuoteStatusPatch(BaseModel):
    status: str = Field(pattern="^(under_review|accepted|rejected|withdrawn)$")
    notes: Optional[str] = Field(default=None, max_length=2000)


class QuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rfq_id: uuid.UUID
    supplier_org_id: uuid.UUID
    supplier_company_id: uuid.UUID
    supplier_user_id: uuid.UUID
    product_id: Optional[uuid.UUID] = None
    unit_price_usd: Decimal
    quantity_offered: Decimal
    unit: str
    moq_offered: Decimal
    incoterm: str
    lead_time_days: int
    valid_until: Optional[date] = None
    notes: Optional[str] = None
    status: str
    is_demo: bool
    created_at: datetime


class InquiryCreate(BaseModel):
    subject: str = Field(min_length=2, max_length=220)
    supplier_org_id: Optional[uuid.UUID] = None
    buyer_org_id: Optional[uuid.UUID] = None
    rfq_id: Optional[uuid.UUID] = None
    product_id: Optional[uuid.UUID] = None
    initial_message: str = Field(min_length=1, max_length=4000)
    turnstile_token: Optional[str] = None


class InquiryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str
    buyer_org_id: uuid.UUID
    supplier_org_id: uuid.UUID
    rfq_id: Optional[uuid.UUID] = None
    product_id: Optional[uuid.UUID] = None
    status: str
    is_demo: bool
    created_at: datetime


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    attachment_file_id: Optional[uuid.UUID] = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    sender_user_id: uuid.UUID
    sender_org_id: uuid.UUID
    body: str
    attachment_file_id: Optional[uuid.UUID] = None
    is_demo: bool
    created_at: datetime


class OrderCreateFromQuote(BaseModel):
    quote_id: uuid.UUID
    payment_terms_note: str = Field(
        default="Offline bank-to-bank settlement (no live escrow or payment processing on AGROVERSE AI)",
        max_length=1000,
    )


class OrderStatusPatch(BaseModel):
    status: str = Field(
        pattern="^(agreed|docs_pending|in_preparation|dispatched|delivered|cancelled)$"
    )


class TradeExecutionIntegrationOut(BaseModel):
    key: str
    name: str
    status: str = "not_connected"
    enabled: bool = False
    legal_review_required: bool = True
    provider_review_required: bool = True
    description: str


class ShipmentStatusCreate(BaseModel):
    record_type: str = Field(pattern="^(shipment|document)$")
    doc_or_milestone_name: str = Field(min_length=2, max_length=160)
    status: str = Field(
        default="pending",
        pattern="^(pending|uploaded|verified|in_transit|cleared|delivered)$",
    )
    reference_note: Optional[str] = Field(default=None, max_length=1000)
    file_id: Optional[uuid.UUID] = None


class ShipmentStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    record_type: str
    doc_or_milestone_name: str
    status: str
    reference_note: Optional[str] = None
    file_id: Optional[uuid.UUID] = None
    updated_by_user_id: uuid.UUID
    created_at: datetime


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    rfq_id: Optional[uuid.UUID] = None
    quote_id: Optional[uuid.UUID] = None
    buyer_org_id: uuid.UUID
    supplier_org_id: uuid.UUID
    product_title: str
    category_slug: str
    quantity: Decimal
    unit: str
    agreed_unit_price_usd: Decimal
    agreed_total_usd: Decimal
    incoterm: str
    payment_terms_note: str
    status: str
    is_live_payment_enabled: bool = False
    disclaimer: str = TRADE_EXECUTION_DISCLAIMER
    is_demo: bool
    created_at: datetime
    shipment_statuses: list[ShipmentStatusOut] = Field(default_factory=list)
