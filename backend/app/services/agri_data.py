"""Governed agricultural observations. External adapters have fixed destinations."""
import hashlib
import logging
import os
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, text

from app.core.database import get_admin_session
from app.models.agri_data import (
    AgriCommodity,
    DataImportJob,
    MarketPrice,
    PriceAlertEvent,
    PriceAlertRule,
    PriceRevision,
)
from app.services.audit import record_audit_log


class _OgdLogFilter(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        if "api.data.gov.in" in message and "api-key=" in message:
            record.msg, record.args = "OGD request completed", ()
        return True


logging.getLogger("httpx").addFilter(_OgdLogFilter())

SOURCES = {
    "un_comtrade": {"name": "UN Comtrade", "hosts": ("comtradeapi.un.org", "comtrade.un.org"),
        "url": "https://comtrade.un.org/en/", "access": "Public preview or subscription API",
        "coverage": "Global goods trade", "frequency": "Reporter dependent", "limits": "Plan and endpoint dependent",
        "terms": "Check UN Comtrade license and subscription terms before redistribution."},
    "faostat": {"name": "FAOSTAT", "hosts": ("fao.org",), "url": "https://www.fao.org/faostat/en/",
        "access": "Bulk files and authenticated API", "coverage": "Global agriculture", "frequency": "Dataset dependent",
        "limits": "Check API documentation", "terms": "FAO statistical database terms and CC BY 4.0 apply where specified."},
    "apeda": {"name": "APEDA Agri Exchange", "hosts": ("apeda.gov.in",),
        "url": "https://agriexchange.apeda.gov.in/", "access": "Public reports; manual import after permission review",
        "coverage": "India and trade partners", "frequency": "Report dependent", "limits": "No public API assumed",
        "terms": "Third-party rights and commercial use require review."},
    "dgft": {"name": "DGFT", "hosts": ("dgft.gov.in",), "url": "https://www.dgft.gov.in/",
        "access": "Official policy publications", "coverage": "India", "frequency": "On policy changes",
        "limits": "No data API assumed", "terms": "Policy reference only; verify current notices."},
    "agmarknet": {"name": "AGMARKNET / OGD India", "hosts": ("data.gov.in", "agmarknet.gov.in"),
        "url": "https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi",
        "access": "OGD resource API key or permitted download", "coverage": "Indian wholesale markets",
        "frequency": "Daily where reported", "limits": "Resource and key dependent",
        "terms": "Check individual resource license and attribute the publisher."},
    "uae": {"name": "UAE official sources", "hosts": ("gov.ae",), "url": "https://u.ae/",
        "access": "Official portals and publications", "coverage": "United Arab Emirates", "frequency": "Authority dependent",
        "limits": "No unified API assumed", "terms": "Review the relevant authority's terms."},
    "synthetic": {"name": "Synthetic test fixture", "hosts": ("example.invalid",), "url": "https://example.invalid/",
        "access": "Local test import only", "coverage": "Synthetic", "frequency": "None", "limits": "Not live",
        "terms": "Synthetic fixture, not market evidence."},
}


class PriceInput(BaseModel):
    commodity_slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9-]+$")
    country: str = Field(pattern=r"^[A-Z]{2}$")
    market: str = Field(min_length=1, max_length=160)
    observed_on: date
    price: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    unit: str = Field(pattern=r"^(kg|tonne|quintal)$")
    kind: str = Field(default="reported", pattern=r"^(reported|estimate)$")
    source_id: str = Field(max_length=40)
    dataset_id: str = Field(min_length=1, max_length=120)
    source_url: str = Field(max_length=500)
    license_terms: str = Field(min_length=3, max_length=300)
    is_demo: bool = False
    export_allowed: bool = False

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value):
        url = urlparse(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Use a public HTTPS source URL without credentials or query parameters.")
        return value

    def check_source(self):
        source = SOURCES.get(self.source_id)
        host = urlparse(self.source_url).hostname or ""
        if not source or not any(host == h or host.endswith("." + h) for h in source["hosts"]):
            raise ValueError("Source URL does not match the registered source.")
        if (self.source_id == "synthetic") != self.is_demo:
            raise ValueError("Synthetic records must be labeled demo; real sources cannot be labeled synthetic.")
        if self.observed_on > date.today():
            raise ValueError("Observation date cannot be in the future.")


def price_dict(row):
    return {"id": str(row.id), "commodity_slug": row.commodity_slug, "country": row.country, "market": row.market,
            "observed_on": row.observed_on.isoformat(), "price": str(row.price), "currency": row.currency,
            "unit": row.unit, "kind": row.kind, "source_id": row.source_id, "dataset_id": row.dataset_id,
            "source_url": row.source_url, "license_terms": row.license_terms, "retrieved_at": row.retrieved_at.isoformat(),
            "is_demo": row.is_demo, "export_allowed": row.export_allowed, "flags": row.flags, "revision": row.revision}


def series_key(data, org):
    parts = [str(org or "global"), data.source_id, data.dataset_id, data.commodity_slug, data.country,
             data.market.casefold(), data.currency, data.unit, data.kind, str(data.is_demo)]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def ingest_prices(db, records, org=None):
    """Called in one transaction. Serializes writers per series and retains corrections."""
    result = {"inserted": 0, "updated": 0, "unchanged": 0, "flagged": 0}
    for item in records:
        item.check_source()
        if not db.get(AgriCommodity, item.commodity_slug):
            raise ValueError("Unknown commodity.")
        series = series_key(item, org)
        key = hashlib.sha256((series + str(item.observed_on)).encode()).hexdigest()
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": series})
        row = db.query(MarketPrice).filter_by(identity_key=key).first()
        if (row and row.price == item.price and row.source_url == item.source_url
                and row.license_terms == item.license_terms and row.export_allowed == item.export_allowed):
            result["unchanged"] += 1
            continue
        flags = []
        if (date.today() - item.observed_on).days > 30:
            flags.append("stale")
        previous = (db.query(MarketPrice).filter_by(organization_id=org, commodity_slug=item.commodity_slug,
            country=item.country, market=item.market, currency=item.currency, unit=item.unit, kind=item.kind,
            source_id=item.source_id, dataset_id=item.dataset_id, is_demo=item.is_demo)
            .filter(MarketPrice.observed_on < item.observed_on).order_by(MarketPrice.observed_on.desc()).first())
        if previous and abs(item.price - previous.price) / previous.price >= Decimal("0.5"):
            flags.append("large_change")
        if row:
            db.add(PriceRevision(price_id=row.id, revision=row.revision, snapshot=price_dict(row)))
            row.revision += 1
            for k, v in item.model_dump().items():
                setattr(row, k, v)
            row.flags, row.retrieved_at = flags, datetime.now(UTC)
            row.review_state, row.review_note, row.reviewed_by, row.reviewed_at = "pending", None, None, None
            result["updated"] += 1
        else:
            db.add(MarketPrice(identity_key=key, organization_id=org, flags=flags, **item.model_dump()))
            result["inserted"] += 1
        result["flagged"] += bool(flags)
        db.flush()
    return result


def evaluate_price_alerts(db):
    """Compare only like-for-like reported series; events are unique per revision."""
    db.execute(text("SELECT pg_advisory_xact_lock(781239445)"))
    rules = db.query(PriceAlertRule).filter_by(paused=False).all()
    for rule in rules:
        rows = (db.query(MarketPrice).filter(MarketPrice.commodity_slug == rule.commodity_slug,
            MarketPrice.is_demo.is_(False), MarketPrice.kind == "reported",
            MarketPrice.review_state != "needs_correction",
            or_(MarketPrice.organization_id.is_(None), MarketPrice.organization_id == rule.organization_id))
            .order_by(MarketPrice.observed_on.desc()).limit(500).all())
        seen = {}
        for row in rows:
            key = (row.organization_id, row.country, row.market.casefold(), row.currency, row.unit, row.source_id, row.dataset_id)
            latest = seen.get(key)
            if latest is None:
                seen[key] = row
                continue
            if latest is False or latest.observed_on == row.observed_on:
                continue
            change = (latest.price - row.price) / row.price * 100
            if abs(change) >= rule.threshold and not db.query(PriceAlertEvent.id).filter_by(
                    rule_id=rule.id, price_id=latest.id, revision=latest.revision).first():
                db.add(PriceAlertEvent(rule_id=rule.id, price_id=latest.id, revision=latest.revision,
                                      change_percent=change))
            # Compare the latest observation only with its immediate predecessor.
            seen[key] = False


def fetch_agmarknet(*, commodity_slug, resource_id, source_url, license_terms):
    """Read one bounded OGD page. Resource and key are server configuration only."""
    key = os.getenv("AGMARKNET_OGD_API_KEY", "")
    configured = os.getenv("AGMARKNET_OGD_RESOURCE_ID", "")
    if not key or not re.fullmatch(r"[a-fA-F0-9-]{36}", configured) or resource_id != configured:
        raise ValueError("AGMARKNET adapter is not configured for this resource.")
    # Never include request URLs or exception text in job errors, since the URL contains the key.
    try:
        with httpx.stream("GET", "https://api.data.gov.in/resource/" + configured,
                          params={"api-key": key, "format": "json", "limit": 500}, timeout=15,
                          follow_redirects=False) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > 2_000_000:
                    raise ValueError("Response exceeds limit.")
        import json
        payload = json.loads(content)
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("OGD request failed or returned an invalid response.") from None
    rows = payload.get("records")
    if not isinstance(rows, list):
        raise RuntimeError("OGD returned no records array.")
    results = []
    for r in rows[:500]:
        if str(r.get("commodity", "")).casefold() != commodity_slug.replace("-", " ").casefold():
            continue
        try:
            results.append(PriceInput(commodity_slug=commodity_slug, country="IN", market=r["market"],
                observed_on=datetime.strptime(r["arrival_date"], "%d/%m/%Y").date(), price=r["modal_price"],
                currency="INR", unit="quintal", source_id="agmarknet", dataset_id=configured,
                source_url=source_url, license_terms=license_terms))
        except (KeyError, ValueError):
            continue
    return results


def ingest_comtrade(db, config):
    """Import only the fixed public preview endpoint, without a subscription key."""
    from app.services.market_workspace import fetch_public_preview
    from app.trade_ai.ingestion import persist_aggregate_flows
    from app.trade_ai.schemas import (
        AdapterMode,
        AggregateTradeFlow,
        DataCategory,
        DataSourceId,
        ProvenanceMetadata,
    )

    rows = fetch_public_preview(hs=config["hs"], origin=config["reporter"], destination=config["partner"],
                                year=config["year"], flow=config["flow"])
    commodity = db.get(AgriCommodity, config["commodity_slug"])
    label = (commodity.name if commodity.classification_status == "heading"
             else "HS " + commodity.hs_code + " (broader than " + commodity.name + ")")
    flows = [AggregateTradeFlow(commodity_name=label, hs_code=r["hs_code"], category=commodity.category,
        reporter_country=r["reporter"], partner_country=r["partner"], trade_flow=r["flow"], period_year=r["year"],
        quantity=r["quantity"], quantity_unit=r["unit"], value_usd=r["value_usd"],
        export_allowed=config.get("export_allowed", False),
        provenance=ProvenanceMetadata(source_id=DataSourceId.UN_COMTRADE, source_name="UN Comtrade public preview",
            source_url=r["source_url"], dataset_id="C/A/HS:public-preview", license_name=r["license"],
            terms_summary=r["license"], mode=AdapterMode.LIVE_WHEN_CONFIGURED,
            data_category=DataCategory.AGGREGATE_TRADE_FLOW)) for r in rows]
    result = persist_aggregate_flows(db, flows, commit=False)
    return {"inserted": result.inserted, "updated": result.updated, "skipped": result.skipped, "observations": len(flows)}


def ingest_faostat_matrix(db, config, records):
    """Import reviewed FAOSTAT TM rows using an explicit item-to-HS mapping."""
    from app.services.marketplace_quality import normalize_country
    from app.trade_ai.ingestion import persist_aggregate_flows
    from app.trade_ai.schemas import (
        AdapterMode,
        AggregateTradeFlow,
        DataCategory,
        DataSourceId,
        ProvenanceMetadata,
    )

    commodity = db.get(AgriCommodity, config["commodity_slug"])
    grouped = {}
    elements = {"Export Quantity": ("export", "quantity", "tonnes"), "Import Quantity": ("import", "quantity", "tonnes"),
                "Export Value": ("export", "value", "1000 USD"), "Import Value": ("import", "value", "1000 USD")}
    for record in records:
        if str(record.get("Item Code")) != config["item_code"] or record.get("Element") not in elements:
            raise ValueError("FAOSTAT item or element does not match the reviewed mapping.")
        flow, field, unit = elements[record["Element"]]
        if str(record.get("Unit", "")).casefold() != unit.casefold():
            raise ValueError("Unexpected FAOSTAT unit.")
        reporter = normalize_country(str(record.get("Reporter Countries", "")))
        partner = normalize_country(str(record.get("Partner Countries", "")))
        year = int(record["Year"])
        value = Decimal(str(record["Value"]))
        if not value.is_finite() or value < 0:
            raise ValueError("Invalid FAOSTAT value.")
        key = (reporter, partner, year, flow)
        entry = grouped.setdefault(key, {})
        if field in entry:
            raise ValueError("Duplicate FAOSTAT element in the import.")
        entry[field] = value * (1000 if field == "value" else 1)
    dataset = "FAOSTAT:TM:" + ("demo:" if config["is_demo"] else "") + config["item_code"]
    flows = []
    for (reporter, partner, year, flow), values in grouped.items():
        flows.append(AggregateTradeFlow(commodity_name="FAOSTAT item " + config["item_code"] + " · " + commodity.name,
            hs_code=commodity.hs_code, category=commodity.category, reporter_country=reporter, partner_country=partner,
            trade_flow=flow, period_year=year, quantity=values.get("quantity"), quantity_unit="tonnes" if "quantity" in values else None,
            value_usd=values.get("value"), export_allowed=config.get("export_allowed", False),
            provenance=ProvenanceMetadata(source_id=DataSourceId.FAOSTAT,
                source_name="FAOSTAT detailed trade matrix", source_url="https://data.fao.org/catalog/dataset/955a7b61-ce56-4a04-adf5-61a3012eec84",
                dataset_id=dataset, license_name="CC BY 4.0", terms_summary="FAO statistical terms; attribution required",
                mode=AdapterMode.MANUAL_IMPORT, data_category=DataCategory.AGGREGATE_TRADE_FLOW, is_demo=config["is_demo"],
                notes="Manually reviewed FAOSTAT item to HS mapping; classification may be broader.")))
    result = persist_aggregate_flows(db, flows, commit=False)
    return {"inserted": result.inserted, "updated": result.updated, "skipped": result.skipped, "observations": len(flows)}


def ask_market_evidence(db, org_id, goal):
    """Return scoped observations only for explicit market-data questions."""
    if not re.search(r"\b(price|prices|trade|imports?|exports?|market|statistics|volume|value)\b", goal, re.I):
        return []
    items = db.query(AgriCommodity).all()
    matches = [c for c in items if re.search(r"\b" + re.escape(c.name) + r"\b", goal, re.I)
               or re.search(r"\b" + re.escape(c.slug) + r"\b", goal, re.I)]
    if not matches:
        return []
    # Prefer the most specific name when the question contains overlapping names.
    matches.sort(key=lambda c: len(c.name), reverse=True)
    item = matches[0]
    rows = (db.query(MarketPrice).filter(MarketPrice.commodity_slug == item.slug, MarketPrice.is_demo.is_(False),
        MarketPrice.kind == "reported", MarketPrice.review_state != "needs_correction",
        or_(MarketPrice.organization_id.is_(None), MarketPrice.organization_id == org_id))
        .order_by(MarketPrice.observed_on.desc()).limit(5).all())
    evidence = [{"type": "price", **price_dict(r)} for r in rows if not r.flags or r.review_state == "accepted"]
    from app.services.market_workspace import market_rows, safe_source_url
    for row in market_rows(db, org_id=org_id, hs=item.hs_code, category="", origin="", destination="", limit=5):
        if safe_source_url(row.get("source_url")):
            evidence.append({"type": "trade", **row})
    return evidence


def market_evidence_markdown(rows):
    lines = ["### Recorded market observations", "These are source observations. Check reporting scope and dates before interpretation."]
    for row in rows:
        if row["type"] == "price":
            lines.append(f"- {row['commodity_slug']}: {row['price']} {row['currency']}/{row['unit']} in {row['market']}, "
                         f"{row['country']} on {row['observed_on']} ({row['kind']}). "
                         f"[Source]({row['source_url']}) · retrieved {row['retrieved_at'][:10]}.")
        else:
            label = " (synthetic sample)" if row.get("is_demo") else ""
            if row.get("is_estimate"):
                label += " (estimated)"
            lines.append(f"- HS {row['hs_code']}, {row['reporter']} {row['flow']} to/from {row['partner']}, "
                         f"{row['year']}: USD {row['value_usd'] if row['value_usd'] is not None else 'unavailable'}; "
                           f"quantity {row['quantity'] if row['quantity'] is not None else 'unavailable'} {row['unit'] or ''}{label}. "
                         f"[Source]({row['source_url']}) · retrieved {row['retrieved_at'][:10]}.")
    return "\n".join(lines)


def run_data_tick():
    """Claim one durable import; transaction rollback makes interrupted writes retryable."""
    with get_admin_session() as db:
        now = datetime.now(UTC)
        job = (db.query(DataImportJob).filter(or_(
            (DataImportJob.status == "queued") & (DataImportJob.next_attempt_at <= now),
            (DataImportJob.status == "running") & (DataImportJob.lease_until < now)))
            .filter(DataImportJob.paused.is_(False))
            .order_by(DataImportJob.created_at).with_for_update(skip_locked=True).first())
        if not job:
            return False
        if job.attempts >= 3:
            job.status, job.result = "failed", {"error": "Retry limit reached."}
            db.commit()
            return True
        job.status, job.attempts, job.lease_until = "running", job.attempts + 1, now + timedelta(minutes=5)
        job_id = job.id
        db.commit()
    with get_admin_session() as db:
        job = db.query(DataImportJob).filter_by(id=job_id).with_for_update().one()
        try:
            from app.models.organization import Membership, User
            if not db.query(Membership.id).join(User, User.id == Membership.user_id).filter(
                Membership.user_id == job.actor_id, Membership.organization_id == job.organization_id,
                Membership.role == "admin", User.is_active.is_(True),
            ).first():
                raise ValueError("Import authorization was revoked.")
            payload = job.payload
            if payload["adapter"] == "comtrade":
                result = ingest_comtrade(db, payload["config"])
            elif payload["adapter"] == "faostat_matrix":
                result = ingest_faostat_matrix(db, payload["config"], payload["records"])
            elif payload["adapter"] == "agmarknet":
                records = fetch_agmarknet(**payload["config"])
                result = ingest_prices(db, records, org=uuid.UUID(str(job.organization_id)) if payload["private"] else None)
            else:
                records = [PriceInput.model_validate(r) for r in payload["records"]]
                result = ingest_prices(db, records, org=uuid.UUID(str(job.organization_id)) if payload["private"] else None)
            evaluate_price_alerts(db)
            job.status, job.result, job.completed_at, job.lease_until = "completed", result, datetime.now(UTC), None
            if job.repeat_minutes:
                job.status, job.attempts = "queued", 0
                job.next_attempt_at = datetime.now(UTC) + timedelta(minutes=job.repeat_minutes)
            record_audit_log(db, action="agri.import_completed", resource_type="agri_data_import_job", resource_id=str(job.id),
                actor_user_id=job.actor_id, actor_org_id=job.organization_id, metadata=result)
            db.commit()
        except Exception:
            db.rollback()
            job = db.query(DataImportJob).filter_by(id=job_id).with_for_update().one()
            job.status = "failed" if job.attempts >= 3 else "queued"
            job.result = {"error": "Import validation or source access failed. Review configuration and records."}
            job.next_attempt_at, job.lease_until = datetime.now(UTC) + timedelta(seconds=60), None
            db.commit()
    return True
