"""Scheduled official aggregate-data sync target.

Run from ``backend`` as:
    python -m scripts.sync_trade_data --source all --hs-code 100630 --reporter IN --partner AE --year 2025

The command never imports contacts.  APEDA/DGFT remain not-configured until an
authorized operator supplies their approved endpoint path and credentials.
"""

from __future__ import annotations

import argparse
import json

from app.core.database import AdminSessionLocal
from app.trade_ai.adapters import TradeDataAdapterRegistry
from app.trade_ai.ingestion import persist_aggregate_flows
from app.trade_ai.schemas import DataSourceId

SOURCES = (
    DataSourceId.APEDA,
    DataSourceId.DGFT,
    DataSourceId.UN_COMTRADE,
    DataSourceId.FAOSTAT,
)


def run_sync(
    *,
    source: str,
    hs_code: str,
    reporter: str,
    partner: str | None,
    year: int,
    dry_run: bool = False,
) -> list[dict[str, object]]:
    registry = TradeDataAdapterRegistry()
    source_ids = SOURCES if source == "all" else (DataSourceId(source),)
    summaries: list[dict[str, object]] = []

    for source_id in source_ids:
        result = registry.fetch_live_flows(
            source_id=source_id,
            hs_code=hs_code,
            reporter_country=reporter,
            partner_country=partner,
            period_year=year,
        )
        persisted = 0
        if result.flows and not dry_run:
            db = AdminSessionLocal()
            try:
                persisted = persist_aggregate_flows(db, result.flows).written
            finally:
                db.close()
        summaries.append(
            {
                "source_id": source_id.value,
                "status": result.status,
                "message": result.message,
                "flow_count": len(result.flows),
                "persisted_count": persisted,
                "rejected_count": result.rejected_count,
                "errors": result.errors,
                "dry_run": dry_run,
            }
        )
    return summaries


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync official aggregate agricultural trade data.")
    parser.add_argument("--source", choices=["all", *(source.value for source in SOURCES)], default="all")
    parser.add_argument("--hs-code", required=True)
    parser.add_argument("--reporter", required=True, help="ISO-2/ISO-3 or provider country code")
    parser.add_argument("--partner", default=None, help="ISO-2/ISO-3 or provider country code")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    summaries = run_sync(
        source=args.source,
        hs_code=args.hs_code,
        reporter=args.reporter,
        partner=args.partner,
        year=args.year,
        dry_run=args.dry_run,
    )
    print(json.dumps(summaries, indent=2))
    statuses = {str(item["status"]) for item in summaries}
    if "error" in statuses:
        return 1
    if statuses and statuses <= {"not_configured", "rate_limited"}:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
