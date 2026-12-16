"""Deduplicated in-app overdue alerts. No external notifications."""

from datetime import datetime, timezone

from app.core.database import SessionLocal, set_rls_context
from app.models import Shipment, ShipmentIssue, TradeDocument
from app.services.trade_operations import notify_trade


def run_trade_overdue_tick(limit=50):
    db = SessionLocal()
    try:
        set_rls_context(db, role="trade_scheduler", bypass=True)
        today = datetime.now(timezone.utc).date()
        shipments = (
            db.query(Shipment)
            .filter(
                Shipment.overdue_alerted.is_(False),
                Shipment.estimated_arrival < today,
                Shipment.status.notin_(("delivered", "cancelled", "arrived")),
            )
            .with_for_update(skip_locked=True)
            .limit(limit)
            .all()
        )
        for row in shipments:
            for org in (row.buyer_org_id, row.supplier_org_id):
                notify_trade(
                    db,
                    org,
                    "shipment_overdue",
                    "Shipment arrival overdue",
                    "A recorded arrival estimate has passed. Review the shipment timeline.",
                    row.id,
                )
            row.overdue_alerted = True
        issues = (
            db.query(ShipmentIssue)
            .filter(
                ShipmentIssue.overdue_alerted.is_(False),
                ShipmentIssue.due_date < today,
                ShipmentIssue.status != "resolved",
            )
            .with_for_update(skip_locked=True)
            .limit(limit)
            .all()
        )
        for row in issues:
            notify_trade(
                db,
                row.owner_org_id,
                "shipment_issue_overdue",
                "Trade issue overdue",
                "An internal trade issue needs review.",
                row.shipment_id,
            )
            row.overdue_alerted = True
        pending = (
            db.query(Shipment)
            .filter(
                Shipment.missing_docs_alerted.is_(False),
                Shipment.checklist.contains([{"requirement": "required"}]),
                Shipment.estimated_departure <= today,
                Shipment.status.notin_(("delivered", "cancelled")),
            )
            .with_for_update(skip_locked=True)
            .limit(limit)
            .all()
        )
        for row in pending:
            required = {
                item["kind"] for item in (row.checklist or []) if item.get("requirement") == "required"
            }
            shared = {
                d.kind
                for d in db.query(TradeDocument).filter_by(shipment_id=row.id, shared=True).all()
                if d.status in {"uploaded", "reviewed"}
            }
            if required - shared:
                for org in (row.buyer_org_id, row.supplier_org_id):
                    notify_trade(
                        db,
                        org,
                        "shipment_missing_document",
                        "Trade documents need review",
                        "Required checklist items have no shared upload. Review the document checklist.",
                        row.id,
                    )
            row.missing_docs_alerted = True
        db.commit()
        return len(shipments) + len(issues)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
