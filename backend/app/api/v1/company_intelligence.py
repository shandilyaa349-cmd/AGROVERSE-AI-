"""Autonomous Company Intelligence Engine API router (/api/v1/company-intelligence)."""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import RFQ, Company
from app.models.company_intel import IntelCompany, IntelDemandSignal, IntelEvidence, IntelProviderRun
from app.models.outreach import OutreachProspect
from app.schemas.company_intelligence import (
    CompanyCandidateIn,
    DiscoverRequest,
    DiscoverResponse,
    EntityMatchRequest,
    EntityMatchResponse,
    LeadScoreRequest,
    ProvidersOverviewOut,
    PublicContactRequest,
    ResearchJobCreateRequest,
    VerifyCompanyRequest,
    VerifyCompanyResponse,
)
from app.security.sanitization import sanitize_csv_cell
from app.services.company_intel.adapters import detect_optional_extractors
from app.services.company_intel.agents import (
    _is_signal_expired,
    default_trade_period,
    run_autonomous_pipeline,
)
from app.services.company_intel.base import (
    CompanyCandidate,
    EvidenceRef,
    intel_cache_get,
    intel_cache_set,
)
from app.services.company_intel.entity_matching import deduplicate_and_match
from app.services.company_intel.matching import ACQUISITION_CHANNELS, match_supply_to_buyers
from app.services.company_intel.registry import get_intel_provider_registry
from app.services.company_intel.research_queue import get_research_queue
from app.services.company_intel.scoring import build_export_compliance_checklist, score_lead
from app.services.company_intel.store import (
    get_stored_company,
    list_stored_companies,
    record_provider_runs,
    upsert_candidates,
)
from app.services.company_intel.verification import (
    evaluate_verification_dimensions,
    validate_email_address,
)

router = APIRouter(prefix="/company-intelligence", tags=["company-intelligence"])


def _in_to_candidate(item: CompanyCandidateIn) -> CompanyCandidate:
    return CompanyCandidate(
        name=item.name,
        country=item.country.upper() if item.country else None,
        jurisdiction=item.jurisdiction,
        registration_number=item.registration_number,
        lei=item.lei,
        cik=item.cik,
        iec=item.iec,
        gstin=item.gstin,
        apeda_rcmc=item.apeda_rcmc,
        website=item.website,
        address=item.address,
        entity_status=item.entity_status,
        role_hint=item.role_hint,
        source_type=item.source_type,
        verification_state=item.verification_state,
        public_emails=list(item.public_emails),
        public_phones=list(item.public_phones),
        commodities=list(item.commodities),
        identifiers=dict(item.identifiers),
        evidence=[EvidenceRef(**ev.model_dump()) for ev in item.evidence],
    )


@router.get("/providers/status", response_model=ProvidersOverviewOut)
def get_providers_status(auth: AuthContext = Depends(get_current_auth)) -> dict[str, Any]:
    """List runtime readiness of every external provider adapter and discovered public APIs."""
    _ = auth
    cached = intel_cache_get("company_intel:providers_status:v1")
    if cached is not None:
        return cached
    registry = get_intel_provider_registry()
    payload = {
        "providers": [s.to_dict() for s in registry.list_statuses()],
        "discovered_public_apis": registry.discover_public_apis(),
    }
    intel_cache_set("company_intel:providers_status:v1", payload, ttl_seconds=30)
    return payload


