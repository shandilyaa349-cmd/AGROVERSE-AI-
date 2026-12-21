"""Long-running ASK dispatcher process for OCI Always Free VM deployment."""

from __future__ import annotations

import logging
import os
import signal
import time

from app.security.rate_limit import prune_rate_limit_windows
from app.services.agri_data import run_data_tick
from app.services.ai_workspace import run_workspace_tick
from app.services.ask_dispatch import run_next_job

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("agroverse.ask_worker")
STOP = False


def _stop(_signum, _frame) -> None:
    global STOP
    STOP = True


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    interval = max(1, int(os.getenv("ASK_WORKER_POLL_SECONDS", "5")))
    last_cleanup = 0.0
    logger.info("ASK worker started; polling every %s seconds", interval)
    while not STOP:
        try:
            try:
                run_workspace_tick()
            except Exception:
                logger.exception("AI workspace poll failed")
            try:
                from app.services.bi_scheduler import run_bi_tick
                run_bi_tick()
            except Exception:
                logger.warning("Business intelligence schedule poll failed")
            try:
                from app.services.trade_opportunity_monitor import run_trade_opportunity_tick

                run_trade_opportunity_tick()
            except Exception:
                logger.warning("Trade opportunity monitor poll failed")
            did_work = run_next_job()
            try:
                from app.services.document_intelligence import run_document_tick
                did_work = run_document_tick() or did_work
            except Exception as exc:
                logger.warning("Document queue poll failed (%s)", type(exc).__name__)
            did_work = run_data_tick() or did_work
            if time.monotonic() - last_cleanup >= 3600:
                prune_rate_limit_windows()
                last_cleanup = time.monotonic()
            if not did_work:
                time.sleep(interval)
        except Exception:
            logger.exception("ASK worker poll failed")
            time.sleep(interval)
    logger.info("ASK worker stopped")


if __name__ == "__main__":
    main()
