"""Overture Maps Places GeoParquet provider via DuckDB selective bbox queries.

Never downloads the entire worldwide dataset. Uses DuckDB `httpfs` with S3/HTTPS
predicate pushdown on bounding boxes for AE, NL, GB, SA, and IN food/agri hubs.

License: CDLA-Permissive-2.0 (Overture Maps Foundation).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from .adapters import is_valid_public_email
from .base import CompanyCandidate, EvidenceRef

STAC_CATALOG_URL = "https://stac.overturemaps.org/catalog.json"
DEFAULT_RELEASE = "2026-06-18.0"

# High-value agricultural, wholesale, and food-distribution bounding boxes (xmin, ymin, xmax, ymax)
PRIORITY_BBOXES: list[dict[str, Any]] = [
    {"id": "ae_dubai", "country": "AE", "label": "Dubai / Sharjah Food & Wholesale Hub", "product": "banana", "role": "importer", "bbox": (55.10, 25.05, 55.60, 25.40)},
    {"id": "nl_rotterdam", "country": "NL", "label": "Rotterdam / Westland Agri Produce Hub", "product": "onion", "role": "importer", "bbox": (4.10, 51.82, 4.70, 52.10)},
    {"id": "gb_london", "country": "GB", "label": "London / Greater London Food Wholesale", "product": "rice", "role": "importer", "bbox": (-0.45, 51.35, 0.20, 51.65)},
    {"id": "sa_riyadh", "country": "SA", "label": "Riyadh Food & Fruit Distribution Hub", "product": "fruit", "role": "supplier", "bbox": (46.50, 24.50, 47.00, 24.90)},
    {"id": "in_delhi", "country": "IN", "label": "Delhi NCR / Azadpur Agri & Rice Hub", "product": "rice", "role": "exporter", "bbox": (77.00, 28.45, 77.45, 28.85)},
    {"id": "in_mumbai", "country": "IN", "label": "Mumbai / APMC Vashi Agri Export Hub", "product": "agriculture", "role": "exporter", "bbox": (72.80, 18.95, 73.15, 19.25)},
]

GLOBAL_BBOXES: list[dict[str, Any]] = [
    {"id": "qa_doha", "country": "QA", "label": "Doha Food & Wholesale Hub", "product": "produce", "role": "importer", "bbox": (51.35, 25.15, 51.65, 25.40)},
    {"id": "om_muscat", "country": "OM", "label": "Muscat / Mawaleh Food Market Hub", "product": "produce", "role": "importer", "bbox": (58.15, 23.50, 58.65, 23.70)},
    {"id": "de_hamburg", "country": "DE", "label": "Hamburg Port Food & Import Hub", "product": "food", "role": "importer", "bbox": (9.80, 53.45, 10.20, 53.68)},
    {"id": "fr_paris", "country": "FR", "label": "Paris / Rungis Wholesale Food Hub", "product": "produce", "role": "importer", "bbox": (2.20, 48.70, 2.50, 48.92)},
    {"id": "us_chicago", "country": "US", "label": "Chicago Midwest Grain & Food Hub", "product": "grain", "role": "buyer", "bbox": (-87.95, 41.70, -87.55, 42.02)},
    {"id": "ca_toronto", "country": "CA", "label": "Toronto Food Terminal Hub", "product": "produce", "role": "importer", "bbox": (-79.65, 43.55, -79.20, 43.82)},
    {"id": "sg_singapore", "country": "SG", "label": "Singapore Pasir Panjang Food Hub", "product": "food", "role": "importer", "bbox": (103.65, 1.24, 104.00, 1.45)},
    {"id": "my_kl", "country": "MY", "label": "Kuala Lumpur / Selayang Wholesale Hub", "product": "rice", "role": "importer", "bbox": (101.55, 3.00, 101.82, 3.28)},
    {"id": "jp_tokyo", "country": "JP", "label": "Tokyo / Toyosu Food Wholesale Hub", "product": "food", "role": "importer", "bbox": (139.60, 35.58, 139.90, 35.78)},
    {"id": "au_sydney", "country": "AU", "label": "Sydney / Flemington Produce Hub", "product": "produce", "role": "importer", "bbox": (150.95, -33.95, 151.30, -33.75)},
    {"id": "za_johannesburg", "country": "ZA", "label": "Johannesburg Fresh Produce Hub", "product": "produce", "role": "buyer", "bbox": (27.90, -26.32, 28.25, -26.05)},
]

_AGRI_CATEGORY_TERMS = (
    "food",
    "grocery",
    "wholesale",
    "produce",
    "fruit",
    "vegetable",
    "organic",
    "farm",
    "agriculture",
    "agricultural",
    "grain",
    "rice",
    "spice",
    "distributor",
    "market",
    "import",
    "export",
    "supermarket",
)

_PHONE_CLEAN_RE = re.compile(r"[^\d+\-()\s]")


def get_latest_overture_release(timeout: float = 8.0) -> str:
    """Resolve latest Overture Maps release dynamically from the official STAC catalog."""
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(STAC_CATALOG_URL)
        if resp.status_code != 200:
            return DEFAULT_RELEASE
        data = resp.json()
        releases: list[str] = []
        for link in data.get("links") or []:
            href = str(link.get("href") or "")
            m = re.search(r"(20\d{2}-\d{2}-\d{2}\.\d+)", href)
            if m:
                releases.append(m.group(1))
        return sorted(set(releases))[-1] if releases else DEFAULT_RELEASE
    except Exception:
        return DEFAULT_RELEASE


def _first_str(val: Any) -> str | None:
    if isinstance(val, str) and val.strip():
        return val.strip()
    if isinstance(val, list):
        for item in val:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return None


def _clean_emails(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for item in val:
        if isinstance(item, str) and is_valid_public_email(item):
            low = item.strip().lower()
            if low not in out:
                out.append(low)
    return out[:6]


def _clean_phones(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for item in val:
        if isinstance(item, str):
            ph = _PHONE_CLEAN_RE.sub("", item).strip()[:32]
            if sum(ch.isdigit() for ch in ph) >= 7 and ph not in out:
                out.append(ph)
    return out[:4]


def _format_address(addrs: Any) -> str | None:
    if not isinstance(addrs, list) or not addrs:
        return None
    a = addrs[0]
    if not isinstance(a, dict):
        return None
    parts = [a.get("freeform"), a.get("locality"), a.get("region"), a.get("postcode"), a.get("country")]
    text = ", ".join(str(p).strip() for p in parts if p)
    return text[:300] or None


def create_overture_duckdb_connection() -> Any:
    """Create a reusable DuckDB connection pre-configured for anonymous Overture S3 reads."""
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region='us-west-2';")
    con.execute("SET s3_access_key_id=''; SET s3_secret_access_key='';")
    return con


def query_overture_places_bbox(
    *,
    bbox: tuple[float, float, float, float],
    country: str,
    release: str | None = None,
    limit: int = 100,
    require_contact: bool = True,
    product_hint: str = "food",
    role_hint: str = "company",
    con: Any | None = None,
) -> tuple[list[CompanyCandidate], dict[str, Any]]:
    """Run a selective bbox-filtered DuckDB query over Overture Maps Places GeoParquet."""
    rel = release or get_latest_overture_release()
    xmin, ymin, xmax, ymax = bbox
    s3_path = f"s3://overturemaps-us-west-2/release/{rel}/theme=places/type=place/*"
    cat_clauses = " OR ".join(f"lower(coalesce(taxonomy.primary, '')) LIKE '%{t}%' OR lower(coalesce(basic_category, '')) LIKE '%{t}%'" for t in _AGRI_CATEGORY_TERMS)
    contact_clause = "AND (len(coalesce(websites, [])) > 0 OR len(coalesce(emails, [])) > 0 OR len(coalesce(phones, [])) > 0)" if require_contact else ""

    sql = f"""
        SELECT
            id,
            names.primary AS name,
            taxonomy.primary AS category,
            websites,
            emails,
            phones,
            addresses,
            confidence
        FROM read_parquet('{s3_path}', filename=true, hive_partitioning=1)
        WHERE bbox.xmin BETWEEN {xmin} AND {xmax}
          AND bbox.ymin BETWEEN {ymin} AND {ymax}
          AND names.primary IS NOT NULL
          AND coalesce(operating_status, 'open') = 'open'
          AND ({cat_clauses})
          {contact_clause}
        LIMIT {max(1, min(limit, 500))}
    """

    own_con = con is None
    active_con: Any = create_overture_duckdb_connection() if own_con else con
    assert active_con is not None
    try:
        rows = active_con.execute(sql).fetchall()
    finally:
        if own_con:
            active_con.close()

    now_iso = datetime.now(UTC).isoformat()
    candidates: list[CompanyCandidate] = []
    for ov_id, name, category, websites, emails, phones, addresses, conf in rows:
        name_s = str(name or "").strip()
        if len(name_s) < 2:
            continue
        site = _first_str(websites)
        if site and not site.startswith(("http://", "https://")):
            site = "https://" + site
        em_list = _clean_emails(emails)
        ph_list = _clean_phones(phones)
        addr_s = _format_address(addresses)
        cat_s = str(category or "").strip()
        ev = EvidenceRef(
            source_id="overture_maps",
            source_name=f"Overture Maps Places ({rel})",
            url=f"https://docs.overturemaps.org/guides/places/#id={ov_id}",
            retrieved_at=now_iso,
            license_note="CDLA-Permissive-2.0 (Overture Maps Foundation).",
            snippet=f"category={cat_s or 'n/a'} confidence={conf if conf is not None else 'n/a'} bbox={country}",
            state="unverified",
        )
        candidates.append(
            CompanyCandidate(
                name=name_s[:240],
                country=country.upper()[:4],
                website=site[:500] if site else None,
                address=addr_s,
                role_hint=role_hint,
                source_type="external",
                verification_state="unverified",
                confidence_score=round(float(conf or 0.5) * 70.0, 2),
                public_emails=em_list,
                public_phones=ph_list,
                commodities=[product_hint] + ([cat_s.replace("_", " ")] if cat_s else []),
                identifiers={"OVERTURE_ID": str(ov_id)},
                evidence=[ev],
                raw_summary={"category": cat_s, "overture_release": rel, "overture_confidence": conf},
            )
        )
    meta = {"release": rel, "country": country, "bbox": bbox, "returned": len(candidates)}
    return candidates, meta
