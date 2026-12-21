"""Tenant-scoped BI queries. Dates use UTC and amounts retain their source units."""
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import case, func, or_

from app.core.categories import AGRI_CATEGORIES
from app.models.ask import UsageRecord
from app.models.billing import BillingInvoice
from app.models.business_intelligence import BIArtifact
from app.models.intelligence import ResearchJob
from app.models.logistics import Shipment, ShipmentCost, ShipmentIssue
from app.models.marketplace import Company
from app.models.trade import RFQ, OrderRecord, Quote, ShipmentDocumentStatus
from app.services.market_workspace import market_rows, safe_source_url
from app.services.workspace_policy import permits, require

WIDGETS = ("overview", "procurement", "suppliers", "lanes", "documents", "research", "financial", "alerts")
DEFINITIONS = {
    "rfqs": "Authorized RFQs created in the period, including all statuses unless filtered.",
    "active_rfqs": "Period RFQs currently open, quoted or negotiating.",
    "quotations": "Distinct RFQ and supplier pairs with a quotation created in the period.",
    "converted_rfqs": "Period RFQs with at least one non-cancelled authorized linked order.",
    "conversion_pct": "Converted period RFQs divided by period RFQs, as a percentage.",
    "pending_quotations": "Quotation records currently submitted or under review, created in the period.",
    "active_buyers": "Distinct buyer organizations on authorized period RFQs.",
    "active_suppliers": "Distinct supplier organizations on authorized period quotations.",
    "response_observations": "RFQ and supplier pairs with a valid nonnegative first quotation response time.",
    "response_hours": "Mean hours from RFQ creation to the first observed quotation per RFQ and supplier in the period.",
    "orders": "Orders created in the period, excluding cancelled orders.",
    "shipments": "Non-cancelled shipments linked to non-cancelled period orders.",
    "delivery_observations": "Delivered shipments on period orders with both arrival dates recorded.",
    "on_time_pct": "Delivered shipments with actual arrival on or before estimated arrival divided by dated delivered shipments.",
    "document_observations": "Document checklist entries for non-cancelled period orders.",
    "verified_documents": "Verified document checklist entries for non-cancelled period orders.",
    "values": "Sum of recorded agreed order totals by original currency. These are not collected revenue.",
    "volume": "Sum of order quantities grouped by commodity and original unit.",
    "research": "Research jobs created in the period, grouped by current status.",
    "largest_supplier_pct": "Largest supplier share of non-cancelled period orders by count.",
}


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date = Field(default_factory=lambda: datetime.now(UTC).date() - timedelta(days=89))
    end: date = Field(default_factory=lambda: datetime.now(UTC).date())
    commodity: str = Field(default="", max_length=80)
    supplier: UUID | None = None
    buyer: UUID | None = None
    origin: str = Field(default="", max_length=80)
    destination: str = Field(default="", max_length=80)
    order_status: str = Field(default="", max_length=30)
    rfq_status: str = Field(default="", max_length=30)
    include_demo: bool = False

    @model_validator(mode="after")
    def valid_range(self):
        if self.end < self.start or (self.end - self.start).days > 366:
            raise ValueError("Choose a reporting period of up to 367 days.")
        if self.order_status and self.order_status not in {"agreed", "docs_pending", "in_preparation", "dispatched", "delivered", "cancelled"}:
            raise ValueError("Invalid order status.")
        if self.rfq_status and self.rfq_status not in {"open", "quoted", "negotiating", "awarded", "closed", "cancelled"}:
            raise ValueError("Invalid RFQ status.")
        return self


def access(member):
    for permission in ("rfq.read", "quote.read", "order.read"):
        require(member, permission)


def bounds(f):
    return (datetime.combine(f.start, time.min, UTC), datetime.combine(f.end + timedelta(days=1), time.min, UTC))


