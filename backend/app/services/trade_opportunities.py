"""Comparable, source-preserving agricultural market evidence and opportunity ranking."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from math import isfinite

from sqlalchemy import func, or_

from app.core.country_reference import COUNTRIES
from app.models import Company, Product, TradeObservation, TradeOpportunityAccess
from app.services.market_workspace import PREVIEW_URL, compliance_references, safe_source_url
from app.services.marketplace_quality import normalize_country

WEIGHTS = {"demand": 35, "growth": 25, "relationship": 20, "freshness": 10, "suppliers": 5, "access": 5}
WORLD = {"WLD", "WORLD", "0", "000"}

ACCESS_REFERENCES = {
    "GB": ("UK cereal import guidance", "https://www.gov.uk/government/publications/importing-cereals/importing-cereals"),
    "US": ("FDA food imports", "https://www.fda.gov/importing-food-products-united-states"),
    "SA": ("Saudi food clearance requirements", "https://www.sfda.gov.sa/sites/default/files/2025-04/ConditionsRequirementsFoodClearanceE.pdf"),
    **{c: ("EU official controls on imported products", "https://food.ec.europa.eu/horizontal-topics/official-controls-and-enforcement/imported-products_en")
       for c in ("AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE")},
}


def guidance(hs: str, origin: str, market: str) -> list[dict]:
    refs = compliance_references("", hs, origin, market)
    if market in ACCESS_REFERENCES:
        title, url = ACCESS_REFERENCES[market]
        refs.append({"title": title, "url": url, "jurisdiction": market, "checked_at": "2026-12-18",
                     "status": "manual_review", "note": "Review current product-specific and destination requirements."})
    return refs


def country(value: str | None) -> str:
    try:
        return normalize_country(value or "")
    except ValueError:
        return ""


def valid_value(value) -> bool:
    return isinstance(value, (int, float)) and isfinite(value) and value >= 0


def comparable_rows(rows: list[dict], hs: str, include_demo: bool) -> list[dict]:
    result = []
    for row in rows:
        if (row.get("hs_code") != hs or row.get("month") or not row.get("hs_version")
                or row.get("is_estimate") is True or (row.get("is_demo") and not include_demo)
                or not valid_value(row.get("value_usd")) or not safe_source_url(row.get("source_url"))
                or not row.get("source_id") or not row.get("dataset_id")):
            continue
        result.append(row)
    return result


def compare(rows: list[dict], *, hs: str, origin: str, markets: list[str], weights: dict,
            include_demo: bool = False, supplier_counts: dict | None = None, year: int | None = None,
            now_year: int | None = None, access: dict | None = None) -> dict:
    now_year = now_year or datetime.now(UTC).year
    supplier_counts = supplier_counts or {}
    access = access or {}
    usable = comparable_rows(rows, hs, include_demo)
    # Only importer-reported world totals measure demand. Never sum bilateral or mirror reports.
    cohorts: dict[tuple, dict[str, dict]] = {}
    for row in usable:
        market = country(row.get("reporter"))
        if (market not in markets or row.get("flow") != "import"
                or str(row.get("partner") or "").upper() not in WORLD
                or (year and row["year"] > year)):
            continue
        key = (row["source_id"], row["dataset_id"], row["hs_version"], bool(row.get("is_demo")))
        slot = cohorts.setdefault(key, {})
        index = market + ":" + str(row["year"])
        if index not in slot or str(row.get("retrieved_at")) > str(slot[index].get("retrieved_at")):
            slot[index] = row
    choices = []
    for key, group in cohorts.items():
        for y in {r["year"] for r in group.values()}:
            coverage = sum(m + ":" + str(y) in group for m in markets)
            choices.append((coverage, y, key, group))
    chosen = max(choices, key=lambda c: (c[0], c[1], not c[2][3], str(c[2]))) if choices else None
    if not chosen:
        return {"markets": [{"country": m, "score": None, "factors": {}, "missing": list(WEIGHTS),
                             "observation": None, "previous": None, "guidance": guidance(hs, origin, m),
                             "reasons": ["No comparable annual world-import observation with a known HS version."]}
                            for m in markets], "year": None, "cohort": None, "weights": weights,
                "limitations": ["Import statistics describe historical demand, not confirmed orders."]}
    coverage, selected_year, cohort, group = chosen
    observations = {m: group.get(m + ":" + str(selected_year)) for m in markets}
    maximum = max((r["value_usd"] for r in observations.values() if r), default=0)
    output = []
    for market in markets:
        current = observations[market]
        previous = group.get(market + ":" + str(selected_year - 1))
        factors = dict.fromkeys(WEIGHTS)
        evidence = []
        reasons = []
        if current:
            evidence.append(current)
            if maximum > 0:
                factors["demand"] = 100 * current["value_usd"] / maximum
            if previous and previous["value_usd"] > 0:
                growth = (current["value_usd"] / previous["value_usd"] - 1) * 100
                factors["growth"] = max(0, min(100, 50 + growth / 2))
                evidence.append(previous)
                reasons.append(f"Year-on-year change {growth:.1f}%")
            age = max(0, now_year - selected_year)
            factors["freshness"] = 100 if age <= 2 else 50 if age <= 4 else 0
            if age > 2:
                reasons.append("Annual observations are over two years old.")
        bilateral = [r for r in usable if r["year"] == selected_year
                     and r["source_id"] == cohort[0] and r["dataset_id"] == cohort[1]
                     and r["hs_version"] == cohort[2] and bool(r.get("is_demo")) == cohort[3]
                     and ((r["flow"] == "import" and country(r.get("reporter")) == market and country(r.get("partner")) == origin)
                          or (r["flow"] == "export" and country(r.get("reporter")) == origin and country(r.get("partner")) == market))]
        if bilateral:
            factors["relationship"] = 100
            evidence.append(max(bilateral, key=lambda r: str(r.get("retrieved_at"))))
            reasons.append("A bilateral trade observation is recorded.")
        if supplier_counts.get(market, 0):
            factors["suppliers"] = 100
            reasons.append("Approved marketplace listings declare this destination; capacity is unconfirmed.")
        assessment = access.get(market)
        if assessment and assessment["current"]:
            factors["access"] = {"low": 100, "moderate": 50, "high": 0}[assessment["constraint_level"]]
            reasons.append("Market access uses an organization-reviewed assessment.")
        else:
            reasons.append("Market access needs a current qualified review.")
        missing = [k for k, v in factors.items() if v is None]
        known = [k for k, v in factors.items() if v is not None and weights[k] > 0]
        score = None
        if current and coverage >= 2 and len(known) >= 3:
            score = round(sum(factors[k] * weights[k] for k in known) / sum(weights[k] for k in known), 1)
        if score is None:
            reasons.append("Insufficient comparable evidence for ranking.")
        output.append({"country": market, "score": score, "factors": factors, "missing": missing,
                       "observation": current, "previous": previous if current else None,
                       "evidence": evidence, "supplier_count": supplier_counts.get(market, 0),
                       "reasons": reasons, "guidance": guidance(hs, origin, market), "access": assessment})
    return {"markets": output, "year": selected_year, "cohort": {"source_id": cohort[0], "dataset_id": cohort[1],
            "hs_version": cohort[2], "is_demo": cohort[3]}, "weights": weights,
            "limitations": ["Historical imports are not orders or buyer intent.",
                            "Scores use only known factors; missing factors are excluded. Access requires a current organization review.",
                            "Only a shared source, dataset, HS version and reporting year are compared."]}


def country_labels(codes: list[str]) -> set[str]:
    labels = {v.upper() for c in codes for v in (c, COUNTRIES.get(c, c))}
    labels.update(alias.upper() for alias, code in {"UAE": "AE", "UK": "GB", "USA": "US"}.items() if code in codes)
    return labels


def load_rows(db, org_id, hs: str, year: int, include_demo: bool, years: int = 2,
              markets: list[str] | None = None, origin: str | None = None) -> list[dict]:
    q = db.query(TradeObservation).filter(
        TradeObservation.observation_type == "aggregate_trade_flow",
        TradeObservation.is_public_aggregate.is_(True),
        or_(TradeObservation.organization_id.is_(None), TradeObservation.organization_id == org_id),
        TradeObservation.hs_code == hs,
        TradeObservation.period_label.in_([str(year - i) for i in range(years)]))
    if not include_demo:
        q = q.filter(TradeObservation.is_demo.is_(False))
    reporter = func.upper(TradeObservation.reporter_country)
    partner = func.upper(TradeObservation.partner_country)
    world = partner.in_(WORLD)
    if markets:
        destinations = country_labels(markets)
        clauses = [((TradeObservation.trade_flow == "import") & reporter.in_(destinations) & world)]
        if origin:
            origins = country_labels([origin])
            clauses.extend([
                (TradeObservation.trade_flow == "import") & reporter.in_(destinations) & partner.in_(origins),
                (TradeObservation.trade_flow == "export") & reporter.in_(origins) & partner.in_(destinations),
            ])
        q = q.filter(or_(*clauses))
    elif origin:
        origins = country_labels([origin])
        q = q.filter(or_((TradeObservation.trade_flow == "import") & world,
                         (TradeObservation.trade_flow == "import") & partner.in_(origins),
                         (TradeObservation.trade_flow == "export") & reporter.in_(origins)))
    records = q.order_by(TradeObservation.retrieved_at.desc()).limit(5001).all()
    if len(records) > 5000:
        raise ValueError("Too many observations. Narrow the reporting period or classification.")
    return [{"id": str(r.id), "hs_code": r.hs_code, "reporter": r.reporter_country, "partner": r.partner_country,
             "flow": r.trade_flow, "year": int(r.period_label), "month": None,
             "value_usd": float(r.trade_value_usd) if r.trade_value_usd is not None else None,
             "quantity": (r.raw_payload or {}).get("quantity"), "unit": r.quantity_unit,
             "source": r.source_name, "source_id": r.source_id, "source_url": r.provenance_url,
             "dataset_id": r.dataset_id, "retrieved_at": r.retrieved_at.isoformat(),
             "published_at": (r.raw_payload or {}).get("published_at"),
             "license": r.license_name, "is_demo": r.is_demo,
             "hs_version": (r.raw_payload or {}).get("hs_version"),
             "is_estimate": (r.raw_payload or {}).get("is_estimate"),
             "export_allowed": (r.raw_payload or {}).get("export_allowed") is True} for r in records]


def ask_lane_evidence(db, org_id, scope: object) -> list[dict]:
    """Retrieve only server-owned observations for a validated ASK lane."""
    from app.trade_ai.taxonomy import is_agricultural_hs_code

    if not isinstance(scope, dict):
        return []
    hs, origin, market, year = (scope.get(k) for k in ("hs", "origin", "market", "year"))
    if (not isinstance(hs, str) or not is_agricultural_hs_code(hs)
            or not isinstance(origin, str) or origin not in COUNTRIES
            or not isinstance(market, str) or market not in COUNTRIES or market == origin
            or type(year) is not int or not 1960 <= year <= datetime.now(UTC).year
            or type(scope.get("include_demo", False)) is not bool):
        return []
    rows = load_rows(db, org_id, hs, year, scope.get("include_demo", False),
                     years=2, markets=[market], origin=origin)
    return [{"type": "trade", **r} for r in rows if safe_source_url(r.get("source_url"))][:8]


def access_dict(record) -> dict:
    return {"market": record.market, "constraint_level": record.constraint_level, "source_url": record.source_url,
            "note": record.note, "reviewed_on": record.reviewed_on.isoformat(),
            "current": datetime.now(UTC).date() - timedelta(days=180) <= record.reviewed_on <= datetime.now(UTC).date()}


def access_assessments(db, org_id, hs: str, origin: str) -> dict:
    return {r.market: access_dict(r) for r in db.query(TradeOpportunityAccess).filter_by(
        organization_id=org_id, hs=hs, origin=origin).all()}


def listing_counts(db, hs: str, origin: str, markets: list[str]) -> dict:
    if not markets:
        return {}
    names = {origin.upper(), COUNTRIES.get(origin, origin).upper()}
    rows = db.query(Product.destination_markets).join(Company, Company.id == Product.company_id).filter(
        Product.hs_code == hs, Product.moderation_status == "approved", Product.is_demo.is_(False),
        func.upper(Product.origin_country).in_(names),
        Company.moderation_status == "approved", Company.is_demo.is_(False)).all()
    destinations = [{country(v) for v in (row[0] or [])} for row in rows]
    return {m: sum(m in values for values in destinations) for m in markets}


def refresh_comtrade(db, org_id, *, hs: str, market: str, year: int, partner: str | None = None) -> int:
    """Import one annual observation. The public preview accepts one period per request."""
    import json
    import time
    from pathlib import Path
    from urllib.parse import urlencode

    import httpx
    from sqlalchemy import text

    from app.trade_ai.ingestion import persist_aggregate_flows
    from app.trade_ai.schemas import (
        AdapterMode,
        AggregateTradeFlow,
        DataCategory,
        DataSourceId,
        ProvenanceMetadata,
    )

    codes = json.loads(Path(__file__).with_name("trade_country_codes.json").read_text(encoding="utf-8"))
    partner_code = codes[partner]["code"] if partner else "0"
    params = {"cmdCode": hs, "period": str(year), "reporterCode": codes[market]["code"],
              "partnerCode": partner_code, "flowCode": "M"}
    # Serialize public requests across workers and leave a one-second gap.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('agroverse:comtrade-public-preview'))"))
    try:
        response = httpx.get(PREVIEW_URL, params=params, timeout=12.0, follow_redirects=False)
    finally:
        time.sleep(1.1)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Invalid public preview response.")
    flows = []
    for row in payload["data"][:500]:
        if not isinstance(row, dict):
            continue
        try:
            period = int(str(row.get("period") or row.get("refYear")))
        except (TypeError, ValueError):
            continue
        if (str(row.get("cmdCode")) != hs or str(row.get("reporterCode")) != codes[market]["code"]
                or str(row.get("partnerCode")) != partner_code or str(row.get("flowCode")) != "M"
                or period != year or row.get("freqCode", "A") != "A"
                or row.get("partner2Code", 0) not in (0, "0")
                or row.get("customsCode", "C00") != "C00" or row.get("motCode", 0) not in (0, "0")):
            continue
        value = row.get("primaryValue")
        if not valid_value(value):
            continue
        version = row.get("classificationCode")
        if not isinstance(version, str) or not version:
            version = None
        flows.append(AggregateTradeFlow(
            commodity_name=str(row.get("cmdDesc") or "HS " + hs)[:256], hs_code=hs, category="agriculture",
            reporter_country=market, partner_country=partner or "WLD", trade_flow="import", period_year=period,
            quantity=row.get("netWgt") if valid_value(row.get("netWgt")) else None, quantity_unit="kg",
            value_usd=value, hs_version=version,
            is_estimate=True if row.get("isValueEstimated") is True else None,
            provenance=ProvenanceMetadata(source_id=DataSourceId.UN_COMTRADE,
                source_name="UN Comtrade public preview", source_url=PREVIEW_URL + "?" + urlencode(params),
                dataset_id="C/A/HS:public-preview:org:" + str(org_id), license_name="UN Comtrade terms",
                terms_summary="Check UN Comtrade terms before redistribution.", mode=AdapterMode.LIVE_WHEN_CONFIGURED,
                data_category=DataCategory.AGGREGATE_TRADE_FLOW)))
    if flows:
        persist_aggregate_flows(db, flows, organization_id=org_id, commit=False)
    return len(flows)
