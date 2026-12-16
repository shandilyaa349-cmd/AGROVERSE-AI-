"""Long-running ASK dispatcher process for OCI Always Free VM deployment."""

from __future__ import annotations

import logging
import os
import signal
import time

from app.security.rate_limit import prune_rate_limit_windows
from app.services.agri_data import run_data_tick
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
            did_work = run_next_job()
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
