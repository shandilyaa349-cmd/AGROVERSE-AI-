"""Explicit boundaries for trade execution integrations.

These are capability descriptors only. No provider calls or execution actions
are exposed until an operator completes provider onboarding and legal review.
"""

from __future__ import annotations

TRADE_EXECUTION_DISCLAIMER = (
    "AGROVERSE AI records agreed trade terms and manual document/shipment milestones only. "
    "Payment processing, escrow, trade finance, customs filing, freight booking, carrier tracking, "
    "insurance, and document automation are not active or connected."
)


TRADE_EXECUTION_INTEGRATIONS: tuple[dict[str, object], ...] = (
    {
        "key": "payments",
        "name": "Payment processing",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "Offline bank-to-bank settlement notes only; no card, bank, or wallet execution.",
    },
    {
        "key": "escrow_trade_finance",
        "name": "Escrow & trade finance",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "No escrow, letters of credit, lending, or financing decisions are performed.",
    },
    {
        "key": "freight_booking",
        "name": "Freight & shipping booking",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "Shipment milestones are manually recorded; no carrier booking is submitted.",
    },
    {
        "key": "customs_documents",
        "name": "Customs & trade documents",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "Documents can be tracked manually; no customs or government filing is submitted.",
    },
    {
        "key": "cargo_insurance",
        "name": "Cargo insurance",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "No insurance quote, policy, underwriting, or claim workflow is active.",
    },
    {
        "key": "shipment_tracking",
        "name": "Carrier shipment tracking",
        "status": "not_connected",
        "enabled": False,
        "legal_review_required": True,
        "provider_review_required": True,
        "description": "Tracking references may be recorded as notes; carrier status is not queried live.",
    },
)
