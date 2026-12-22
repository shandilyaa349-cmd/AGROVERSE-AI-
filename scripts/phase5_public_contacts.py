"""Collect published business-contact evidence for public probe seed pages.

No paid integrations, login, outreach or private data. Results remain candidates
until the company identity and trade role have been independently reviewed.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from app.trade_ai.ask.orchestrator import _contact_excerpt, _extract_contacts_from_text
from app.trade_ai.ask.providers import FetchProvider
from app.trade_ai.ask.schemas import FetchRequest


def host(url):
    try:
        return (urlsplit(url).hostname or "").casefold().removeprefix("www.")
    except ValueError:
        return ""


def plausible_phone(value, country):
    """Reject visibly truncated international numbers. This is not ownership proof."""
    lengths = {"IN": ("+91", {10}), "AE": ("+971", {8, 9}),
               "SA": ("+966", {9}), "NL": ("+31", {9})}
    if country not in lengths:
        return False
    prefix, sizes = lengths[country]
    return value.startswith(prefix) and value[len(prefix):].isdigit() and len(value[len(prefix):]) in sizes


def fetch_pages(fetcher, urls):
    pages = []
    for offset in range(0, len(urls), 8):
        pages.extend(fetcher.fetch_batch(FetchRequest(
            urls=urls[offset:offset + 8], discovery_only=True,
            allow_paid_integrations=False, cache_preference="bypass_cache",
        )).results)
    return pages


def run(probe):
    seeds = [(case, page) for case in probe["cases"] for page in case["pages"]
             if page["discovery"] == "seed"]
    fetcher = FetchProvider(timeout_seconds=12, tinyfish_mode="disabled")
    roots = fetch_pages(fetcher, list(dict.fromkeys(p["url"] for _, p in seeds)))
    by_url = {p.url: p for p in roots}
    linked = {}
    for _, seed in seeds:
        page = by_url.get(seed["url"])
        if not page or not page.ok or host(page.final_url or page.url) != host(seed["url"]):
            continue
        links = [url for url in page.links if urlsplit(url).scheme == "https"
                 and host(url) == host(seed["url"])
                 and re.search(r"contact|enquir|sales|export", urlsplit(url).path, re.IGNORECASE)]
        linked[seed["url"]] = list(dict.fromkeys(links))[:2]
    extra = fetch_pages(fetcher, list(dict.fromkeys(u for urls in linked.values() for u in urls)))
    by_url.update({p.url: p for p in extra})
    results = []
    for case, seed in seeds:
        contacts, checked = [], []
        for url in [seed["url"], *linked.get(seed["url"], [])]:
            page = by_url.get(url)
            if not page or not page.ok or host(page.final_url or page.url) != host(seed["url"]):
                continue
            checked.append(page.final_url or page.url)
            for contact in _extract_contacts_from_text(page.content, page.final_url or page.url):
                if contact.contact_type != "email" and not plausible_phone(contact.normalized_value, case["country"]):
                    continue
                excerpt = _contact_excerpt(page.content, contact)
                if not excerpt:
                    continue
                contacts.append({"type": contact.contact_type, "value": contact.normalized_value,
                                 "source": contact.source_url, "excerpt": excerpt,
                                 "retrieved_at": page.retrieved_at.isoformat()})
        results.append({"scenario": case["id"], "role_requested": case["role"],
                        "name_hint": seed["name_hint"], "source": seed["final_url"],
                        "product_excerpt": seed["product_excerpt"], "location_excerpt": seed["location_excerpt"],
                        "checked_pages": checked, "published_contacts": contacts,
                        "status": "candidate_only", "active_requirement_verified": False,
                        "ownership_or_deliverability_verified": False})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    result = run(json.loads(args.probe.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Collected {len(result)} candidate records")


if __name__ == "__main__":
    main()