@router.post("/discover", response_model=DiscoverResponse)
def discover_companies(
    payload: DiscoverRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Search global company registries with automatic provider fallback, deduplication, and persistence."""
    _ = auth
    registry = get_intel_provider_registry()
    results = registry.search_with_fallback(
        payload.query,
        country=payload.country,
        limit=payload.limit,
        provider_ids=payload.provider_ids,
    )
    all_candidates = [c for r in results for c in r.candidates]
    merged, match_log = deduplicate_and_match(all_candidates)
    if payload.persist and merged:
        try:
            upsert_candidates(
                db,
                merged,
                industry=payload.industry,
                commodities=[payload.product] if payload.product else None,
                role_hint=payload.role_hint,
            )
            record_provider_runs(
                db,
                results,
                operation="discover",
                query_text=payload.query,
                org_id=str(auth.org_id),
            )
            persistence_status = "saved"
            persistence_error = None
        except Exception as exc:
            db.rollback()
            persistence_status = "failed"
            persistence_error = type(exc).__name__
    else:
        persistence_status = "skipped"
        persistence_error = None
    return {
        "query": payload.query,
        "candidates": [c.to_dict() for c in merged],
        "matches": match_log,
        "persistence_status": persistence_status,
        "persistence_error": persistence_error,
        "providers": [
            {
                "provider_id": r.provider_id,
                "status": r.status,
                "candidate_count": len(r.candidates),
                "message": r.message,
                "from_cache": r.from_cache,
                "http_status": r.http_status,
                "elapsed_ms": round(r.elapsed_ms, 2),
            }
            for r in results
        ],
    }


@router.get("/companies")
def list_persisted_companies(
    q: str | None = Query(default=None, max_length=160),
    country: str | None = Query(default=None, max_length=4),
    product: str | None = Query(default=None, max_length=120),
    industry: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default="all", pattern="^(all|company|buyer|supplier|importer|exporter)$"),
    verification_state: str | None = Query(default="all", pattern="^(all|verified|estimated|unverified|unavailable)$"),
    has_website: bool | None = Query(default=None),
    has_email: bool | None = Query(default=None),
    has_phone: bool | None = Query(default=None),
    min_confidence: float = Query(default=0.0, ge=0.0, le=100.0),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """List persistently stored, deduplicated company intelligence records with rich filters."""
    _ = auth
    items, total = list_stored_companies(
        db,
        q=q,
        country=country,
        product=product,
        industry=industry,
        role=role,
        verification_state=verification_state,
        has_website=has_website,
        has_email=has_email,
        has_phone=has_phone,
        min_confidence=min_confidence,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/companies/export")
def export_persisted_companies(
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
    q: str | None = Query(default=None, max_length=160),
    country: str | None = Query(default=None, max_length=4),
    product: str | None = Query(default=None, max_length=120),
    industry: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default="all", pattern="^(all|company|buyer|supplier|importer|exporter)$"),
    verification_state: str | None = Query(default="all", pattern="^(all|verified|estimated|unverified|unavailable)$"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> StreamingResponse:
    """Export stored company intelligence records as formula-safe CSV or Excel (.xlsx)."""
    _ = auth
    items, _ = list_stored_companies(
        db,
        q=q,
        country=country,
        product=product,
        industry=industry,
        role=role,
        verification_state=verification_state,
        limit=100,
    )
    headers = [
        "Name",
        "Country",
        "Role",
        "Industry",
        "Verification State",
        "Confidence",
        "LEI",
        "CIK",
        "Website",
        "Public Emails",
        "Public Phones",
        "Evidence URL",
    ]
    rows = [
        [
            it["name"],
            it["country"] or "",
            it["role_hint"] or "",
            it["industry"] or "",
            it["verification_state"],
            it["confidence_score"],
            it["lei"] or "",
            it["cik"] or "",
            it["website"] or "",
            "; ".join(it["public_emails"]),
            "; ".join(it["public_phones"]),
            it["evidence"][0]["url"] if it["evidence"] else "",
        ]
        for it in items
    ]
    if format == "xlsx":
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Company Intelligence"
        ws.append(headers)
        for r in rows:
            ws.append([sanitize_csv_cell(str(v)) for v in r])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="company_intelligence.xlsx"'},
        )
    sbuf = io.StringIO()
    writer = csv.writer(sbuf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([sanitize_csv_cell(str(v)) for v in r])
    return StreamingResponse(
        iter([sbuf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="company_intelligence.csv"'},
    )


@router.get("/companies/{company_id}")
def get_persisted_company(
    company_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Fetch a single persisted company intelligence profile with attached source evidence."""
    _ = auth
    item = get_stored_company(db, company_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company intelligence record not found.")
    return item


@router.post("/companies/{company_id}/save-to-crm", status_code=status.HTTP_201_CREATED)
def save_company_to_crm(
    company_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Idempotently create a safe draft OutreachProspect (DISCOVERED/EVIDENCE_CHECKED). Never sends emails."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    try:
        cid = uuid.UUID(company_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Company intelligence record not found.") from exc
    row = db.query(IntelCompany).filter(IntelCompany.id == cid).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Company intelligence record not found.")

    existing = (
        db.query(OutreachProspect)
        .filter(
            OutreachProspect.organization_id == auth.org_id,
            OutreachProspect.source_intel_company_id == row.id,
        )
        .first()
    )
    if existing is not None:
        return {
            "prospect_id": str(existing.id),
            "company_name": existing.company_name,
            "role": existing.role,
            "stage": existing.stage,
            "lifecycle_stage": existing.lifecycle_stage,
            "opt_in_verified": existing.opt_in_verified,
            "created": False,
            "note": "Existing draft CRM prospect returned (idempotent save). No email sent.",
        }

    domain = None
    if row.website:
        try:
            domain = urlsplit(row.website).hostname
        except ValueError:
            domain = None
    role_map = {"buyer": "buyer", "importer": "buyer", "supplier": "supplier", "exporter": "supplier"}
    prospect_role = role_map.get((row.role_hint or "").lower(), "unknown")
    first_email = (row.public_emails or [None])[0]
    first_ev = row.evidence[0] if row.evidence else None

    prospect = OutreachProspect(
        organization_id=auth.org_id,
        created_by_user_id=auth.user_id,
        source_intel_company_id=row.id,
        company_name=row.name[:220],
        domain=domain[:255] if domain else None,
        website=row.website[:500] if row.website else None,
        country=row.country,
        role=prospect_role,
        contact_email=first_email[:255] if first_email else None,
        normalized_email=first_email.lower()[:255] if first_email else None,
        contact_status="unknown",
        verification_source=first_ev.source_name[:120] if first_ev else "company_intelligence",
        verification_url=first_ev.url[:500] if first_ev else None,
        opt_in_verified=False,
        stage="researched" if first_ev else "new",
        lifecycle_stage="EVIDENCE_CHECKED" if first_ev else "DISCOVERED",
    )
    db.add(prospect)
    try:
        db.commit()
        db.refresh(prospect)
    except IntegrityError:
        db.rollback()
        existing_race = (
            db.query(OutreachProspect)
            .filter(
                OutreachProspect.organization_id == auth.org_id,
                OutreachProspect.source_intel_company_id == row.id,
            )
            .first()
        )
        if existing_race is None:
            raise
        return {
            "prospect_id": str(existing_race.id),
            "company_name": existing_race.company_name,
            "role": existing_race.role,
            "stage": existing_race.stage,
            "lifecycle_stage": existing_race.lifecycle_stage,
            "opt_in_verified": existing_race.opt_in_verified,
            "created": False,
            "note": "Existing draft CRM prospect returned (idempotent save). No email sent.",
        }
    return {
        "prospect_id": str(prospect.id),
        "company_name": prospect.company_name,
        "role": prospect.role,
        "stage": prospect.stage,
        "lifecycle_stage": prospect.lifecycle_stage,
        "opt_in_verified": prospect.opt_in_verified,
        "created": True,
        "note": "Created as draft CRM prospect. No email sent and autopilot remains disabled.",
    }


class EmailValidationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    check_dns: bool = True


@router.post("/contacts/validate-email")
def validate_contact_email(
    payload: EmailValidationRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Validate email syntax and DNS/MX records (never claims mailbox deliverability)."""
    _ = auth
    return validate_email_address(payload.email, check_dns=payload.check_dns)


class VerifyDimensionsRequest(BaseModel):
    candidate: CompanyCandidateIn
    target_products: list[str] = Field(default_factory=list)
    has_active_rfq_match: bool = False
    has_trade_evidence: bool = False


@router.post("/verify-dimensions")
def verify_company_dimensions(
    payload: VerifyDimensionsRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Evaluate 7 independent buyer/supplier verification dimensions."""
    _ = auth
    return evaluate_verification_dimensions(
        _in_to_candidate(payload.candidate),
        target_products=payload.target_products,
        has_active_rfq_match=payload.has_active_rfq_match,
        has_trade_evidence=payload.has_trade_evidence,
    )


class AutonomousPipelineRequest(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    product: str | None = Field(default=None, max_length=120)
    hs_code: str | None = Field(default=None, max_length=12)
    limit: int = Field(default=10, ge=1, le=25)
    enrich_websites: bool = False
    check_email_mx: bool = False
    use_ollama: bool = False
    provider_ids: list[str] | None = None


@router.post("/agents/run")
def run_eight_agent_pipeline(
    payload: AutonomousPipelineRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Execute the 8-agent autonomous discovery, verification, demand, trade, and scoring pipeline."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return run_autonomous_pipeline(
        query=payload.query,
        country=payload.country,
        product=payload.product,
        hs_code=payload.hs_code,
        limit=payload.limit,
        enrich_websites=payload.enrich_websites,
        check_email_mx=payload.check_email_mx,
        use_ollama=payload.use_ollama,
        provider_ids=payload.provider_ids,
        db=db,
        org_id=str(auth.org_id),
    )


@router.get("/trade/macro")
def get_macro_trade_indicators(
    country_code: str = Query(default="IND", min_length=2, max_length=4),
    indicator: str = Query(default="TM.VAL.FOOD.ZS.UN", max_length=40),
    per_page: int = Query(default=5, ge=1, le=20),
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Retrieve live World Bank food/agricultural macro trade indicators (keyless)."""
    _ = auth
    provider = get_intel_provider_registry().get("world_bank")
    if provider is None or not hasattr(provider, "get_macro_indicator"):
        raise HTTPException(status_code=503, detail="World Bank provider not registered.")
    result = provider.get_macro_indicator(country_code=country_code, indicator=indicator, per_page=per_page)
    return result.to_dict()


@router.get("/provider-runs")
def list_provider_runs(
    limit: int = Query(default=30, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Inspect recent external provider audit records scoped strictly to caller's organization."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(IntelProviderRun)
        .filter(IntelProviderRun.org_id == str(auth.org_id))
        .order_by(IntelProviderRun.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "count": len(rows),
        "runs": [
            {
                "id": str(r.id),
                "provider_id": r.provider_id,
                "operation": r.operation,
                "query_text": r.query_text,
                "status": r.status,
                "http_status": r.http_status,
                "candidate_count": r.candidate_count,
                "elapsed_ms": round(float(r.elapsed_ms or 0.0), 2),
                "from_cache": r.from_cache,
                "message": r.message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/extractors/status")
def get_extractors_status(auth: AuthContext = Depends(get_current_auth)) -> dict[str, Any]:
    """Report which public website extraction backends are installed in this runtime."""
    _ = auth
    return {"extractors": detect_optional_extractors()}


@router.post("/verify", response_model=VerifyCompanyResponse)
def verify_company(
    payload: VerifyCompanyRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Cross-verify a company against authorized registries (verified / unverified / unavailable)."""
    _ = auth
    if not payload.name and not payload.identifier:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide either 'name' or 'identifier'.",
        )
    registry = get_intel_provider_registry()
    results = registry.verify_with_fallback(
        name=payload.name,
        identifier=payload.identifier,
        identifier_type=payload.identifier_type,
        country=payload.country,
        provider_ids=payload.provider_ids,
    )
    all_candidates = [c for r in results for c in r.candidates]
    merged, _ = deduplicate_and_match(all_candidates)
    all_evidence = [e.to_dict() for r in results for e in r.evidence]
    for c in merged:
        for e in c.evidence:
            d = e.to_dict()
            if d not in all_evidence:
                all_evidence.append(d)

    if any(r.status == "verified" for r in results):
        overall = "verified"
    elif any(r.status == "estimated" for r in results):
        overall = "estimated"
    elif any(r.status == "unverified" for r in results):
        overall = "unverified"
    else:
        overall = "unavailable"

    return {
        "overall_status": overall,
        "candidates": [c.to_dict() for c in merged],
        "evidence": all_evidence,
        "providers": [
            {
                "provider_id": r.provider_id,
                "status": r.status,
                "candidate_count": len(r.candidates),
                "message": r.message,
                "from_cache": r.from_cache,
                "http_status": r.http_status,
                "elapsed_ms": round(r.elapsed_ms, 2),
            }
            for r in results
        ],
    }


@router.post("/entities/match", response_model=EntityMatchResponse)
def match_entities(
    payload: EntityMatchRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Deduplicate and match raw company candidates into canonical entities with confidence scores."""
    _ = auth
    internal = [_in_to_candidate(c) for c in payload.candidates]
    merged, match_log = deduplicate_and_match(
        internal,
        similarity_threshold=payload.similarity_threshold,
        max_age_days=payload.max_age_days,
    )
    return {
        "input_count": len(internal),
        "deduplicated_count": len(merged),
        "entities": [c.to_dict() for c in merged],
        "matches": match_log,
    }


@router.get("/buyers-suppliers")
def discover_buyers_and_suppliers(
    q: str = Query(min_length=2, max_length=160),
    role: str = Query(default="all", pattern="^(all|buyer|supplier|importer|exporter)$"),
    country: str | None = Query(default=None, min_length=2, max_length=2),
    include_external: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=25),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Unified buyer/supplier/importer/exporter discovery separating internal DB vs external sources."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    pattern = f"%{q.strip()}%"
    query = db.query(Company).filter(Company.legal_name.ilike(pattern))
    if country:
        query = query.filter(Company.country == country.strip().upper())
    internal_rows = query.limit(limit).all()

    internal_candidates: list[dict[str, Any]] = []
    for comp in internal_rows:
        internal_candidates.append(
            {
                "id": str(comp.id),
                "name": comp.legal_name,
                "country": getattr(comp, "country", None),
                "source_type": "internal",
                "role_hint": role,
                "verification_state": "verified" if getattr(comp, "is_verified", False) else "unverified",
                "iec": getattr(comp, "iec_number", None),
                "gstin": getattr(comp, "gstin_number", None),
                "apeda_rcmc": getattr(comp, "apeda_rcmc_number", None),
            }
        )

    external_candidates: list[dict[str, Any]] = []
    provider_runs: list[dict[str, Any]] = []
    if include_external:
        registry = get_intel_provider_registry()
        results = registry.search_with_fallback(q.strip(), country=country, limit=limit)
        merged, _ = deduplicate_and_match([c for r in results for c in r.candidates])
        external_candidates = [c.to_dict() for c in merged]
        provider_runs = [
            {
                "provider_id": r.provider_id,
                "status": r.status,
                "candidate_count": len(r.candidates),
                "message": r.message,
                "from_cache": r.from_cache,
            }
            for r in results
        ]

    return {
        "query": q,
        "role_filter": role,
        "internal": internal_candidates,
        "external": external_candidates,
        "providers": provider_runs,
    }


@router.post("/contacts/discover")
def discover_public_contacts(
    payload: PublicContactRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Extract only publicly published business contact metadata (SSRF + robots.txt guarded)."""
    _ = auth
    provider = get_intel_provider_registry().get("public_website")
    if provider is None:
        raise HTTPException(status_code=503, detail="Public website provider not registered.")
    result = provider.discover_public_contacts(website_url=payload.website_url)
    return result.to_dict()


@router.post("/score")
def score_company_lead(
    payload: LeadScoreRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Score an agricultural B2B company lead transparently across 5 deterministic factors."""
    _ = auth
    candidate = _in_to_candidate(payload.candidate)
    return score_lead(
        candidate,
        target_commodities=payload.target_commodities,
        target_countries=payload.target_countries,
    )


@router.get("/compliance/checklist")
def get_compliance_checklist(
    origin: str = Query(min_length=2, max_length=3),
    destination: str = Query(min_length=2, max_length=3),
    hs_code: str = Query(default="", max_length=12),
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Return an export compliance checklist for an agricultural origin/destination/HS corridor."""
    _ = auth
    return build_export_compliance_checklist(
        origin_country=origin,
        destination_country=destination,
        hs_code=hs_code,
    )


@router.get("/trade/summary")
def get_trade_summary(
    hs_code: str = Query(min_length=2, max_length=10),
    reporter: str = Query(default="IN", min_length=2, max_length=3),
    partner: str = Query(default="US", min_length=2, max_length=3),
    period: str | None = Query(default=None, min_length=4, max_length=6),
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Retrieve UN Comtrade trade flow summary with explicit preview/subscription provenance."""
    _ = auth
    provider = get_intel_provider_registry().get("un_comtrade")
    if provider is None:
        raise HTTPException(status_code=503, detail="UN Comtrade provider not registered.")
    resolved_period = period or default_trade_period()
    result = provider.get_trade_stats(
        hs_code=hs_code,
        reporter=reporter,
        partner=partner,
        period=resolved_period,
    )
    return result.to_dict()


@router.get("/rfqs/intelligence")
def get_rfq_intelligence(
    limit: int = Query(default=10, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Surface tenant-visible RFQs enriched with compliance checklist pointers."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = db.query(RFQ).filter(RFQ.buyer_org_id == auth.org_id).limit(limit).all()
    items = [
        {
            "rfq_id": str(r.id),
            "title": getattr(r, "title", None),
            "status": getattr(r, "status", None),
            "origin_country": getattr(r, "origin_country_preference", None),
            "destination_country": getattr(r, "destination_country", None),
            "hs_code": getattr(r, "hs_code", None),
            "unit": getattr(r, "unit", None),
            "quantity": str(getattr(r, "quantity", "")) or None,
        }
        for r in rows
    ]
    return {"count": len(items), "items": items}


@router.post("/research/jobs", status_code=status.HTTP_202_ACCEPTED)
def create_research_job(
    payload: ResearchJobCreateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Queue a durable tenant-isolated autonomous company research job (optional local Ollama summary)."""
    job = get_research_queue().enqueue(
        org_id=str(auth.org_id),
        user_id=str(auth.user_id),
        query=payload.query,
        country=payload.country,
        commodities=payload.commodities,
        provider_ids=payload.provider_ids,
        use_ollama_summary=payload.use_ollama_summary,
        run_sync=payload.run_sync,
        db=db,
    )
    return job.to_dict()


@router.get("/research/jobs")
def list_research_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """List research jobs strictly scoped to the caller's organization."""
    jobs = get_research_queue().list_for_org(str(auth.org_id), limit=limit, db=db)
    return {"count": len(jobs), "jobs": [j.to_dict() for j in jobs]}


@router.get("/research/jobs/{job_id}")
def get_research_job(
    job_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Get a single research job (404 if missing or owned by another tenant)."""
    job = get_research_queue().get_for_org(job_id, str(auth.org_id), db=db)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found.")
    return job.to_dict()


@router.post("/research/jobs/{job_id}/cancel")
def cancel_research_job(
    job_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Request cooperative cancellation of a tenant-owned research job."""
    job = get_research_queue().cancel_for_org(job_id, str(auth.org_id), db=db)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found.")
    return job.to_dict()


@router.post("/research/jobs/{job_id}/retry")
def retry_research_job(
    job_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Re-queue a failed, partial, or cancelled tenant-owned research job."""
    job = get_research_queue().retry_for_org(job_id, str(auth.org_id), db=db)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research job not found.")
    return job.to_dict()


class SupplyDemandMatchRequest(BaseModel):
    product: str = Field(min_length=2, max_length=120)
    hs_code: str = Field(default="", max_length=12)
    destination_country: str = Field(default="", max_length=4)
    quantity_mt: float | None = Field(default=None, gt=0)
    quality_grade: str = Field(default="", max_length=80)
    certifications: list[str] = Field(default_factory=list)
    packaging: str = Field(default="", max_length=120)
    target_price_usd_mt: float | None = Field(default=None, gt=0)
    limit: int = Field(default=20, ge=1, le=50)


@router.post("/match-supply-demand")
def match_farmer_to_buyers(
    payload: SupplyDemandMatchRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Explainable farmer/supplier-to-buyer matching against persisted intelligence records."""
    _ = auth
    q = db.query(IntelCompany)
    if payload.destination_country.strip():
        q = q.filter(IntelCompany.country == payload.destination_country.strip().upper())
    candidates = q.limit(300).all()
    matches = match_supply_to_buyers(
        candidates,
        product=payload.product,
        hs_code=payload.hs_code,
        destination_country=payload.destination_country,
        quantity_mt=payload.quantity_mt,
        quality_grade=payload.quality_grade,
        certifications=payload.certifications,
        packaging=payload.packaging,
        target_price_usd_mt=payload.target_price_usd_mt,
        limit=payload.limit,
    )
    return {"product": payload.product, "count": len(matches), "matches": matches}


@router.get("/acquisition/channels")
def list_acquisition_channels(auth: AuthContext = Depends(get_current_auth)) -> dict[str, Any]:
    """Return the 10 Alibaba-inspired free-first customer acquisition channels."""
    _ = auth
    return {"count": len(ACQUISITION_CHANNELS), "channels": ACQUISITION_CHANNELS}


@router.get("/stats/overview")
def get_intel_stats_overview(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Return live PostgreSQL database metrics via SQL aggregates + 60s TTL cache."""
    _ = auth
    from sqlalchemy import String, cast, func

    cached = intel_cache_get("company_intel:stats_overview:v1")
    if cached is not None:
        return cached

    total_companies = int(db.query(func.count(IntelCompany.id)).scalar() or 0)
    total_ev = int(db.query(func.count(IntelEvidence.id)).scalar() or 0)
    with_website = int(db.query(func.count(IntelCompany.id)).filter(IntelCompany.website.isnot(None)).scalar() or 0)
    with_emails = int(
        db.query(func.count(IntelCompany.id)).filter(cast(IntelCompany.public_emails, String) != "[]").scalar() or 0
    )
    verified_legal = int(
        db.query(func.count(IntelCompany.id))
        .filter(
            IntelCompany.verification_state == "verified",
            (IntelCompany.lei.isnot(None) | IntelCompany.cik.isnot(None) | IntelCompany.iec.isnot(None) | IntelCompany.gstin.isnot(None)),
        )
        .scalar()
        or 0
    )
    by_country_rows = (
        db.query(IntelCompany.country, func.count(IntelCompany.id))
        .group_by(IntelCompany.country)
        .order_by(func.count(IntelCompany.id).desc())
        .limit(12)
        .all()
    )
    by_role_rows = (
        db.query(IntelCompany.role_hint, func.count(IntelCompany.id))
        .group_by(IntelCompany.role_hint)
        .all()
    )
    by_state_rows = (
        db.query(IntelCompany.verification_state, func.count(IntelCompany.id))
        .group_by(IntelCompany.verification_state)
        .all()
    )
    payload = {
        "total_companies": total_companies,
        "verified_legal": verified_legal,
        "with_website": with_website,
        "with_emails": with_emails,
        "total_evidence": total_ev,
        "by_country": {str(k or "UNKNOWN"): int(v) for k, v in by_country_rows},
        "by_role": {str(k or "company"): int(v) for k, v in by_role_rows},
        "by_verification_state": {str(k or "unverified"): int(v) for k, v in by_state_rows},
    }
    intel_cache_set("company_intel:stats_overview:v1", payload, ttl_seconds=60)
    return payload


class PhoneValidationRequest(BaseModel):
    phone: str = Field(min_length=4, max_length=40)


@router.post("/contacts/validate-phone")
def validate_contact_phone(
    payload: PhoneValidationRequest,
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, Any]:
    """Deterministic international phone format validation (E.164-style). Never confirms live line."""
    _ = auth
    import re as _re

    raw = payload.phone.strip()
    digits = _re.sub(r"\D", "", raw)
    has_plus = raw.startswith("+")
    valid = 7 <= len(digits) <= 15
    normalized = f"+{digits}" if (valid and has_plus) else (digits if valid else None)
    return {
        "input": raw,
        "valid_format": valid,
        "normalized": normalized,
        "digit_count": len(digits),
        "has_country_prefix": has_plus,
        "live_line_confirmed": False,
        "note": "Format check only. Does NOT confirm line activity or ownership.",
    }


@router.get("/demand")
def list_live_demand_signals(
    product: str | None = Query(default=None, max_length=120),
    destination_country: str | None = Query(default=None, max_length=8),
    active_only: bool = Query(default=True),
    limit: int = Query(default=30, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """List verified/public and caller-tenant active purchasing demand signals (separate from trade stats)."""
    from sqlalchemy import and_, or_

    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    scope_filter = or_(
        IntelDemandSignal.visibility == "public",
        and_(
            IntelDemandSignal.visibility == "private",
            IntelDemandSignal.org_id == str(auth.org_id),
        ),
    )
    q = db.query(IntelDemandSignal).filter(scope_filter)
    if active_only:
        q = q.filter(IntelDemandSignal.verification_state != "unavailable")
    if product and product.strip():
        q = q.filter(IntelDemandSignal.product.ilike(f"%{product.strip()}%"))
    if destination_country and destination_country.strip():
        q = q.filter(IntelDemandSignal.destination_country == destination_country.strip().upper())
    rows = q.order_by(IntelDemandSignal.retrieved_at.desc()).limit(limit * 2 if active_only else limit).all()
    if active_only:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        rows = [r for r in rows if not _is_signal_expired(r.deadline, r.expires_at, now)][:limit]
    return {
        "count": len(rows),
        "signals": [
            {
                "id": str(r.id),
                "visibility": r.visibility,
                "source_type": r.source_type,
                "source_name": r.source_name,
                "buyer_name": r.buyer_name,
                "title": r.title,
                "product": r.product,
                "hs_code": r.hs_code,
                "quantity_text": r.quantity_text,
                "destination_country": r.destination_country,
                "deadline": r.deadline,
                "source_url": r.source_url,
                "verification_state": r.verification_state,
                "retrieved_at": r.retrieved_at.isoformat() if r.retrieved_at else None,
            }
            for r in rows
        ],
    }


@router.post("/demand/refresh")
def refresh_live_demand_signals(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Refresh active purchasing demand from caller-tenant open RFQs and public procurement notices."""
    from datetime import UTC, datetime

    from sqlalchemy import and_, or_

    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    added = 0
    now = datetime.now(UTC)

    # 1. Sync strictly caller-tenant open, non-demo RFQs as PRIVATE tenant-scoped demand signals.
    open_rfqs = (
        db.query(RFQ)
        .filter(
            RFQ.buyer_org_id == auth.org_id,
            RFQ.status == "open",
            RFQ.is_demo.is_(False),
        )
        .limit(50)
        .all()
    )
    for rfq in open_rfqs:
        url = f"/rfqs/{rfq.id}"
        exists = (
            db.query(IntelDemandSignal)
            .filter(
                IntelDemandSignal.source_url == url,
                IntelDemandSignal.org_id == str(auth.org_id),
            )
            .first()
        )
        if exists:
            continue
        qty = getattr(rfq, "quantity", None)
        unit = getattr(rfq, "unit", None)
        quantity_text = f"{qty} {unit}".strip() if qty is not None else None
        delivery_date = getattr(rfq, "delivery_date", None)
        product_label = getattr(rfq, "category_slug", None) or getattr(rfq, "title", None)
        db.add(
            IntelDemandSignal(
                org_id=str(auth.org_id),
                visibility="private",
                source_type="internal_rfq",
                source_name="AGROVERSE Internal RFQ",
                buyer_name=None,
                title=str(getattr(rfq, "title", None) or f"RFQ {rfq.id}")[:300],
                product=str(product_label or "")[:120] or None,
                hs_code=str(getattr(rfq, "hs_code", None) or "")[:16] or None,
                quantity_text=quantity_text[:120] if quantity_text else None,
                destination_country=str(getattr(rfq, "destination_country", None) or "")[:8].upper() or None,
                deadline=delivery_date.isoformat() if delivery_date is not None else None,
                source_url=url,
                verification_state="verified",
                retrieved_at=now,
            )
        )
        added += 1

    # Commit caller-tenant private internal RFQ sync under non-bypass RLS first.
    db.commit()

    # 2. Pull live UK Contracts Finder OCDS & EU TED v3 notices + UNGM preview (public reference scope).
    # Writing visibility='public' rows requires bypass_rls so ordinary tenants cannot mutate public notices.
    from app.core.database import SessionLocal

    uk_status: dict[str, Any] = {"status": "skipped"}
    ted_status: dict[str, Any] = {"status": "skipped"}
    ungm_status = "skipped"
    pub_db = SessionLocal()
    try:
        set_rls_context(pub_db, user_id="", org_id="", role="system", bypass=True)
        public_notices: list[dict[str, Any]] = []
        try:
            from app.services.company_intel.procurement_providers import fetch_uk_contracts_finder

            uk_notices, uk_meta = fetch_uk_contracts_finder(limit_per_keyword=5)
            uk_status = {"status": "ok" if uk_notices else "empty", **uk_meta}
            public_notices.extend(uk_notices)
        except Exception as exc:
            uk_status = {"status": "unavailable", "error": type(exc).__name__}

        try:
            from app.services.company_intel.procurement_providers import fetch_eu_ted_notices

            ted_notices, ted_meta = fetch_eu_ted_notices(limit=10)
            ted_status = {"status": "ok" if ted_notices else "empty", **ted_meta}
            public_notices.extend(ted_notices)
        except Exception as exc:
            ted_status = {"status": "unavailable", "error": type(exc).__name__}

        for n in public_notices:
            if (
                pub_db.query(IntelDemandSignal)
                .filter(
                    IntelDemandSignal.source_url == n["source_url"],
                    IntelDemandSignal.visibility == "public",
                )
                .first()
            ):
                continue
            pub_db.add(
                IntelDemandSignal(
                    org_id=None,
                    visibility="public",
                    source_type="public_procurement",
                    source_name=n["source_name"],
                    buyer_name=n["buyer_name"],
                    title=n["title"],
                    product=n.get("product"),
                    destination_country=n.get("destination_country"),
                    deadline=n.get("deadline"),
                    source_url=n["source_url"],
                    verification_state=n["verification_state"],
                    retrieved_at=now,
                )
            )
            added += 1

        try:
            from app.services.public_market_discovery import public_market_preview

            preview = public_market_preview()
            ungm_status = str(preview.get("status") or "ok")
            for notice in preview.get("notices") or []:
                url = str(notice.get("source_url") or "")[:600]
                if not url:
                    continue
                if (
                    pub_db.query(IntelDemandSignal)
                    .filter(
                        IntelDemandSignal.source_url == url,
                        IntelDemandSignal.visibility == "public",
                    )
                    .first()
                ):
                    continue
                pub_db.add(
                    IntelDemandSignal(
                        org_id=None,
                        visibility="public",
                        source_type="public_procurement",
                        source_name=str(notice.get("source") or "UNGM")[:160],
                        buyer_name=str(notice.get("source") or "UNGM")[:240],
                        title=str(notice.get("title") or "Public Procurement Notice")[:300],
                        product=None,
                        hs_code=None,
                        quantity_text=None,
                        destination_country=None,
                        deadline=str(notice.get("deadline") or "")[:64] or None,
                        source_url=url,
                        verification_state="verified",
                        retrieved_at=now,
                    )
                )
                added += 1
        except Exception as exc:
            ungm_status = f"unavailable:{type(exc).__name__}"

        pub_db.commit()
    finally:
        pub_db.close()

    total = (
        db.query(IntelDemandSignal)
        .filter(
            or_(
                IntelDemandSignal.visibility == "public",
                and_(
                    IntelDemandSignal.visibility == "private",
                    IntelDemandSignal.org_id == str(auth.org_id),
                ),
            )
        )
        .count()
    )
    return {
        "added": added,
        "total_demand_signals": total,
        "uk_status": uk_status,
        "ted_status": ted_status,
        "ungm_status": ungm_status,
    }
