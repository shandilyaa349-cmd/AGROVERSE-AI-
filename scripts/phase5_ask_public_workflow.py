"""Opt-in, read-only ASK public research smoke test without paid providers or a database."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.trade_ai.ask.orchestrator import ASKOrchestrator
from app.trade_ai.ask.providers import FetchProvider, SearchProvider
from app.trade_ai.ask.schemas import ASKBudgeConfig, ASKRunRequest

QUESTIONS = (
    "Find 3 UAE basmati rice buyers with public business contacts.",
    "Find 3 Indian onion suppliers with public business contacts.",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.run or args.output.exists():
        parser.error("Use --run and a new output path")
    settings = get_settings()
    settings.ASK_PUBLIC_WEB_ENABLED = True
    settings.STAGING_OFFLINE_PROVIDERS = False
    settings.ASK_ALLOW_PAID_PROVIDERS = False
    settings.TINYFISH_ENABLED = False
    search = SearchProvider(timeout_seconds=8, tinyfish_mode="disabled")
    search.searxng_base_url = ""
    fetch = FetchProvider(timeout_seconds=12, tinyfish_mode="disabled")
    engine = ASKOrchestrator(search_provider=search, fetch_provider=fetch)
    rows = []
    for question in QUESTIONS:
        started = time.monotonic()
        result = engine.run(ASKRunRequest(goal=question, public_leads_only=True, web_consent=True,
            budget=ASKBudgeConfig(max_records=3, max_fetch_urls=8, max_time_seconds=60)),
            cancel_check=lambda started=started: time.monotonic() - started > 60)
        rows.append({"question": question, "status": result.status, "degraded": result.degraded,
                     "usage": result.usage_summary, "limitations": result.limitations,
                     "companies": [c.model_dump(mode="json") for c in result.discovered_companies],
                     "answer": result.answer_markdown})
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump({"checked_at": datetime.now(UTC).isoformat(), "cases": rows}, handle,
                  ensure_ascii=False, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
