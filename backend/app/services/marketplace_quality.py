"""Scoped verification, normalization and advisory marketplace quality checks."""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import and_, exists, func
from sqlalchemy.orm import Session

from app.core.country_reference import COUNTRIES
from app.core.database import set_rls_context
from app.models import (
    Company,
    MarketplaceQualityReview,
    Product,
    StoredFile,
    VerificationEvidence,
    VerificationRecord,
)

_COUNTRY_LOOKUP = {name.casefold(): code for code, name in COUNTRIES.items()}
_COUNTRY_LOOKUP.update({code.casefold(): code for code in COUNTRIES})
_COUNTRY_LOOKUP.update({"uae": "AE", "united arab emirates": "AE", "uk": "GB", "usa": "US"})
REVIEW_INTERVAL = timedelta(days=365)
SCOPES = {
    "IEC_DGFT": "DGFT importer-exporter registration",
    "GSTIN": "GST registration",
    "APEDA_ERCMC": "APEDA registration",
    "BUSINESS_REGISTRY": "Business registry identity",
    "PHYTOSANITARY": "Phytosanitary document",
}
IDENTITY_TYPES = ("IEC_DGFT", "GSTIN", "APEDA_ERCMC", "BUSINESS_REGISTRY")
# Supported HS 2022 examples. National extensions require jurisdiction-specific review.
# https://unstats.un.org/unsd/econstats/classifications/econ/structure?classificationId=2089&language=EN
HS2022 = {
    "1001": {"100111", "100119", "100191", "100199"},
    "1003": {"100310", "100390"}, "1005": {"100510", "100590"},
    "1006": {"100610", "100620", "100630", "100640"},
    "0909": {"090921", "090922", "090931", "090932", "090961", "090962"},
    "0910": {"091011", "091012", "091020", "091030", "091091", "091099"},
    "0801": {"080111", "080112", "080119", "080131", "080132"},
    "0802": {"080211", "080212", "080231", "080232", "080241", "080242", "080251", "080252", "080261", "080262", "080270", "080280", "080290"},
    "0804": {"080410", "080420", "080430", "080440", "080450"},
    "1207": {"120710", "120721", "120729", "120730", "120740", "120750", "120760", "120770", "120791", "120799"},
}
UNITS = {"mt": "mt", "tonne": "mt", "tonnes": "mt", "metric ton": "mt", "metric tonne": "mt",
         "kg": "kg", "kilogram": "kg", "kilograms": "kg", "quintal": "quintal",
         "bag_25kg": "bag_25kg", "bag_50kg": "bag_50kg", "carton": "carton",
         "crate": "crate", "tin": "tin", "bale": "bale", "drum": "drum", "packet": "packet"}


def normalize_country(value: str) -> str:
    code = _COUNTRY_LOOKUP.get(" ".join(value.strip().casefold().split()))
    if not code:
        raise ValueError("Select a supported country name or ISO country code.")
    return code


def normalize_unit(value: str) -> str:
    unit = UNITS.get(value.strip().casefold())
    if not unit:
        raise ValueError("Unsupported quantity unit. Use a listed trade unit.")
    return unit


def quality_warnings(title: str, hs_code: str, unit: str, minimum=None, maximum=None) -> list[str]:
    warnings = []
    digits = re.sub(r"\D", "", hs_code)
    known = HS2022.get(digits[:4])
    if known and len(digits) >= 6 and digits[:6] not in known:
        warnings.append("HS subheading is outside the supported HS 2022 reference.")
    elif not known or len(digits) < 6 or len(digits) > 6:
        warnings.append("Exact classification or national tariff extension needs review.")
    for word, heading in {"basmati": "1006", "rice": "1006", "wheat": "1001", "turmeric": "091030",
                          "maize": "1005", "cumin": "0909"}.items():
        if re.search(rf"\b{word}\b", title, re.I) and not digits.startswith(heading):
            warnings.append(f"Title and HS code may disagree for {word}.")
    if minimum is not None and maximum is not None and minimum > maximum:
        warnings.append("Minimum price exceeds maximum price.")
    if unit.strip().casefold() not in UNITS:
        warnings.append("Quantity unit needs review.")
    return warnings


def public_source_url(value: str | None) -> str | None:
    if not value:
        return None
    p = urlsplit(value.strip())
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("Public source must be an HTTPS URL without credentials, query or fragment.")
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def evidence_freshness(retrieved_at: datetime | None, conflicting: bool = False) -> str:
    if conflicting:
        return "conflicting"
    if not retrieved_at:
        return "unknown"
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - retrieved_at
    if age < timedelta(0):
        return "unknown"
    return "stale" if age > timedelta(days=180) else "recent"


