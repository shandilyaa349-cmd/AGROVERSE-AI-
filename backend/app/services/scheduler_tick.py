"""Durable scheduler entrypoint shared by local tests and Cloudflare Cron."""

from __future__ import annotations

import logging

logger = logging.getLogger("agroverse.scheduler_tick")


def run_scheduler_tick(*, max_jobs: int = 5, max_monitor_rules: int = 5) -> dict[str, int]:
    """Process bounded durable work and maintenance once.

    ``run_next_job`` owns lease/retry/idempotency semantics. The scheduler only
    controls the per-tick budget, so a failed invocation is retried by the next
    cron tick and an expired lease is recoverable by another isolate.
    """
    from app.security.rate_limit import prune_rate_limit_windows
    from app.services.ask_dispatch import run_next_job
    from app.services.monitor_scheduler import run_due_monitor_rules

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
    return {
        "jobs_processed": jobs_processed,
        "monitor_rules_processed": monitor_rules_processed,
    }