def queries(db, org, f):
    start, end = bounds(f)
    rfq = db.query(RFQ).filter(or_(RFQ.buyer_org_id == org, RFQ.id.in_(
        db.query(Quote.rfq_id).filter(Quote.supplier_org_id == org))),
        RFQ.created_at >= start, RFQ.created_at < end)
    order = db.query(OrderRecord).filter(or_(OrderRecord.buyer_org_id == org, OrderRecord.supplier_org_id == org),
                                          OrderRecord.created_at >= start, OrderRecord.created_at < end)
    if not f.include_demo:
        rfq, order = rfq.filter(RFQ.is_demo.is_(False)), order.filter(OrderRecord.is_demo.is_(False))
    if f.commodity:
        rfq, order = rfq.filter(RFQ.category_slug == f.commodity), order.filter(OrderRecord.category_slug == f.commodity)
    if f.buyer:
        rfq, order = rfq.filter(RFQ.buyer_org_id == f.buyer), order.filter(OrderRecord.buyer_org_id == f.buyer)
    if f.supplier:
        rfq = rfq.filter(RFQ.id.in_(db.query(Quote.rfq_id).filter(Quote.supplier_org_id == f.supplier)))
        order = order.filter(OrderRecord.supplier_org_id == f.supplier)
    if f.origin:
        rfq = rfq.filter(func.upper(RFQ.origin_country_preference) == f.origin.upper())
    if f.destination:
        rfq = rfq.filter(func.upper(RFQ.destination_country) == f.destination.upper())
    if f.origin or f.destination:
        ship = db.query(Shipment.order_id)
        if f.origin:
            ship = ship.filter(func.upper(Shipment.origin) == f.origin.upper())
        if f.destination:
            ship = ship.filter(func.upper(Shipment.destination) == f.destination.upper())
        lane_rfq = db.query(RFQ.id)
        if f.origin:
            lane_rfq = lane_rfq.filter(func.upper(RFQ.origin_country_preference) == f.origin.upper())
        if f.destination:
            lane_rfq = lane_rfq.filter(func.upper(RFQ.destination_country) == f.destination.upper())
        order = order.filter(or_(OrderRecord.id.in_(ship), OrderRecord.rfq_id.in_(lane_rfq)))
    if f.rfq_status:
        rfq = rfq.filter(RFQ.status == f.rfq_status)
        order = order.filter(OrderRecord.rfq_id.in_(db.query(RFQ.id).filter(RFQ.status == f.rfq_status)))
    if f.order_status:
        order = order.filter(OrderRecord.status == f.order_status)
        rfq = rfq.filter(RFQ.id.in_(db.query(OrderRecord.rfq_id).filter(
            or_(OrderRecord.buyer_org_id == org, OrderRecord.supplier_org_id == org),
            OrderRecord.status == f.order_status)))
    # Supplier organizations see quotations on their own records as well as buyer-side quotations.
    quote = db.query(Quote, RFQ).join(RFQ, RFQ.id == Quote.rfq_id).filter(
        or_(RFQ.buyer_org_id == org, Quote.supplier_org_id == org), Quote.created_at >= start, Quote.created_at < end)
    if not f.include_demo:
        quote = quote.filter(Quote.is_demo.is_(False), RFQ.is_demo.is_(False))
    if f.commodity:
        quote = quote.filter(RFQ.category_slug == f.commodity)
    if f.buyer:
        quote = quote.filter(RFQ.buyer_org_id == f.buyer)
    if f.supplier:
        quote = quote.filter(Quote.supplier_org_id == f.supplier)
    if f.origin:
        quote = quote.filter(func.upper(RFQ.origin_country_preference) == f.origin.upper())
    if f.destination:
        quote = quote.filter(func.upper(RFQ.destination_country) == f.destination.upper())
    if f.rfq_status:
        quote = quote.filter(RFQ.status == f.rfq_status)
    if f.order_status:
        quote = quote.filter(Quote.id.in_(db.query(OrderRecord.quote_id).filter(
            or_(OrderRecord.buyer_org_id == org, OrderRecord.supplier_org_id == org), OrderRecord.status == f.order_status)))
    return rfq, quote, order


def count(db, query):
    return db.query(func.count()).select_from(query.order_by(None).subquery()).scalar() or 0


def ratio(a, b):
    return round(100 * a / b, 1) if b else None


def decimal(value):
    return str(value) if value is not None else None