def has_dated_source(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    try:
        url = urlsplit(str(entry.get("source_url") or entry.get("url") or ""))
        retrieved = datetime.fromisoformat(str(entry.get("retrieved_at") or "").replace("Z", "+00:00"))
        if retrieved.tzinfo is None:
            retrieved = retrieved.replace(tzinfo=timezone.utc)
        return bool(url.scheme in {"http", "https"} and url.hostname and not url.username and not url.password
                    and retrieved <= datetime.now(timezone.utc) and not entry.get("is_conflicting"))
    except (TypeError, ValueError):
        return False


def current_verification_filter(now: datetime | None = None, *, include_documents: bool = False):
    now = now or datetime.now(timezone.utc)
    scope = True if include_documents else VerificationRecord.verification_type.in_(IDENTITY_TYPES)
    return and_(scope, VerificationRecord.status == "verified", VerificationRecord.reviewer_user_id.isnot(None),
                VerificationRecord.reviewed_at.isnot(None),
                VerificationRecord.reviewed_at >= now - REVIEW_INTERVAL,
                (VerificationRecord.expires_at.is_(None) | (VerificationRecord.expires_at >= now.date())),
                exists().where(VerificationEvidence.verification_record_id == VerificationRecord.id)
                .where(VerificationEvidence.file_id == StoredFile.id)
                .where(StoredFile.organization_id == VerificationRecord.organization_id)
                .where(VerificationEvidence.organization_id == VerificationRecord.organization_id)
                .where(StoredFile.quarantine_status == "clean"))


def effective_record_status(record: VerificationRecord, today: date | None = None) -> str:
    today = today or datetime.now(timezone.utc).date()
    if record.status == "verified":
        reviewed = record.reviewed_at
        if not record.reviewer_user_id or not reviewed:
            return "pending"
        if (record.expires_at and record.expires_at < today) or reviewed.date() < today - REVIEW_INTERVAL:
            return "expired"
    return record.status


def public_trust(db: Session, company_ids: list[uuid.UUID]) -> dict:
    if not company_ids:
        return {}
    rows = db.query(VerificationRecord).filter(VerificationRecord.company_id.in_(company_ids)).all()
    supported = {r[0] for r in db.query(VerificationRecord.id).filter(
        VerificationRecord.company_id.in_(company_ids), current_verification_filter(include_documents=True)
    ).all()}
    result = {}
    for row in rows:
        status = effective_record_status(row)
        if status == "verified" and row.id not in supported:
            status = "pending"
        item = result.setdefault(row.company_id, {"claims": [], "statuses": []})
        if row.verification_type in IDENTITY_TYPES:
            item["statuses"].append(status)
        if status in {"verified", "expired"} and row.reviewer_user_id and row.reviewed_at:
            item["claims"].append({"type": row.verification_type, "scope": SCOPES.get(row.verification_type, "Registration"),
                                  "status": status, "checked_at": row.reviewed_at,
                                  "expires_at": row.expires_at, "source_url": row.public_source_url})
    for item in result.values():
        states = item.pop("statuses")
        item["status"] = ("verified" if "verified" in states else "pending" if any(s in {"pending", "needs_clarification"} for s in states)
                          else "expired" if "expired" in states else "rejected" if "rejected" in states else "unverified")
    return result


def refresh_company_verification(db: Session, company: Company) -> None:
    # Flush the decision before computing the current aggregate.
    db.flush()
    state = public_trust(db, [company.id]).get(company.id, {}).get("status", "unverified")
    company.verification_status = "unverified" if state == "expired" else state


def _normalized_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def add_quality_review(db: Session, org_id, target_type: str, target_id, reason: str) -> None:
    exists = db.query(MarketplaceQualityReview).filter(
        MarketplaceQualityReview.target_id == target_id, MarketplaceQualityReview.target_type == target_type,
        MarketplaceQualityReview.reason == reason, MarketplaceQualityReview.status.in_(["pending", "needs_clarification"]),
    ).first()
    if not exists:
        db.add(MarketplaceQualityReview(organization_id=org_id, target_type=target_type, target_id=target_id, reason=reason))


def flag_listing_quality(db: Session, product: Product) -> bool:
    reasons = quality_warnings(product.title, product.hs_code, product.unit, product.price_min_usd, product.price_max_usd)
    if not product.description and not product.variety_grade:
        reasons.append("Listing has no description or grade information.")
    for reason in reasons:
        add_quality_review(db, product.organization_id, "product", product.id, reason)
    # Compare within the supplier. Similar names across independent companies need human investigation.
    candidates = db.query(Product).filter(Product.company_id == product.company_id, Product.id != product.id,
                                          Product.hs_code == product.hs_code,
                                          Product.origin_country == product.origin_country).all()
    if any(_normalized_name(p.title) == _normalized_name(product.title) for p in candidates):
        add_quality_review(db, product.organization_id, "product", product.id, "Possible duplicate listing with the same title, HS code and origin.")
        return True
    return False


def flag_company_duplicate(db: Session, company: Company) -> None:
    try:
        code = normalize_country(company.country)
    except ValueError:
        code = company.country
    names = {company.country.lower(), code.lower(), COUNTRIES.get(code, code).lower()}
    # Pending profiles are private. Compare only the fields needed for an internal
    # review flag, then restore the caller's RLS context before writing the case.
    ctx = dict(db.info.get("rls_ctx", {}))
    try:
        set_rls_context(db, bypass=True)
        candidates = db.query(Company.legal_name).filter(
            Company.id != company.id, func.lower(Company.country).in_(names)
        ).all()
    finally:
        set_rls_context(db, user_id=ctx.get("uid"), org_id=ctx.get("oid"),
                        role=ctx.get("role", "anonymous"), bypass=ctx.get("bypass") == "true")
    if any(_normalized_name(c.legal_name) == _normalized_name(company.legal_name) for c in candidates):
        add_quality_review(db, company.organization_id, "company", company.id, "Possible duplicate legal name in the same country.")
