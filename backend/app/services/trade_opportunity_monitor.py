"""Durable, bounded checks for saved market observations."""
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from app.core.database import get_admin_session
from app.models import TradeOpportunityMonitor
from app.services.ai_workspace import active_member
from app.services.notifications import notify_user
from app.services.trade_opportunities import WORLD, comparable_rows, country, load_rows, refresh_comtrade
from app.services.workspace_policy import permits

logger = logging.getLogger("agroverse.trade_opportunities")


def fingerprint(rows: list[dict], hs: str, market: str, year: int, include_demo: bool) -> str | None:
    selected = [r for r in comparable_rows(rows, hs, include_demo)
                if country(r["reporter"]) == market and str(r["partner"]).upper() in WORLD and r["flow"] == "import"
                and r["year"] in {year, year - 1}]
    if not selected:
        return None
    values = sorted((r["source_id"], r["dataset_id"], r["hs_version"], r["year"], r["value_usd"],
                     bool(r.get("is_demo"))) for r in selected)
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def run_trade_opportunity_tick(limit: int = 1) -> int:
    """Row locks and one transaction make a check and its notification atomic."""
    if limit <= 0:
        return 0
    now = datetime.now(UTC)
    with get_admin_session() as db:
        due = (db.query(TradeOpportunityMonitor)
               .filter(TradeOpportunityMonitor.status == "active", TradeOpportunityMonitor.next_at <= now)
               .order_by(TradeOpportunityMonitor.next_at).with_for_update(skip_locked=True).limit(min(limit, 1)).all())
        for monitor in due:
            member = active_member(db, monitor.organization_id, monitor.user_id)
            if not member or not permits(member, "research.run"):
                monitor.status = "paused"
                monitor.last_error = "Research permission is no longer available."
                continue
            config = monitor.config
            try:
                # A savepoint prevents a failed upstream import from corrupting the scheduler transaction.
                with db.begin_nested():
                    if monitor.refresh_public:
                        count = refresh_comtrade(db, monitor.organization_id, hs=config["hs"],
                                                 market=config["market"], year=config["year"])
                        if not count:
                            raise ValueError("Public preview returned no matching observations.")
                    rows = load_rows(db, monitor.organization_id, config["hs"], config["year"],
                                     config.get("include_demo", False), markets=[config["market"]])
                    digest = fingerprint(rows, config["hs"], config["market"], config["year"],
                                         config.get("include_demo", False))
                    if digest is None:
                        raise ValueError("No comparable observations are available.")
                    changed = bool(monitor.fingerprint and monitor.fingerprint != digest)
                    if changed:
                        notify_user(db, user_id=monitor.user_id, organization_id=monitor.organization_id,
                                    kind="trade_opportunity_change", title="Trade observation changed",
                                    body="Recorded observations changed for HS " + config["hs"] + " in " + config["market"] + ".",
                                    link_url="/trade-intelligence/opportunities")
                    monitor.fingerprint = digest
                    monitor.last_checked = now
                    if monitor.refresh_public:
                        monitor.last_public_at = now
                    monitor.failures = 0
                    monitor.last_error = None
                    monitor.next_at = now + timedelta(hours=monitor.interval_hours)
            except Exception:
                monitor.failures += 1
                monitor.last_error = "Source check failed or comparable observations were unavailable. Baseline retained."
                monitor.next_at = now + timedelta(minutes=min(60, 5 * 2 ** (monitor.failures - 1)))
                if monitor.failures >= 3:
                    monitor.status = "paused"
                logger.warning("Trade opportunity monitor check failed")
        db.commit()
        return len(due)