def dashboard(db, org, user, member, f, *, financial=True):
    access(member)
    rfq, quote, order = queries(db, org, f)
    live_orders = order.filter(OrderRecord.status != "cancelled")
    rfq_count, order_count = rfq.count(), live_orders.count()
    converted = rfq.filter(RFQ.id.in_(db.query(OrderRecord.rfq_id).filter(
        OrderRecord.status != "cancelled", or_(OrderRecord.buyer_org_id == org, OrderRecord.supplier_org_id == org)))).count()
    pairs = quote.with_entities(Quote.rfq_id, Quote.supplier_org_id,
        func.min(Quote.created_at).label("first_at"), func.max(case((Quote.status == "accepted", 1), else_=0)).label("accepted"))
    pairs = pairs.group_by(Quote.rfq_id, Quote.supplier_org_id).subquery()
    responses = db.query(func.count(), func.avg(func.extract("epoch", pairs.c.first_at - RFQ.created_at) / 3600)
                         ).select_from(pairs).join(RFQ, RFQ.id == pairs.c.rfq_id).filter(pairs.c.first_at >= RFQ.created_at).one()
    quote_count = db.query(func.count()).select_from(pairs).scalar() or 0
    order_ids = live_orders.with_entities(OrderRecord.id)
    shipments = db.query(Shipment).filter(Shipment.order_id.in_(order_ids), Shipment.status != "cancelled")
    known = shipments.filter(Shipment.status == "delivered", Shipment.actual_arrival.is_not(None),
                             Shipment.estimated_arrival.is_not(None))
    delivery_n = known.count()
    on_time = known.filter(Shipment.actual_arrival <= Shipment.estimated_arrival).count()
    doc_total = doc_verified = None
    if permits(member, "documents.read"):
        docs = db.query(ShipmentDocumentStatus).filter(ShipmentDocumentStatus.order_id.in_(order_ids),
                                                       ShipmentDocumentStatus.record_type == "document")
        doc_total, doc_verified = docs.count(), docs.filter(ShipmentDocumentStatus.status == "verified").count()
    start, end = bounds(f)
    jobs = None
    if permits(member, "research.read"):
        jobs = dict(db.query(ResearchJob.status, func.count()).filter(ResearchJob.organization_id == org,
            ResearchJob.job_type.like("ask_%"), ResearchJob.created_at >= start,
            ResearchJob.created_at < end).group_by(ResearchJob.status).all())
    week = func.date_trunc("week", func.timezone("UTC", RFQ.created_at))
    trend = [{"week": d.date().isoformat(), "rfqs": n} for d, n in
             rfq.with_entities(week.label("week"), func.count()).group_by("week").order_by("week").all()]
    volume = [{"commodity": c, "unit": u, "quantity": decimal(q), "observations": n} for c, u, q, n in
        live_orders.with_entities(OrderRecord.category_slug, OrderRecord.unit, func.sum(OrderRecord.quantity), func.count())
        .group_by(OrderRecord.category_slug, OrderRecord.unit).order_by(OrderRecord.category_slug, OrderRecord.unit).all()]
    suppliers = [{"id": str(s), "orders": n} for s, n in
        live_orders.with_entities(OrderRecord.supplier_org_id, func.count()).group_by(OrderRecord.supplier_org_id)
        .order_by(func.count().desc(), OrderRecord.supplier_org_id).limit(50).all()]
    values = costs = revenue = ai_costs = None
    if financial and permits(member, "billing.read"):
        values = [{"commodity": commodity, "currency": c, "amount": decimal(v), "observations": n}
            for commodity, c, v, n in live_orders.with_entities(OrderRecord.category_slug, OrderRecord.currency,
            func.sum(OrderRecord.agreed_total), func.count()).group_by(OrderRecord.category_slug, OrderRecord.currency).all()]
        # Costs belong to the recording organization, even when an order has two parties.
        costs = [{"currency": c, "basis": b, "amount": decimal(v), "observations": n} for c, b, v, n in
            db.query(ShipmentCost.currency, ShipmentCost.basis, func.sum(ShipmentCost.amount), func.count())
            .filter(ShipmentCost.owner_org_id == org, ShipmentCost.shipment_id.in_(shipments.with_entities(Shipment.id)),
                    ShipmentCost.created_at >= start, ShipmentCost.created_at < end)
            .group_by(ShipmentCost.currency, ShipmentCost.basis).all()]
        revenue = [{"currency": c, "amount_minor": int(v), "observations": n, "simulated": sim} for c, sim, v, n in
            db.query(BillingInvoice.currency, BillingInvoice.simulated, func.sum(BillingInvoice.amount_minor), func.count())
            .filter(BillingInvoice.organization_id == org, BillingInvoice.status == "paid",
                    BillingInvoice.created_at >= start, BillingInvoice.created_at < end)
            .group_by(BillingInvoice.currency, BillingInvoice.simulated).all()]
        ai_costs = [{"currency": "USD", "estimated": decimal(v), "observations": n} for v, n in
            db.query(func.sum(UsageRecord.estimated_cost_usd), func.count()).filter(
                UsageRecord.organization_id == org, UsageRecord.created_at >= start, UsageRecord.created_at < end,
                UsageRecord.is_estimated.is_(True)).all() if n]
    alerts = []
    today = datetime.now(UTC).date()
    for s in shipments.filter(Shipment.estimated_arrival < today, Shipment.actual_arrival.is_(None)).limit(30).all():
        alerts.append({"key": f"overdue:{s.id}:{s.estimated_arrival}", "rule": "Overdue recorded arrival",
                       "record_id": str(s.order_id), "url": f"/orders/{s.order_id}"})
    if doc_total is not None:
        for d in db.query(ShipmentDocumentStatus).filter(ShipmentDocumentStatus.order_id.in_(order_ids),
                ShipmentDocumentStatus.record_type == "document", ShipmentDocumentStatus.status.in_(["pending", "uploaded"])).limit(30).all():
            alerts.append({"key": f"document:{d.id}:{d.status}", "rule": "Document awaiting review",
                           "record_id": str(d.order_id), "url": f"/orders/{d.order_id}"})
    if jobs is not None and jobs.get("failed"):
        alerts.append({"key": f"research-failed:{f.start}:{f.end}:{jobs['failed']}",
                       "rule": "Research failures in period", "record_id": None, "url": "/ai-workspace?tab=tasks"})
    for issue in db.query(ShipmentIssue).filter(ShipmentIssue.owner_org_id == org,
            ShipmentIssue.shipment_id.in_(shipments.with_entities(Shipment.id)),
            ShipmentIssue.kind == "quantity", ShipmentIssue.status != "resolved").limit(30).all():
        alerts.append({"key": f"quantity:{issue.id}", "rule": "Unresolved quantity discrepancy",
                       "record_id": None, "url": "/trade-operations"})
    # Compare only prices with the same currency and unit for a given RFQ.
    differences = quote.filter(Quote.status.in_(["submitted", "under_review", "accepted"])).with_entities(
        Quote.rfq_id, Quote.currency, Quote.unit, func.min(Quote.unit_price), func.max(Quote.unit_price)
    ).group_by(Quote.rfq_id, Quote.currency, Quote.unit).having(
        func.count(func.distinct(Quote.supplier_org_id)) >= 2, func.min(Quote.unit_price) > 0,
        func.max(Quote.unit_price) >= 2 * func.min(Quote.unit_price)).limit(30).all()
    for rfq_id, currency, unit, low, high in differences:
        alerts.append({"key": f"quotes:{rfq_id}:{currency}:{unit}"[:120], "rule": "Large comparable quotation difference",
                       "record_id": str(rfq_id), "url": f"/rfqs/{rfq_id}"})
    midpoint = start + (end - start) / 2
    halves = db.query(case((pairs.c.first_at < midpoint, 0), else_=1).label("half"), func.count(),
        func.avg(func.extract("epoch", pairs.c.first_at - RFQ.created_at) / 3600)
    ).select_from(pairs).join(RFQ, RFQ.id == pairs.c.rfq_id).filter(
        pairs.c.first_at >= RFQ.created_at).group_by("half").all()
    h = {part: (n, avg) for part, n, avg in halves}
    if 0 in h and 1 in h and h[0][0] >= 3 and h[1][0] >= 3 and h[0][1] > 0 and h[1][1] >= h[0][1] * Decimal("1.25"):
        alerts.append({"key": f"response:{f.start}:{f.end}", "rule": "Quotation response time increased at least 25%",
                       "record_id": None, "url": "/rfqs"})
    ack = {r.key for r in db.query(BIArtifact.key).filter_by(organization_id=org, user_id=user, kind="alert")
           .filter(BIArtifact.key.in_([a["key"] for a in alerts])).all()}
    for alert in alerts:
        alert["acknowledged"] = alert["key"] in ack
    lanes = []
    if f.commodity in AGRI_CATEGORIES and (f.origin or f.destination):
        for row in market_rows(db, org_id=org, hs="", category=f.commodity, origin=f.origin.upper(),
                               destination=f.destination.upper(), include_demo=f.include_demo,
                               year_from=f.start.year, year_to=f.end.year, limit=20):
            row["source_url"] = safe_source_url(row.get("source_url"))
            lanes.append(row)
    return {"filters": f.model_dump(mode="json"), "generated_at": datetime.now(UTC).isoformat(),
        "definitions": DEFINITIONS, "metrics": {"rfqs": rfq_count,
        "active_rfqs": rfq.filter(RFQ.status.in_(["open", "quoted", "negotiating"])).count(),
        "quotations": quote_count, "pending_quotations": quote.filter(Quote.status.in_(["submitted", "under_review"])).count(),
        "orders": order_count, "converted_rfqs": converted, "conversion_pct": ratio(converted, rfq_count),
        "response_hours": round(float(responses[1]), 2) if responses[1] is not None else None,
        "response_observations": responses[0], "shipments": shipments.count(),
        "delivery_observations": delivery_n, "on_time_pct": ratio(on_time, delivery_n),
        "document_observations": doc_total, "verified_documents": doc_verified,
        "research": jobs, "active_buyers": count(db, rfq.with_entities(RFQ.buyer_org_id).distinct()),
        "active_suppliers": count(db, quote.with_entities(Quote.supplier_org_id).distinct()),
        "largest_supplier_pct": ratio(suppliers[0]["orders"], order_count) if suppliers else None},
        "trend": trend, "volume": volume, "suppliers": suppliers, "alerts": alerts, "external_trade": lanes,
        "financial": {"order_values": values, "logistics_costs": costs, "paid_invoices": revenue, "ai_costs": ai_costs},
        "synthetic_included": f.include_demo}


