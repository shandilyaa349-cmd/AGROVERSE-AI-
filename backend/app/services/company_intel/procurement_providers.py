"""Independent external procurement adapters: UK Contracts Finder OCDS & EU TED API v3.

Only active, non-expired notices are marked ready; expired tenders are explicitly
flagged `unavailable` so they are never displayed as active buying requirements.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx


def _is_expired(deadline_str: str | None) -> bool:
    if not deadline_str:
        return False
    try:
        cleaned = deadline_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt < datetime.now(UTC)
    except ValueError:
        return False


def fetch_uk_contracts_finder(
    keywords: tuple[str, ...] = ("food", "rice", "fruit", "vegetable"),
    *,
    limit_per_keyword: int = 8,
    timeout: float = 12.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Query keyless UK Contracts Finder OCDS API (Open Government Licence v3.0)."""
    base_url = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search"
    notices: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    status_codes: dict[str, int] = {}

    with httpx.Client(timeout=timeout) as client:
        for kw in keywords:
            try:
                resp = client.get(base_url, params={"keyword": kw, "size": limit_per_keyword})
                status_codes[kw] = resp.status_code
                if resp.status_code != 200:
                    continue
                releases = resp.json().get("releases") or []
                for rel in releases[:limit_per_keyword]:
                    tender = rel.get("tender") or {}
                    buyer = (rel.get("buyer") or {}).get("name") or "UK Public Buyer"
                    title = str(tender.get("title") or "").strip()[:300]
                    ocid = str(rel.get("ocid") or rel.get("id") or "")
                    source_url = (
                        f"https://www.contractsfinder.service.gov.uk/Notice/{rel.get('id')}"
                        if rel.get("id")
                        else f"https://www.contractsfinder.service.gov.uk/Search/Results?keyword={kw}"
                    )
                    if not title or source_url in seen_urls:
                        continue
                    seen_urls.add(source_url)
                    period = tender.get("tenderPeriod") or {}
                    deadline = str(period.get("endDate") or "") or None
                    expired = _is_expired(deadline)
                    notices.append(
                        {
                            "source_type": "public_procurement",
                            "source_name": "UK Contracts Finder (OCDS)",
                            "buyer_name": str(buyer)[:240],
                            "title": title,
                            "product": kw,
                            "hs_code": None,
                            "quantity_text": None,
                            "destination_country": "GB",
                            "deadline": deadline[:64] if deadline else None,
                            "source_url": source_url[:600],
                            "verification_state": "unavailable" if expired else "verified",
                            "expired": expired,
                            "ocid": ocid,
                        }
                    )
            except Exception:
                status_codes[kw] = 0

    return notices, {"provider": "uk_contracts_finder", "status_codes": status_codes, "total": len(notices)}


def fetch_eu_ted_notices(
    *,
    query: str = "FT ~ rice OR FT ~ fruit OR FT ~ vegetable OR FT ~ banana OR FT ~ onion",
    limit: int = 15,
    timeout: float = 12.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Query keyless EU TED Search API v3 (expert query syntax)."""
    url = "https://api.ted.europa.eu/v3/notices/search"
    payload = {
        "query": query,
        "fields": ["publication-number", "notice-title", "buyer-name", "deadline-receipt-request"],
        "limit": max(1, min(limit, 50)),
    }
    notices: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
        http_status = resp.status_code
        if http_status != 200:
            return [], {"provider": "eu_ted_v3", "http_status": http_status, "error": resp.text[:240]}
        for item in resp.json().get("notices") or []:
            pub_num = str(item.get("publication-number") or "").strip()
            raw_title = item.get("notice-title")
            if isinstance(raw_title, dict):
                title = str(raw_title.get("eng") or next(iter(raw_title.values()), "")).strip()
            else:
                title = str(raw_title or "").strip()
            raw_buyer = item.get("buyer-name")
            if isinstance(raw_buyer, dict):
                bvals: Any = raw_buyer.get("eng") or next(iter(raw_buyer.values()), [])
                buyer = str(bvals[0] if isinstance(bvals, list) and bvals else bvals).strip()
            else:
                buyer = str(raw_buyer or "EU Public Buyer").strip()
            raw_dl = item.get("deadline-receipt-request")
            deadline = str(raw_dl[0] if isinstance(raw_dl, list) and raw_dl else (raw_dl or "")).strip() or None
            if not pub_num or not title:
                continue
            source_url = f"https://ted.europa.eu/en/notice/-/detail/{pub_num}"
            expired = _is_expired(deadline)
            notices.append(
                {
                    "source_type": "public_procurement",
                    "source_name": "EU TED API v3",
                    "buyer_name": buyer[:240] or "EU Public Buyer",
                    "title": title[:300],
                    "product": "food/agri",
                    "hs_code": None,
                    "quantity_text": None,
                    "destination_country": "EU",
                    "deadline": deadline[:64] if deadline else None,
                    "source_url": source_url[:600],
                    "verification_state": "unavailable" if expired else "verified",
                    "expired": expired,
                }
            )
        return notices, {"provider": "eu_ted_v3", "http_status": http_status, "total": len(notices)}
    except Exception as exc:
        return [], {"provider": "eu_ted_v3", "http_status": 0, "error": type(exc).__name__}
