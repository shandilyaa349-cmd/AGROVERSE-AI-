"""Source-preserving market views, scoped compliance references and report exports."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from html import escape
from io import BytesIO, StringIO
from urllib.parse import urlencode, urlparse

import httpx
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.categories import AGRI_CATEGORIES
from app.models import TradeObservation

PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
# Comtrade statistical territory codes, including India's current code.
COMTRADE_CODES = {
    "IN": "699", "AE": "784", "US": "842", "GB": "826", "CN": "156",
    "SG": "702", "SA": "682", "DE": "276", "NL": "528", "JP": "392",
}
CHECKED_DATE = "2026-09-17"
DISCLAIMER = (
    "Reference guidance only. Confirm current rules, classification, permits and shipment-specific "
    "requirements with the competent authorities and a qualified trade professional."
)


def compliance_references(commodity: str, hs: str, origin: str, destination: str) -> list[dict]:
    """Curated references apply only to the named scope. Other lanes need manual review."""
    refs: list[dict] = []

    def add(title: str, jurisdiction: str, note: str, url: str, publication: str | None = None,
            documents: tuple[str, ...] = ()) -> None:
        refs.append({"title": title, "jurisdiction": jurisdiction, "note": note, "url": url,
                     "checked_at": CHECKED_DATE, "published_at": publication, "status": "manual_review",
                     "documents": list(documents)})

    if origin == "IN" and commodity == "basmati":
        add("Rice export documentation", "India",
            "APEDA lists IEC, e-RCMC, phytosanitary certificate and RCAC for rice exports. "
            "Confirm applicability to the exact product and shipment.",
            "https://apeda.gov.in/Requirement_Export_Rice",
            documents=("Importer Exporter Code (IEC)", "APEDA e-RCMC", "Phytosanitary certificate",
                       "Registration-cum-Allocation Certificate (RCAC)"))
        add("Basmati contract registration", "India",
            "APEDA describes RCAC and the active RCMC prerequisite. Review current contract registration guidance.",
            "https://apeda.gov.in/FAQs_Related_RCAC")
        add("Export policy for rice", "India",
            "Review the current DGFT schedule and subsequent notifications before contracting.",
            "https://www.dgft.gov.in/")
    elif origin == "IN":
        add("Export policy", "India", "Check the current DGFT policy and commodity-specific notices.",
            "https://www.dgft.gov.in/")
        add("Agricultural export guidance", "India", "Check APEDA guidance for the specific commodity.",
            "https://apeda.gov.in/")
    if destination == "AE":
        add("Food import law", "United Arab Emirates",
            "Federal food safety law addresses licensing, registration and import documents. "
            "Confirm implementing rules and the port of entry.",
            "https://www.uaelegislation.gov.ae/en/legislations/1161")
        add("Customs classification and tariff", "United Arab Emirates",
            "Use the official tariff system to check classification, duties and restrictions for the shipment.",
            "https://icp.gov.ae/en/central-customs-tariff-system/")
        add("Local food import services", "Dubai, UAE",
            "Dubai Municipality lists food establishment and consignment services. Confirm the relevant emirate.",
            "https://www.dm.gov.ae/municipality-business/food-safety-department-2/important-information-to-food-establishment/")
    return refs


def market_rows(db: Session, *, org_id, hs: str, category: str, origin: str, destination: str,
                include_demo: bool = False, year_from: int | None = None, year_to: int | None = None,
                flow: str = "", offset: int = 0, limit: int = 300) -> list[dict]:
    q = db.query(TradeObservation).filter(
        TradeObservation.observation_type == "aggregate_trade_flow",
        TradeObservation.is_public_aggregate.is_(True),
        or_(TradeObservation.organization_id.is_(None), TradeObservation.organization_id == org_id),
    )
    if not include_demo:
        q = q.filter(TradeObservation.is_demo.is_(False))
    if hs:
        q = q.filter(TradeObservation.hs_code.startswith(hs))
    if category in AGRI_CATEGORIES:
        rule = AGRI_CATEGORIES[category]
        q = q.filter(or_(*(TradeObservation.hs_code.startswith(p) for p in rule.hs_prefixes)))
        for prefix in rule.excluded_hs_prefixes:
            q = q.filter(~TradeObservation.hs_code.startswith(prefix))
    # Imports are reported by the destination, exports by the origin.
    if origin and destination:
        q = q.filter(or_(
            and_(TradeObservation.trade_flow == "export", func.upper(TradeObservation.reporter_country) == origin,
                 func.upper(TradeObservation.partner_country) == destination),
            and_(TradeObservation.trade_flow == "import", func.upper(TradeObservation.reporter_country) == destination,
                 func.upper(TradeObservation.partner_country) == origin),
        ))
    elif origin or destination:
        country = origin or destination
        reporter = "export" if origin else "import"
        mirror = "import" if origin else "export"
        q = q.filter(or_(
            and_(TradeObservation.trade_flow == reporter, func.upper(TradeObservation.reporter_country) == country),
            and_(TradeObservation.trade_flow == mirror, func.upper(TradeObservation.partner_country) == country),
        ))
    if year_from:
        q = q.filter(TradeObservation.period_label >= str(year_from))
    if year_to:
        q = q.filter(TradeObservation.period_label < str(year_to + 1))
    if flow:
        q = q.filter(TradeObservation.trade_flow == flow)
    rows = q.order_by(TradeObservation.period_label.desc(), TradeObservation.id).offset(offset).limit(limit).all()
    result = []
    for r in rows:
        raw = r.raw_payload if isinstance(r.raw_payload, dict) else {}
        parts = (r.period_label or "").split("-")
        try:
            year = int(parts[0])
            month = int(parts[1]) if len(parts) > 1 else None
        except (ValueError, IndexError):
            continue
        quantity = raw.get("quantity")
        unit = raw.get("quantity_unit") or r.quantity_unit
        if quantity is None and r.quantity_mt is not None and unit in {"MT", "T", "TONNE", "TONNES"}:
            quantity = float(r.quantity_mt)
        result.append({
            "id": str(r.id), "commodity": r.commodity_name, "category": r.category_slug, "hs_code": r.hs_code,
            "reporter": r.reporter_country, "partner": r.partner_country, "flow": r.trade_flow,
            "year": year, "month": month, "quantity": quantity, "unit": unit,
            "value_usd": float(r.trade_value_usd) if r.trade_value_usd is not None else None,
            "source": r.source_name, "source_id": r.source_id, "source_url": r.provenance_url,
            "dataset_id": r.dataset_id, "retrieved_at": r.retrieved_at.isoformat(),
            "published_at": raw.get("published_at"), "license": r.license_name or r.license_terms,
            "is_demo": r.is_demo,
            "hs_version": raw.get("hs_version"), "is_estimate": raw.get("is_estimate"),
            "export_allowed": raw.get("export_allowed") is True,
        })
    return result


def fetch_public_preview(*, hs: str, origin: str, destination: str, year: int, flow: str = "export") -> list[dict]:
    """Always use the public preview endpoint without keys or paid subscriptions."""
    flow_code = "X" if flow == "export" else "M"
    params = {"cmdCode": hs, "period": str(year), "reporterCode": COMTRADE_CODES[origin],
              "partnerCode": COMTRADE_CODES[destination], "flowCode": flow_code}
    response = httpx.get(PREVIEW_URL, params=params, timeout=12.0, follow_redirects=False)
    response.raise_for_status()
    payload = response.json()
    records = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("Unexpected preview response")
    now = datetime.now(UTC).isoformat()
    rows = []
    for item in records[:500]:
        if not isinstance(item, dict) or str(item.get("cmdCode")) != hs:
            continue
        if (str(item.get("reporterCode")) != COMTRADE_CODES[origin]
                or str(item.get("partnerCode")) != COMTRADE_CODES[destination]
                or str(item.get("flowCode")) != flow_code
                or str(item.get("period") or item.get("refYear")) != str(year)):
            continue
        value = item.get("primaryValue")
        weight = item.get("netWgt")
        rows.append({
            "id": "comtrade-" + str(item.get("classificationCode") or "HS") + "-" + str(year),
            "commodity": item.get("cmdDesc") or "HS " + hs, "category": "", "hs_code": hs,
            "reporter": origin, "partner": destination, "flow": flow, "year": year, "month": None,
            "quantity": weight if isinstance(weight, (float, int)) and weight >= 0 else None,
            "unit": "kg" if isinstance(weight, (float, int)) and weight >= 0 else None,
            "value_usd": value if isinstance(value, (float, int)) and value >= 0 else None,
            "source": "UN Comtrade public preview", "source_id": "un_comtrade",
            "source_url": PREVIEW_URL + "?" + urlencode(params), "dataset_id": "C/A/HS",
            "retrieved_at": now, "published_at": None, "license": "UN Comtrade Terms of Use",
            "is_demo": False,
        })
    return rows


def safe_source_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2000:
        return None
    try:
        parsed = urlparse(value)
        return value if parsed.scheme in {"https", "http"} and parsed.netloc and not parsed.username else None
    except ValueError:
        return None


def research_sources(summary: dict) -> list[dict]:
    """Expose only recorded URLs and distinguish fetched pages from search snippets."""
    sources: dict[str, dict] = {}
    for group, level in (("citations", "citation"), ("fetch_results", "fetched"),
                         ("market_observations", "recorded_observation"), ("search_results", "search_result")):
        for item in (summary.get(group) or [])[:100]:
            if not isinstance(item, dict) or (group == "fetch_results" and not item.get("ok")):
                continue
            url = safe_source_url(item.get("final_url") or item.get("url") or item.get("source_url"))
            if not url or url in sources:
                continue
            metadata = item.get("metadata") or {}
            title = item.get("title") or item.get("source") or (metadata.get("title") if isinstance(metadata, dict) else None) or url
            sources[url] = {"title": str(title)[:300], "url": url, "retrieved_at": item.get("retrieved_at"),
                            "source_type": level}
    return list(sources.values())


def research_snapshot(job) -> dict:
    summary = job.result_summary or {}
    return {"job_id": str(job.id), "goal": (job.query_params or {}).get("goal"),
            "answer": summary.get("answer_markdown"), "citations": research_sources(summary),
            "limitations": summary.get("limitations") or [], "provider": job.provider_used}


def report_lines(data: dict) -> list[str]:
    filters = data.get("filters", {})
    lines = ["AGROVERSE AI | Market research report", "Created: " + str(data.get("created_at", "")),
             "Scope: " + " / ".join(str(filters.get(k) or "All") for k in ("commodity", "hs", "origin", "destination")),
             "", "Published statistics (as recorded)"]
    for row in data.get("rows", []):
        lines.append(f"{row.get('reporter')} -> {row.get('partner')} {row.get('flow')} | HS {row.get('hs_code')} | "
                     f"{row.get('year')}-{row.get('month') or 'annual'} | USD {row.get('value_usd')} | "
                     f"{row.get('quantity')} {row.get('unit')} | demo: {row.get('is_demo')}")
        lines.append(f"Source: {row.get('source')} | {row.get('source_url')} | "
                     f"Retrieved: {row.get('retrieved_at')} | Published: {row.get('published_at') or 'unknown'} | "
                     f"Dataset: {row.get('dataset_id')} | Terms: {row.get('license') or 'unknown'}")
    if not data.get("rows"):
        lines.append("No matching statistics are available for redistribution.")
    if data.get("price_rows"):
        lines.extend(["", "Permitted price observations"])
        for row in data["price_rows"]:
            lines.append(f"{row['commodity_slug']} | {row['market']}, {row['country']} | {row['observed_on']} | "
                         f"{row['price']} {row['currency']}/{row['unit']} | {row['kind']} | demo: {row['is_demo']}")
            lines.append(f"Source: {row['source_url']} | Retrieved: {row['retrieved_at']} | Terms: {row['license_terms']}")
    lines.extend(["", "Official references and manual checks"])
    for ref in data.get("compliance", []):
        lines.extend([f"{ref['jurisdiction']} | {ref['title']} | manual review | checked {ref['checked_at']}",
                      ref["note"], ref["url"]])
        lines.extend("Document to review: " + document for document in ref.get("documents", []))
    research = data.get("research") or {}
    lines.extend(["", "AI interpretation (unverified)", str(research.get("answer") or "No AI research attached.")])
    for citation in research.get("citations", []):
        lines.append("Research source: " + str(citation))
    for limitation in research.get("limitations", []):
        lines.append("Limitation: " + str(limitation))
    lines.extend(["", "Next actions: verify current requirements, review supplier evidence and confirm terms.",
                  DISCLAIMER])
    return lines


def export_report(data: dict, format_name: str) -> bytes:
    # Unknown reuse rights must not be treated as permission to redistribute observations.
    data = {**data, "rows": [r for r in data.get("rows", []) if r.get("export_allowed") is True]}
    if format_name == "csv":
        output = StringIO(newline="")
        fields = ["section", "commodity", "hs_code", "origin", "destination", "reporter", "partner", "flow",
                  "year", "month", "value_usd", "quantity", "unit", "source", "source_url", "retrieved_at",
                  "published_at", "dataset_id", "license", "is_demo", "detail"]
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()

        def write(values: dict) -> None:
            # Prevent spreadsheet formula execution in externally sourced text.
            writer.writerow({key: ("'" + value if isinstance(value, str) and
                                    value.lstrip().startswith(("=", "+", "-", "@")) else value)
                             for key, value in values.items() if key in fields})

        scope = data.get("filters") or {}
        context = {"commodity": scope.get("commodity"), "hs_code": scope.get("hs"),
                   "origin": scope.get("origin"), "destination": scope.get("destination")}
        for row in data.get("rows", []):
            write({**context, **row, "section": "statistics"})
        for row in data.get("price_rows", []):
            write({**context, "section": "price", "commodity": row["commodity_slug"], "quantity": row["price"],
                   "unit": row["currency"] + "/" + row["unit"], "source": row["source_id"],
                   "source_url": row["source_url"], "retrieved_at": row["retrieved_at"], "dataset_id": row["dataset_id"],
                   "license": row["license_terms"], "is_demo": row["is_demo"],
                   "detail": row["market"] + " · " + row["observed_on"] + " · " + row["kind"]})
        for ref in data.get("compliance", []):
            write({**context, "section": "compliance", "source": ref["title"], "source_url": ref["url"],
                   "retrieved_at": ref["checked_at"], "published_at": ref.get("published_at"),
                   "detail": ref["jurisdiction"] + ": " + ref["note"] +
                   " Documents to review: " + ", ".join(ref.get("documents", []))})
        research = data.get("research") or {}
        if research:
            write({**context, "section": "AI interpretation", "detail": research.get("answer") or ""})
            for citation in research.get("citations", []):
                write({**context, "section": "research source", "source": citation.get("title"),
                       "source_url": citation.get("url"), "retrieved_at": citation.get("retrieved_at"),
                       "detail": citation.get("source_type")})
            for limitation in research.get("limitations", []):
                write({**context, "section": "Limitation", "detail": str(limitation)})
        write({**context, "section": "Limitation", "detail": DISCLAIMER})
        if not data.get("rows"):
            write({**context, "section": "Limitation", "detail": "No matching statistics are available for redistribution."})
        return output.getvalue().encode("utf-8-sig")
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    output = BytesIO()
    styles = getSampleStyleSheet()
    story = []
    for index, line in enumerate(report_lines(data)):
        story.append(Paragraph(escape(line or " ").replace("\n", "<br/>"), styles["Title" if index == 0 else "BodyText"]))
        story.append(Spacer(1, 2 * mm))
    SimpleDocTemplate(output, title="AGROVERSE AI Market Research").build(story)
    return output.getvalue()