def supplier_profiles(db, org, member, f, offset=0, limit=25):
    access(member)
    _, quotes, orders = queries(db, org, f)
    orders = orders.filter(OrderRecord.status != "cancelled")
    ids = quotes.with_entities(Quote.supplier_org_id).union(orders.with_entities(OrderRecord.supplier_org_id)).subquery()
    total = db.query(func.count()).select_from(ids).scalar() or 0
    page = [r[0] for r in db.query(ids.c[0]).order_by(ids.c[0]).offset(offset).limit(limit).all()]
    if not page:
        return {"items": [], "total": total}
    companies = {ident: (name, status) for ident, name, status in db.query(
        Company.organization_id, Company.display_name, Company.verification_status
    ).filter(Company.organization_id.in_(page)).all()}
    pairs = quotes.filter(Quote.supplier_org_id.in_(page)).with_entities(
        Quote.supplier_org_id.label("supplier"), Quote.rfq_id.label("rfq"),
        func.min(Quote.created_at).label("first_at"),
        func.max(case((Quote.status == "accepted", 1), else_=0)).label("accepted")
    ).group_by(Quote.supplier_org_id, Quote.rfq_id).subquery()
    qstats = {r[0]: r[1:] for r in db.query(pairs.c.supplier, func.count(), func.sum(pairs.c.accepted),
        func.avg(case((pairs.c.first_at >= RFQ.created_at, func.extract("epoch", pairs.c.first_at - RFQ.created_at) / 3600))),
        func.count(case((pairs.c.first_at >= RFQ.created_at, 1)))
    ).join(RFQ, RFQ.id == pairs.c.rfq).group_by(pairs.c.supplier).all()}
    ostats = {r[0]: r[1:] for r in orders.filter(OrderRecord.supplier_org_id.in_(page)).with_entities(
        OrderRecord.supplier_org_id, func.count(), func.sum(case((OrderRecord.status == "delivered", 1), else_=0))
    ).group_by(OrderRecord.supplier_org_id).all()}
    shipments = db.query(Shipment).filter(Shipment.order_id.in_(orders.with_entities(OrderRecord.id)),
                                         Shipment.supplier_org_id.in_(page), Shipment.status != "cancelled")
    dstats = {r[0]: r[1:] for r in shipments.with_entities(Shipment.supplier_org_id, func.count(),
        func.sum(case((Shipment.actual_arrival <= Shipment.estimated_arrival, 1), else_=0))
    ).filter(Shipment.status == "delivered", Shipment.actual_arrival.is_not(None), Shipment.estimated_arrival.is_not(None))
    .group_by(Shipment.supplier_org_id).all()}
    docs = {}
    if permits(member, "documents.read"):
        docs = {r[0]: r[1:] for r in db.query(OrderRecord.supplier_org_id, func.count(),
            func.sum(case((ShipmentDocumentStatus.status == "verified", 1), else_=0)))
            .join(ShipmentDocumentStatus, ShipmentDocumentStatus.order_id == OrderRecord.id)
            .filter(OrderRecord.id.in_(orders.with_entities(OrderRecord.id)), OrderRecord.supplier_org_id.in_(page),
                    ShipmentDocumentStatus.record_type == "document").group_by(OrderRecord.supplier_org_id).all()}
    issues = dict(db.query(Shipment.supplier_org_id, func.count()).join(ShipmentIssue, ShipmentIssue.shipment_id == Shipment.id)
        .filter(Shipment.id.in_(shipments.with_entities(Shipment.id)), ShipmentIssue.owner_org_id == org,
                ShipmentIssue.kind == "quantity").group_by(Shipment.supplier_org_id).all())
    items = []
    for ident in page:
        q = qstats.get(ident, (0, 0, None, 0))
        o = ostats.get(ident, (0, 0))
        d = dstats.get(ident, (0, 0))
        doc = docs.get(ident, (0, 0)) if permits(member, "documents.read") else None
        name, verification = companies.get(ident, (None, None))
        items.append({"id": str(ident), "name": name or str(ident), "verification_status": verification,
            "quotation_observations": q[0],
            "accepted_quotations": q[1] or 0, "response_hours": round(float(q[2]), 2) if q[2] is not None else None,
            "response_observations": q[3], "orders": o[0], "delivered_orders": o[1] or 0,
            "delivery_observations": d[0], "on_time_pct": ratio(d[1], d[0]),
            "document_observations": doc[0] if doc else None, "verified_documents": doc[1] if doc else None,
            "recorded_quantity_issues": issues.get(ident, 0)})
    return {"items": items, "total": total}


