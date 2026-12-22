"""Explicit, read-only public research probe. Never calls paid integrations."""
import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-public-web", action="store_true")
    args = parser.parse_args()
    if not args.allow_public_web:
        parser.error("Explicit --allow-public-web is required")
    from app.trade_ai.ask.providers import FetchProvider, SearchProvider
    from app.trade_ai.ask.schemas import FetchRequest, SearchRequest

    query = "UAE basmati rice importer official company website"
    start = time.monotonic()
    search = SearchProvider().search(SearchRequest(query=query, public_query=query, limit=5,
        allow_web_search=True, include_public_web=True, allow_paid_integrations=False))
    urls = [item.url for item in search.results
            if item.source_provider == "public_web:duckduckgo_html" or item.source_provider.startswith("searxng:")]
    fetched = FetchProvider(timeout_seconds=12).fetch_batch(FetchRequest(urls=urls[:3],
        discovery_only=True, allow_paid_integrations=False)) if urls else None
    print(json.dumps({"seconds": round(time.monotonic() - start, 2), "provider": search.provider_used,
        "result_count": len(urls), "degraded": search.degraded,
        "fetched": [{"host": urlsplit(r.final_url or r.url).hostname, "ok": r.ok,
                     "content_characters": len(r.content)} for r in fetched.results] if fetched else [],
        "paid_integrations": False}, indent=2))


if __name__ == "__main__":
    main()
