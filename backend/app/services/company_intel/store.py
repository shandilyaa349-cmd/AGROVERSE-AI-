"""PostgreSQL persistence layer for company intelligence records, evidence, and provider runs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session

from app.models.company_intel import IntelCompany, IntelEvidence, IntelProviderRun

from .base import CompanyCandidate, ProviderQueryResult
from .entity_matching import normalize_company_name

_STATE_RANK = {"verified": 3, "estimated": 2, "unverified": 1, "unavailable": 0}


def _parse_iso(value: str | None) -> datetime:
    if not value:
        return datetime.now(UTC)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def _find_existing(db: Session, cand: CompanyCandidate, norm_name: str) -> IntelCompany | None:
    for field in ("lei", "cik", "iec", "gstin", "apeda_rcmc"):
        val = (getattr(cand, field, None) or "").strip()
        if val:
            found = db.query(IntelCompany).filter(getattr(IntelCompany, field) == val).first()
            if found is not None:
                return found
    q = db.query(IntelCompany).filter(IntelCompany.normalized_name == norm_name)
    if cand.country:
        q = q.filter(IntelCompany.country == cand.country.upper())
    else:
        # Never merge across unknown/different countries on name alone.
        q = q.filter(IntelCompany.country.is_(None))
    return q.first()


def _merge_list(existing: list[str] | None, incoming: list[str] | None) -> list[str]:
    out = list(existing or [])
    seen = {str(x).lower() for x in out}
    for item in incoming or []:
        s = str(item).strip()
        if s and s.lower() not in seen:
            out.append(s)
            seen.add(s.lower())
    return out


def upsert_candidates(
    db: Session,
    candidates: list[CompanyCandidate],
    *,
    industry: str | None = None,
    commodities: list[str] | None = None,
    role_hint: str | None = None,
) -> list[IntelCompany]:
    """Deduplicate and persist real sourced company candidates and their evidence."""
    saved: list[IntelCompany] = []
    now = datetime.now(UTC)
    for cand in candidates:
        name = (cand.name or "").strip()
        if not name:
            continue
        norm = normalize_company_name(name)
        row = _find_existing(db, cand, norm)
        # Never mutate verified company facts with caller-supplied query hints.
        # Only persist commodities actually present on the sourced candidate.
        _ = commodities
        evidence_commodities = _merge_list([], cand.commodities)
        if row is None:
            row = IntelCompany(
                name=name[:240],
                normalized_name=norm[:240],
                country=cand.country.upper()[:4] if cand.country else None,
                jurisdiction=cand.jurisdiction[:32] if cand.jurisdiction else None,
                role_hint=(cand.role_hint or role_hint or "company")[:32],
                industry=industry[:120] if industry else None,
                source_type=cand.source_type or "external",
                registration_number=cand.registration_number[:80] if cand.registration_number else None,
                lei=cand.lei[:24] if cand.lei else None,
                cik=cand.cik[:16] if cand.cik else None,
                iec=cand.iec[:24] if cand.iec else None,
                gstin=cand.gstin[:24] if cand.gstin else None,
                apeda_rcmc=cand.apeda_rcmc[:48] if cand.apeda_rcmc else None,
                website=cand.website[:500] if cand.website else None,
                address=cand.address,
                entity_status=cand.entity_status[:64] if cand.entity_status else None,
                verification_state=cand.verification_state,
                confidence_score=float(cand.confidence_score or 0.0),
                public_emails=_merge_list([], cand.public_emails),
                public_phones=_merge_list([], cand.public_phones),
                commodities=evidence_commodities,
                identifiers=dict(cand.identifiers or {}),
                raw_summary=dict(cand.raw_summary or {}),
                last_verified_at=now if cand.verification_state == "verified" else None,
            )
            db.add(row)
            db.flush()
        else:
            if _STATE_RANK.get(cand.verification_state, 0) > _STATE_RANK.get(row.verification_state, 0):
                row.verification_state = cand.verification_state
            if cand.verification_state == "verified":
                row.last_verified_at = now
            row.confidence_score = max(float(row.confidence_score or 0.0), float(cand.confidence_score or 0.0))
            for f in ("country", "jurisdiction", "registration_number", "lei", "cik", "iec", "gstin", "apeda_rcmc", "website", "address", "entity_status"):
                if not getattr(row, f) and getattr(cand, f):
                    setattr(row, f, getattr(cand, f))
            if industry and not row.industry:
                row.industry = industry[:120]
            if role_hint and (not row.role_hint or row.role_hint == "company"):
                row.role_hint = role_hint[:32]
            row.public_emails = _merge_list(row.public_emails, cand.public_emails)
            row.public_phones = _merge_list(row.public_phones, cand.public_phones)
            row.commodities = _merge_list(row.commodities, evidence_commodities)
            ids = dict(row.identifiers or {})
            for k, v in (cand.identifiers or {}).items():
                if k not in ids and v:
                    ids[k] = v
            row.identifiers = ids

        existing_ev = {(e.source_id, e.url) for e in row.evidence}
        for ev in cand.evidence:
            key = (ev.source_id, ev.url[:600])
            if key not in existing_ev:
                db.add(
                    IntelEvidence(
                        company_id=row.id,
                        source_id=ev.source_id[:48],
                        source_name=ev.source_name[:160],
                        url=ev.url[:600],
                        license_note=ev.license_note[:300],
                        snippet=ev.snippet,
                        state=ev.state,
                        retrieved_at=_parse_iso(ev.retrieved_at),
                    )
                )
                existing_ev.add(key)
        saved.append(row)
    db.commit()
    for row in saved:
        db.refresh(row)
    return saved


def record_provider_runs(
    db: Session,
    results: list[ProviderQueryResult],
    *,
    operation: str,
    query_text: str,
    org_id: str | None = None,
) -> None:
    for r in results:
        db.add(
            IntelProviderRun(
                org_id=str(org_id)[:64] if org_id else None,
                provider_id=r.provider_id[:48],
                operation=operation[:32],
                query_text=(query_text or "")[:240],
                status=r.status,
                http_status=r.http_status,
                candidate_count=len(r.candidates),
                elapsed_ms=float(r.elapsed_ms or 0.0),
                from_cache=bool(r.from_cache),
                message=(r.message or "")[:1000],
            )
        )
    db.commit()


def serialize_intel_company(row: IntelCompany) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "country": row.country,
        "jurisdiction": row.jurisdiction,
        "role_hint": row.role_hint,
        "industry": row.industry,
        "source_type": row.source_type,
        "registration_number": row.registration_number,
        "lei": row.lei,
        "cik": row.cik,
        "iec": row.iec,
        "gstin": row.gstin,
        "apeda_rcmc": row.apeda_rcmc,
        "website": row.website,
        "address": row.address,
        "entity_status": row.entity_status,
        "verification_state": row.verification_state,
        "confidence_score": round(float(row.confidence_score or 0.0), 2),
        "public_emails": list(row.public_emails or []),
        "public_phones": list(row.public_phones or []),
        "commodities": list(row.commodities or []),
        "identifiers": dict(row.identifiers or {}),
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "evidence": [
            {
                "id": str(e.id),
                "source_id": e.source_id,
                "source_name": e.source_name,
                "url": e.url,
                "license_note": e.license_note,
                "snippet": e.snippet,
                "state": e.state,
                "retrieved_at": e.retrieved_at.isoformat() if e.retrieved_at else None,
            }
            for e in (row.evidence or [])
        ],
    }


def list_stored_companies(
    db: Session,
    *,
    q: str | None = None,
    country: str | None = None,
    product: str | None = None,
    industry: str | None = None,
    role: str | None = None,
    verification_state: str | None = None,
    has_website: bool | None = None,
    has_email: bool | None = None,
    has_phone: bool | None = None,
    min_confidence: float = 0.0,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    query = db.query(IntelCompany)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        query = query.filter(
            or_(
                IntelCompany.name.ilike(pat),
                IntelCompany.lei.ilike(pat),
                IntelCompany.cik.ilike(pat),
                IntelCompany.address.ilike(pat),
            )
        )
    if country and country.strip():
        query = query.filter(IntelCompany.country == country.strip().upper())
    if industry and industry.strip():
        query = query.filter(IntelCompany.industry.ilike(f"%{industry.strip()}%"))
    if role and role.strip() and role.strip().lower() != "all":
        query = query.filter(IntelCompany.role_hint == role.strip().lower())
    if verification_state and verification_state.strip() and verification_state.strip().lower() != "all":
        query = query.filter(IntelCompany.verification_state == verification_state.strip().lower())
    if min_confidence > 0:
        query = query.filter(IntelCompany.confidence_score >= min_confidence)
    if has_website is True:
        query = query.filter(IntelCompany.website.isnot(None))
    if has_email is True:
        query = query.filter(cast(IntelCompany.public_emails, String) != "[]")
    if has_phone is True:
        query = query.filter(cast(IntelCompany.public_phones, String) != "[]")

    page_limit = max(1, min(limit, 100))
    if product and product.strip():
        prod_low = product.strip().lower()
        rows = query.order_by(IntelCompany.confidence_score.desc(), IntelCompany.updated_at.desc()).all()
        rows = [
            r
            for r in rows
            if any(prod_low in str(c).lower() for c in (r.commodities or []))
            or prod_low in (r.name or "").lower()
            or any(prod_low in (e.snippet or "").lower() for e in (r.evidence or []))
        ]
        total = len(rows)
        sliced = rows[offset : offset + page_limit]
    else:
        total = int(query.with_entities(func.count(IntelCompany.id)).scalar() or 0)
        sliced = (
            query.order_by(IntelCompany.confidence_score.desc(), IntelCompany.updated_at.desc())
            .offset(offset)
            .limit(page_limit)
            .all()
        )
    return [serialize_intel_company(r) for r in sliced], total


def get_stored_company(db: Session, company_id: str) -> dict[str, Any] | None:
    try:
        cid = uuid.UUID(company_id)
    except ValueError:
        return None
    row = db.query(IntelCompany).filter(IntelCompany.id == cid).first()
    return serialize_intel_company(row) if row is not None else None
