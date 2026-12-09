"""Durable ingestion of verified aggregate trade-flow observations.

This module is intentionally separate from the in-memory adapter registry.  The
registry is useful for request-scoped research; scheduled imports use this
service so every row retains the source and retrieval metadata needed for an
audit.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import TradeObservation

from .schemas import AggregateTradeFlow, DataCategory


@dataclass(frozen=True)
class IngestionSummary:
    inserted: int = 0
    updated: int = 0
    skipped: int = 0

    @property
    def written(self) -> int:
        return self.inserted + self.updated


def _period_label(flow: AggregateTradeFlow) -> str:
    if flow.period_month:
        return f"{flow.period_year:04d}-{flow.period_month:02d}"
    return str(flow.period_year)


def persist_aggregate_flows(
    db: Session,
    flows: Iterable[AggregateTradeFlow],
    *,
    organization_id: UUID | None = None,
) -> IngestionSummary:
    """Upsert aggregate flows while keeping contacts out of this table."""

    inserted = updated = skipped = 0
    for flow in flows:
        provenance = flow.provenance
        if provenance.data_category != DataCategory.AGGREGATE_TRADE_FLOW:
            skipped += 1
            continue

        period_label = _period_label(flow)
        existing = (
            db.query(TradeObservation)
            .filter(
                TradeObservation.source_id == provenance.source_id.value,
                TradeObservation.dataset_id == provenance.dataset_id,
                TradeObservation.hs_code == flow.hs_code,
                TradeObservation.reporter_country == flow.reporter_country,
                TradeObservation.partner_country == flow.partner_country,
                TradeObservation.period_label == period_label,
                TradeObservation.trade_flow == flow.trade_flow,
            )
            .first()
        )

        values = {
            "source_id": provenance.source_id.value,
            "source_name": provenance.source_name,
            "dataset_id": provenance.dataset_id,
            "observation_type": provenance.data_category.value,
            "commodity_name": flow.commodity_name,
            "category_slug": flow.category,
            "hs_code": flow.hs_code,
            "reporter_country": flow.reporter_country,
            "partner_country": flow.partner_country,
            "trade_value_usd": Decimal(str(flow.value_usd)) if flow.value_usd is not None else None,
            "quantity_mt": (
                Decimal(str(flow.quantity))
                if flow.quantity is not None and (flow.quantity_unit or "").upper() in {"MT", "T", "TONNE", "TONNES"}
                else None
            ),
            "quantity_unit": flow.quantity_unit,
            "period_label": period_label,
            "trade_flow": flow.trade_flow,
            "license_terms": provenance.terms_summary,
            "license_name": provenance.license_name,
            "provenance_url": provenance.source_url,
            "is_public_aggregate": True,
            "retrieved_at": provenance.retrieved_at,
            "is_demo": provenance.is_demo,
            "organization_id": organization_id,
            "raw_payload": flow.model_dump(mode="json"),
        }
        if existing is None:
            db.add(TradeObservation(**values))
            inserted += 1
        else:
            for key, value in values.items():
                setattr(existing, key, value)
            updated += 1

    db.commit()
    return IngestionSummary(inserted=inserted, updated=updated, skipped=skipped)
