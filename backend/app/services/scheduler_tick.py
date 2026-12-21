"""Durable scheduler entrypoint shared by local tests and Cloudflare Cron."""

from __future__ import annotations

import logging
import time

logger = logging.getLogger("agroverse.scheduler_tick")


def run_scheduler_tick(*, max_jobs: int = 5, max_monitor_rules: int = 5) -> dict[str, int]:
    """Process bounded durable work and maintenance once.

    ``run_next_job`` owns lease/retry/idempotency semantics. The scheduler only
    controls the per-tick budget, so a failed invocation is retried by the next
    cron tick and an expired lease is recoverable by another isolate.
    """
    from app.security.rate_limit import prune_rate_limit_windows
    from app.services.ai_workspace import run_workspace_tick
    from app.services.ask_dispatch import run_next_job
    from app.services.bi_scheduler import run_bi_tick
    from app.services.monitor_scheduler import run_due_monitor_rules
    from app.services.trade_opportunity_monitor import run_trade_opportunity_tick

    started = time.perf_counter()
    try:
        run_bi_tick()
    except Exception:
        logger.warning("Business intelligence schedule tick failed")
    try:
        if max_monitor_rules > 0:
            run_trade_opportunity_tick()
    except Exception:
        logger.warning("Trade opportunity monitor tick failed")
    try:
        workspace_processed = run_workspace_tick()
    except Exception:
        workspace_processed = 0
        logger.warning("AI workspace scheduling failed; the next tick will retry")
    jobs_processed = 0
    for _ in range(max(0, max_jobs)):
        try:
            if not run_next_job():
                break
            jobs_processed += 1
        except Exception:
            logger.exception("Durable ASK scheduler job failed; the lease recovery path will retry it")

    prune_rate_limit_windows()
    monitor_rules_processed = run_due_monitor_rules(max_rules=max(0, max_monitor_rules))
    try:
        from app.services.sourcing_recommendations import run_sourcing_tick

        sourcing_processed = run_sourcing_tick(limit=10) if max_monitor_rules > 0 else 0
    except Exception:
        sourcing_processed = 0
        logger.warning("Sourcing search evaluation failed")
    try:
        from app.services.trade_operations_scheduler import run_trade_overdue_tick
        run_trade_overdue_tick()
    except Exception:
        logger.warning("Trade operations alert evaluation failed")
    # Operational checks use database state and a loopback-only model probe.
    # A monitoring failure must not interrupt durable research processing.
    try:
        from app.core.database import get_admin_session
        from app.services.admin_operations import sync_alerts

        with get_admin_session() as db:
            sync_alerts(db)
            db.commit()
    except Exception:
        logger.warning("Operational alert evaluation failed")
    logger.info("Scheduler tick completed", extra={"extra_fields": {
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "jobs_processed": jobs_processed,
        "job_budget_reached": max_jobs > 0 and jobs_processed >= max_jobs,
        "monitor_rules_processed": monitor_rules_processed,
        "workspace_runs_processed": workspace_processed,
        "sourcing_processed": sourcing_processed,
    }})
    return {
        "jobs_processed": jobs_processed,
        "monitor_rules_processed": monitor_rules_processed,
    }
