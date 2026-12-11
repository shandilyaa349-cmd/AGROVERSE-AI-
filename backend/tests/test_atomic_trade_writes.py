"""Concurrency regressions for idempotent trade ingestion and order creation."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from typing import TypeVar

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.orders import _insert_order_once
from app.models import OrderRecord, TradeObservation
from app.trade_ai.ingestion import persist_aggregate_flows
from app.trade_ai.schemas import (
    AdapterMode,
    AggregateTradeFlow,
    DataCategory,
    DataSourceId,
    ProvenanceMetadata,
)

ResultT = TypeVar("ResultT")

def _flow() -> AggregateTradeFlow:
    return AggregateTradeFlow(
        commodity_name="Rice",
        hs_code="100630",
        category="rice",
        reporter_country="IN",
        partner_country="AE",
        trade_flow="export",
        period_year=2025,
        value_usd=120_000.0,
        provenance=ProvenanceMetadata(
            source_id=DataSourceId.UN_COMTRADE,
            source_name="UN Comtrade test fixture",
            source_url="https://comtradeplus.un.org/",
            dataset_id="concurrency-regression",
            license_name="Public data terms",
            terms_summary="Aggregate statistical data",
            mode=AdapterMode.MANUAL_IMPORT,
            data_category=DataCategory.AGGREGATE_TRADE_FLOW,
        ),
    )


def _concurrent_workers(work: Callable[[], ResultT], *, count: int = 8) -> list[ResultT]:
    barrier = Barrier(count)

    def synchronized_work() -> ResultT:
        barrier.wait(timeout=15)
        return work()

    with ThreadPoolExecutor(max_workers=count) as executor:
        return list(executor.map(lambda _index: synchronized_work(), range(count)))


def test_concurrent_trade_ingestion_upserts_one_observation(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'trade-ingestion.db'}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )
    TradeObservation.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def ingest() -> int:
        with sessions() as db:
            summary = persist_aggregate_flows(db, [_flow()])
            return summary.written

    assert _concurrent_workers(ingest) == [1] * 8
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(TradeObservation)) == 1
    engine.dispose()


def test_concurrent_order_creation_for_quote_inserts_one_order(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'order-create.db'}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )
    OrderRecord.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    quote_id = uuid.uuid4()
    rfq_id = uuid.uuid4()
    buyer_org_id = uuid.uuid4()
    supplier_org_id = uuid.uuid4()

    def create_order() -> bool:
        with sessions() as db:
            order = OrderRecord(
                order_number=f"AGV-{uuid.uuid4().hex[:8].upper()}",
                rfq_id=rfq_id,
                quote_id=quote_id,
                buyer_org_id=buyer_org_id,
                supplier_org_id=supplier_org_id,
                product_title="Rice",
                category_slug="rice",
                quantity=Decimal("10"),
                unit="MT",
                agreed_unit_price_usd=Decimal("500.00"),
                agreed_total_usd=Decimal("5000.00"),
                incoterm="FOB",
                status="agreed",
                is_live_payment_enabled=False,
                is_demo=False,
            )
            created_id = _insert_order_once(db, order)
            db.commit()
            return created_id is not None

    inserted = _concurrent_workers(create_order)
    assert sum(inserted) == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OrderRecord)) == 1
    engine.dispose()
