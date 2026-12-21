"""Durable ingestion of verified aggregate trade-flow observations.

This module is intentionally separate from the in-memory adapter registry.  The
registry is useful for request-scoped research; scheduled imports use this
service so every row retains the source and retrieval metadata needed for an
audit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from sqlalchemy import text, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import TradeObservation

from .adapters import normalize_hs_digits
from .schemas import (
    AdapterMode,
    AggregateTradeFlow,
    DataCategory,
    DataSourceId,
    ProvenanceMetadata,
)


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
    commit: bool = True,
) -> IngestionSummary:
    """Upsert aggregate flows while keeping contacts out of this table."""

    inserted = updated = skipped = 0
    for flow in flows:
        provenance = flow.provenance
        if provenance.data_category != DataCategory.AGGREGATE_TRADE_FLOW:
            skipped += 1
            continue

        period_label = _period_label(flow)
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

        identity = (
            "source_id",
            "dataset_id",
            "hs_code",
            "reporter_country",
            "partner_country",
            "period_label",
            "trade_flow",
        )
        identity_filters = [getattr(TradeObservation, key) == values[key] for key in identity]
        identity_filters.append(TradeObservation.observation_type == DataCategory.AGGREGATE_TRADE_FLOW.value)
        identity_columns = [getattr(TradeObservation, key) for key in identity]
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            insert = postgresql_insert
        elif dialect == "sqlite":
            insert = sqlite_insert
        else:
            raise RuntimeError(f"Atomic trade-flow ingestion is unsupported for database dialect '{dialect}'.")

        insert_stmt = (
            insert(TradeObservation)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=identity_columns,
                index_where=text("observation_type = 'aggregate_trade_flow'"),
            )
            .returning(TradeObservation.id)
        )
        update_values = {key: value for key, value in values.items() if key not in identity}

        # INSERT .. ON CONFLICT is the serialization point. If another writer
        # already inserted this observation, update that row. Retry if a
        # concurrent delete removes it between the conflict and the update.
        for attempt in range(2):
            inserted_id = db.execute(insert_stmt).scalar_one_or_none()
            if inserted_id is not None:
                inserted += 1
                break
            existing = db.query(TradeObservation).filter(*identity_filters).with_for_update().first()
            if existing:
                previous = existing.raw_payload if isinstance(existing.raw_payload, dict) else {}
                incoming = values["raw_payload"]
                fields = ("quantity", "quantity_unit", "value_usd")
                history = list(previous.get("_revision_history", []))
                if any(previous.get(k) != incoming.get(k) for k in fields):
                    history.append({"replaced_at": datetime.now(UTC).isoformat(),
                                    "values": {k: previous.get(k) for k in fields},
                                    "retrieved_at": existing.retrieved_at.isoformat()})
                if history:
                    update_values["raw_payload"] = {**incoming, "_revision_history": history[-20:]}
            result = db.execute(
                update(TradeObservation).where(*identity_filters).values(**update_values)
            )
            if result.rowcount:
                updated += 1
                break
            if attempt == 1:
                raise RuntimeError("Trade observation disappeared while applying an atomic upsert.")

    if commit:
        db.commit()
    else:
        db.flush()
    return IngestionSummary(inserted=inserted, updated=updated, skipped=skipped)


def _parse_period_label(label: str) -> tuple[int, int | None]:
    parts = (label or "").strip().split("-", 1)
    try:
        year = int(parts[0])
    except ValueError:
        year = 2025
    month: int | None = None
    if len(parts) == 2:
        try:
            parsed_month = int(parts[1])
            if 1 <= parsed_month <= 12:
                month = parsed_month
        except ValueError:
            month = None
    return year, month


def read_aggregate_flows(
    db: Session,
    *,
    hs_code: str | None = None,
    reporter_country: str | None = None,
    partner_country: str | None = None,
    include_demo: bool = True,
    limit: int = 200,
) -> list[AggregateTradeFlow]:
    """Read persisted aggregate trade-flow observations from PostgreSQL."""
    query = db.query(TradeObservation).filter(
        TradeObservation.observation_type == DataCategory.AGGREGATE_TRADE_FLOW.value,
        TradeObservation.is_public_aggregate.is_(True),
        # The shared adapter registry has no tenant context.
        TradeObservation.organization_id.is_(None),
    )
    if not include_demo:
        query = query.filter(TradeObservation.is_demo.is_(False))
    if hs_code:
        hs_prefix = normalize_hs_digits(hs_code)
        if hs_prefix:
            query = query.filter(TradeObservation.hs_code.startswith(hs_prefix))
    if reporter_country:
        query = query.filter(TradeObservation.reporter_country == reporter_country.strip().upper())
    if partner_country:
        query = query.filter(TradeObservation.partner_country == partner_country.strip().upper())

    rows = (
        query.order_by(TradeObservation.retrieved_at.desc(), TradeObservation.created_at.desc())
        .limit(limit)
        .all()
    )
    results: list[AggregateTradeFlow] = []
    for row in rows:
        if isinstance(row.raw_payload, dict) and "provenance" in row.raw_payload:
            try:
                results.append(AggregateTradeFlow.model_validate(row.raw_payload))
                continue
            except Exception:
                pass

        try:
            source_id = DataSourceId(row.source_id)
        except ValueError:
            source_id = DataSourceId.UN_COMTRADE
        year, month = _parse_period_label(row.period_label)
        flow_dir = row.trade_flow if row.trade_flow in {"export", "import", "re-export", "re-import", "production"} else "export"
        results.append(
            AggregateTradeFlow(
                id=str(row.id),
                commodity_name=row.commodity_name,
                hs_code=row.hs_code,
                category=row.category_slug,
                reporter_country=row.reporter_country,
                partner_country=row.partner_country or "WORLD",
                trade_flow=flow_dir,
                period_year=year,
                period_month=month,
                quantity=float(row.quantity_mt) if row.quantity_mt is not None else None,
                quantity_unit=row.quantity_unit or "MT",
                value_usd=float(row.trade_value_usd) if row.trade_value_usd is not None else None,
                provenance=ProvenanceMetadata(
                    source_id=source_id,
                    source_name=row.source_name,
                    source_url=row.provenance_url,
                    dataset_id=row.dataset_id,
                    license_name=row.license_name or row.license_terms,
                    terms_summary=row.license_terms,
                    mode=AdapterMode.MANUAL_IMPORT,
                    data_category=DataCategory.AGGREGATE_TRADE_FLOW,
                    retrieved_at=row.retrieved_at,
                    is_demo=row.is_demo,
                ),
            )
        )
    return results