def record_page(db, org, member, f, kind, offset, limit):
    access(member)
    rfq, quote, order = queries(db, org, f)
    if kind == "rfqs":
        q, model = rfq, RFQ
    elif kind == "orders":
        q, model = order, OrderRecord
    elif kind == "quotations":
        q, model = quote, Quote
    else:
        raise HTTPException(404, "Unknown record type.")
    total = q.count()
    rows = q.order_by(model.created_at.desc(), model.id).offset(offset).limit(limit).all()
    items = []
    for row in rows:
        obj = row[0] if kind == "quotations" else row
        title = getattr(obj, "title", None) or getattr(obj, "order_number", None) or f"Quotation {obj.id}"
        url = f"/rfqs/{obj.id}" if kind == "rfqs" else (
            f"/orders/{obj.id}" if kind == "orders" else f"/rfqs/{obj.rfq_id}")
        items.append({"id": str(obj.id), "title": title, "status": obj.status,
                      "created_at": obj.created_at.isoformat(), "url": url})
    return {"items": items, "total": total}


def ask_evidence(db, org, user, raw_filters):
    """Recompute the requested scope under current permissions for ASK."""
    import json

    from app.services.ai_workspace import active_member

    member = active_member(db, org, user)
    if not member:
        raise HTTPException(403, "Workspace access is unavailable.")
    access(member)
    f = Filters.model_validate(raw_filters)
    data = dashboard(db, org, user, member, f, financial=False)
    # Keep the handoff bounded and avoid exposing financial or private document content.
    metrics = {k: v for k, v in data["metrics"].items()
               if k not in {"document_observations", "verified_documents", "research"}}
    evidence = {"filters": data["filters"], "generated_at": data["generated_at"], "metrics": metrics,
                "definitions": data["definitions"], "volume": data["volume"][:20]}
    return json.dumps(evidence, default=str), data["generated_at"]
