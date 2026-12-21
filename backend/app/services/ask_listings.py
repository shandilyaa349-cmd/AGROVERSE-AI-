"""Bounded, permission-filtered marketplace evidence for ASK comparisons."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import (
    Company,
    DatasetDefinition,
    DatasetRow,
    DiscoveredCompany,
    EvidenceObservation,
    Membership,
    Product,
    ResearchJob,
    SavedLead,
)


def selected_listings(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, raw_ids: object):
    if not isinstance(raw_ids, list) or len(raw_ids) > 4:
        return "", []
    try:
        ids = list(dict.fromkeys(uuid.UUID(str(value)) for value in raw_ids))
    except (ValueError, TypeError):
        return "", []
    if not ids or not db.query(Membership).filter_by(organization_id=org_id, user_id=user_id).first():
        return "", []
    rows = (
        db.query(Product, Company)
        .join(Company, Product.company_id == Company.id)
        .filter(
            Product.id.in_(ids),
            or_(
                Product.organization_id == org_id,
                (Product.moderation_status == "approved") & (Company.moderation_status == "approved"),
            ),
        )
        .all()
    )
    records, citations = [], []
    checked = datetime.now(timezone.utc).isoformat()
    for product, company in rows:
        url = f"/products/{product.id}"
        record = {
            "listing": product.title, "supplier": company.display_name,
            "hs_code": product.hs_code, "origin": product.origin_country,
            "moq": str(product.moq), "unit": product.unit,
            "price_min_usd": str(product.price_min_usd) if product.price_min_usd is not None else None,
            "price_max_usd": str(product.price_max_usd) if product.price_max_usd is not None else None,
            "grade": product.variety_grade, "packaging": product.packaging_details,
            "availability_declared": product.availability_status,
            "company_verification": company.verification_status,
            "updated_at": product.updated_at.isoformat(), "demo": product.is_demo or company.is_demo,
            "url": url,
        }
        records.append(record)
        citations.append({
            "title": product.title, "url": url, "source_type": "marketplace_listing",
            "retrieved_at": checked, "published_at": None,
            "excerpt": json.dumps(record, ensure_ascii=False)[:500],
        })
    while records and len(json.dumps(records, ensure_ascii=False)) > 6000:
        records.pop()
        citations.pop()
    return json.dumps(records, ensure_ascii=False) if records else "", citations


def shortlisted_listings(db: Session, org_id: uuid.UUID, user_id: uuid.UUID):
    """Load only the caller's saved marketplace and research records."""
    if not db.query(Membership).filter_by(organization_id=org_id, user_id=user_id).first():
        return "", []
    ids = [r.target_id for r in db.query(SavedLead).filter_by(
        organization_id=org_id, user_id=user_id, target_type="product", status="shortlisted",
    ).order_by(SavedLead.created_at.desc()).limit(4).all()]
    context, citations = selected_listings(db, org_id, user_id, [str(i) for i in ids])
    records = json.loads(context) if context else []
    dataset = db.query(DatasetDefinition).filter_by(organization_id=org_id, user_id=user_id).filter(
        DatasetDefinition.filters_json["kind"].as_string() == "agent_shortlist",
    ).first()
    if dataset:
        rows = (db.query(DiscoveredCompany)
                .join(DatasetRow, DatasetRow.discovered_company_id == DiscoveredCompany.id)
                .join(ResearchJob, DiscoveredCompany.job_id == ResearchJob.id)
                .filter(DatasetRow.dataset_id == dataset.id, DatasetRow.organization_id == org_id,
                        DiscoveredCompany.organization_id == org_id, ResearchJob.organization_id == org_id,
                        ResearchJob.requested_by_user_id == user_id, DiscoveredCompany.company_type == "supplier")
                .limit(max(0, 10 - len(records))).all())
        for company in rows:
            evidence = (db.query(EvidenceObservation).filter_by(
                organization_id=org_id, discovered_company_id=company.id, source_type="public_web",
            ).filter(EvidenceObservation.field_name.in_(["product", "moq", "price"])).limit(10).all())
            for source in evidence:
                if source.source_url.startswith(("https://", "http://")) and source.excerpt:
                    citations.append({"title": company.legal_name + " " + source.field_name,
                        "url": source.source_url, "source_type": "public_web",
                        "retrieved_at": source.retrieved_at.isoformat(), "excerpt": source.excerpt[:500]})
            fields = {e.field_name for e in evidence if e.excerpt}
            records.append({"listing": company.legal_name, "supplier": company.legal_name,
                "origin": company.country_code, "moq": company.moq_summary if "moq" in fields else None, "unit": None,
                "price_min_usd": None, "price_max_usd": None,
                "price_display": company.price_summary if "price" in fields else None,
                "company_verification": company.verification_state,
                "updated_at": company.updated_at.isoformat(), "demo": False})
    return (json.dumps(records, ensure_ascii=False) if records else ""), citations


def listing_summary(context: str, goal: str = "") -> str:
    def cell(value: object) -> str:
        return str(value if value is not None else "Not provided").replace("|", " ").replace("\n", " ").replace("[", "").replace("]", "")

    items = json.loads(context)
    if re.search(r"\bcompare\b", goal, re.I):
        from app.trade_ai.ask.ollama_client import mass_kg, parse_search_requirements

        def moq_key(item):
            match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z_ ]+)\s*", str(item.get("moq") or ""))
            unit = mass_kg(1, match.group(2) if match else item.get("unit") or "")
            value = float(match.group(1)) if match else item.get("moq")
            return float(value) * unit if value is not None and unit else None

        def key(item):
            if re.search(r"\bprice\b", goal, re.I):
                parsed = parse_search_requirements("price: " + (item.get("price_display") or "")).get("price")
                currency = parsed["currency"] if parsed else "USD"
                value = parsed["value"] if parsed else item.get("price_min_usd")
                unit = mass_kg(1, (parsed.get("unit") or "") if parsed else item.get("unit") or "")
                return (value is None or not unit, currency, float(value) / unit if value is not None and unit else 0,
                        moq_key(item) is None, moq_key(item) or 0)
            value = moq_key(item)
            return (value is None, value or 0)

        if re.search(r"\b(?:price|moq)\b", goal, re.I):
            items.sort(key=key)
    rows = ["| Listing | Origin | MOQ | Indicative price | Verification | Updated |",
            "| --- | --- | --- | --- | --- | --- |"]
    for item in items:
        price = " – ".join(cell(item[k]) for k in ("price_min_usd", "price_max_usd") if item.get(k) is not None)
        price = ("USD " + price + " / " + str(item["unit"])) if price and item.get("unit") else item.get("price_display")
        rows.append("| " + " | ".join(cell(v) for v in (
            item["listing"] + (" (demo)" if item["demo"] else ""), item["origin"],
            (str(item["moq"]) + " " + (item["unit"] or "")).strip() if item.get("moq") is not None else None, price or None,
            item["company_verification"], item["updated_at"],
        )) + " |")
    return "\n".join(rows)
