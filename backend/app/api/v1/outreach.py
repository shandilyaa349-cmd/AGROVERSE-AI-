"""Agriculture Sales & Outreach workspace API.

The API is deliberately evidence-first: discovery only promotes public
AGROVERSE marketplace records, evidence is stored with its source, and a
message remains pending approval until a human reviews the exact content.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.categories import (
    NonAgriculturalCategoryError,
    normalize_category_slug,
    validate_agricultural_category,
)
from app.core.config import get_settings
from app.core.database import get_admin_session, set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import (
    Company,
    DiscoveredCompany,
    EvidenceObservation,
    Product,
    ResearchJob,
)
from app.models import (
    ContactObservation as AskContactObservation,
)
from app.models.outreach import (
    OutreachActivity,
    OutreachCampaign,
    OutreachEvidence,
    OutreachMessageDraft,
    OutreachProspect,
    OutreachReply,
)
from app.schemas.outreach import (
    CampaignCreate,
    CampaignOut,
    DiscoveryQuery,
    DraftApproval,
    DraftCreate,
    DraftEdit,
    DraftOut,
    EvidenceCreate,
    EvidenceOut,
    GmailConnectCredentialsBody,
    GmailConnectionStatusOut,
    GmailOAuthStartBody,
    ImportFromAskRequest,
    ImportFromAskResponse,
    OutreachOverviewOut,
    ProspectCreate,
    ProspectEmailVerification,
    ProspectOptInUpdate,
    ProspectOut,
    ProspectPageOut,
    ReplyCreate,
    ReplyOut,
)
from app.services.agent_approvals import (
    approved_draft_request,
    consume,
    content_hash,
    decide,
    draft_payload,
    propose,
)
from app.services.email import GmailDraftAdapter, LocalInboxEmailAdapter, get_email_adapter
from app.services.email_suppressions import is_email_suppressed, normalize_email
from app.services.gmail_oauth import (
    GmailOAuthError,
    build_gmail_oauth_authorize_url,
    consume_oauth_state_nonce,
    disconnect_gmail_credentials,
    exchange_gmail_oauth_code,
    get_gmail_connection_status,
    get_tenant_gmail_access_token,
    save_gmail_vault_credentials,
    verify_oauth_state,
)

router = APIRouter(prefix="/outreach", tags=["sales-outreach"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_category(category_slug: str | None, *, hs_code: str | None = None, title: str = "") -> None:
    if not category_slug:
        return
    try:
        validate_agricultural_category(category_slug, title=title, hs_code=hs_code)
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


def _get_prospect(db: Session, auth: AuthContext, prospect_id: uuid.UUID) -> OutreachProspect:
    row = (
        db.query(OutreachProspect)
        .filter(OutreachProspect.id == prospect_id, OutreachProspect.organization_id == auth.org_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outreach prospect not found")
    return row


def _get_campaign(db: Session, auth: AuthContext, campaign_id: uuid.UUID) -> OutreachCampaign:
    row = (
        db.query(OutreachCampaign)
        .filter(OutreachCampaign.id == campaign_id, OutreachCampaign.organization_id == auth.org_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outreach campaign not found")
    return row


def _log(db: Session, auth: AuthContext, event_type: str, *, prospect_id: uuid.UUID | None = None, **payload) -> None:
    db.add(
        OutreachActivity(
            organization_id=auth.org_id,
            actor_user_id=auth.user_id,
            prospect_id=prospect_id,
            event_type=event_type,
            payload=payload,
        )
    )


def _transition(
    db: Session,
    auth: AuthContext,
    entity: object,
    field: str,
    target: str,
    *,
    workflow: str,
    resource_type: str,
    metadata: dict | None = None,
) -> None:
    try:
        apply_state_transition(
            db,
            entity,
            field,
            target,
            workflow=workflow,
            actor_role=auth.role,
            resource_type=resource_type,
            resource_id=getattr(entity, "id"),
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            metadata=metadata,
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


def _domain(website: str | None) -> str | None:
    if not website:
        return None
    return (urlparse(website).hostname or "").lower() or None


@router.get("/overview", response_model=OutreachOverviewOut)
def overview(db: Session = Depends(get_rls_db), auth: AuthContext = Depends(get_current_auth)) -> OutreachOverviewOut:
    org_id = auth.org_id
    return OutreachOverviewOut(
        prospects=db.query(func.count(OutreachProspect.id)).filter(OutreachProspect.organization_id == org_id).scalar() or 0,
        verified_contacts=db.query(func.count(OutreachProspect.id)).filter(
            OutreachProspect.organization_id == org_id, OutreachProspect.contact_status == "verified"
        ).scalar() or 0,
        campaigns=db.query(func.count(OutreachCampaign.id)).filter(OutreachCampaign.organization_id == org_id).scalar() or 0,
        pending_approvals=db.query(func.count(OutreachMessageDraft.id)).filter(
            OutreachMessageDraft.organization_id == org_id,
            OutreachMessageDraft.status == "pending_approval",
        ).scalar() or 0,
        sent_messages=db.query(func.count(OutreachMessageDraft.id)).filter(
            OutreachMessageDraft.organization_id == org_id,
            OutreachMessageDraft.status == "sent",
        ).scalar() or 0,
        unread_replies=db.query(func.count(OutreachReply.id)).filter(
            OutreachReply.organization_id == org_id,
            OutreachReply.status == "unread",
        ).scalar() or 0,
        policy="Research is evidence-backed; every outbound email requires explicit human approval and a verified opt-in contact.",
    )


@router.post("/discover", response_model=list[ProspectOut])
def discover_marketplace(
    payload: DiscoveryQuery,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachProspect]:
    """Create CRM prospects only from approved public AGROVERSE listings."""

    _require_category(payload.category_slug, hs_code=payload.hs_code)
    if payload.source_job_id:
        source_job = db.query(ResearchJob).filter(
            ResearchJob.id == payload.source_job_id,
            ResearchJob.organization_id == auth.org_id,
        ).first()
        if source_job is None:
            raise HTTPException(status_code=404, detail="ASK research job not found for this organization")

    query = db.query(Company).outerjoin(Product, Product.company_id == Company.id).filter(
        Company.moderation_status == "approved"
    )
    if payload.country:
        query = query.filter(Company.country.ilike(payload.country.strip()))
    if payload.category_slug:
        canonical_category = normalize_category_slug(payload.category_slug, hs_code=payload.hs_code)
        query = query.filter(Product.category_slug == canonical_category)
    if payload.hs_code:
        query = query.filter(Product.hs_code.like(f"{payload.hs_code}%"))
    if payload.role and payload.role != "unknown":
        query = query.filter(Company.company_type.in_([payload.role, "both"]))

    if payload.q:
        raw_q = payload.q.strip()
        term = f"%{raw_q}%"
        phrase_query = query.filter(
            or_(
                Company.display_name.ilike(term),
                Company.description.ilike(term),
                Product.title.ilike(term),
                Product.description.ilike(term),
            )
        )
        companies = phrase_query.distinct().limit(payload.limit).all()
        if not companies:
            generic_words = {"industry", "industries", "company", "corp", "llc", "ltd", "pvt", "inc", "traders"}
            tokens = [
                tok
                for tok in re.split(r"[^a-zA-Z0-9]+", raw_q)
                if len(tok) >= 3 and tok.lower() not in generic_words
            ]
            if tokens:
                token_clauses = [
                    field.ilike(f"%{tok}%")
                    for tok in tokens[:5]
                    for field in (Company.display_name, Company.description, Product.title, Product.description)
                ]
                companies = query.filter(or_(*token_clauses)).distinct().limit(payload.limit).all()
    else:
        companies = query.distinct().limit(payload.limit).all()
    rows: list[OutreachProspect] = []
    for company in companies:
        row = (
            db.query(OutreachProspect)
            .filter(
                OutreachProspect.organization_id == auth.org_id,
                OutreachProspect.source_company_id == company.id,
            )
            .first()
        )
        role = payload.role or (company.company_type if company.company_type in {"buyer", "supplier"} else "unknown")
        if row is None:
            row = OutreachProspect(
                organization_id=auth.org_id,
                created_by_user_id=auth.user_id,
                source_company_id=company.id,
                source_job_id=payload.source_job_id,
                company_name=company.display_name,
                domain=_domain(company.website),
                website=company.website,
                country=company.country,
                role=role,
                category_slug=payload.category_slug,
                hs_code=payload.hs_code,
                contact_email=(company.public_contact_email if company.show_contact_publicly else None),
                normalized_email=(normalize_email(company.public_contact_email) if company.show_contact_publicly and company.public_contact_email else None),
                notes="Discovered from an approved AGROVERSE marketplace listing; contact data is not inferred.",
                last_researched_at=_now(),
            )
            db.add(row)
            db.flush()
            _log(db, auth, "prospect_discovered", prospect_id=row.id, source="agroverse_marketplace", company_id=str(company.id))
        else:
            row.last_researched_at = _now()
            if payload.source_job_id:
                row.source_job_id = payload.source_job_id
            if row.stage == "new":
                _transition(
                    db,
                    auth,
                    row,
                    "stage",
                    "researched",
                    workflow="outreach_prospect",
                    resource_type="outreach_prospect",
                    metadata={"trigger": "marketplace_discovery"},
                )
        rows.append(row)
    db.commit()
    return rows


def _prospect_query(
    db: Session,
    *,
    org_id: uuid.UUID,
    q: str | None = None,
    prospect_status: str | None = None,
    country: str | None = None,
    role: str | None = None,
):
    query = db.query(OutreachProspect).filter(OutreachProspect.organization_id == org_id)
    if prospect_status:
        query = query.filter(OutreachProspect.stage == prospect_status)
    if country:
        query = query.filter(OutreachProspect.country.ilike(country.strip()))
    if role and role != "all":
        query = query.filter(OutreachProspect.role == role)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                OutreachProspect.company_name.ilike(term),
                OutreachProspect.contact_email.ilike(term),
                OutreachProspect.domain.ilike(term),
            )
        )
    return query


@router.get("/prospects", response_model=list[ProspectOut])
def list_prospects(
    q: str | None = Query(default=None, max_length=160),
    prospect_status: str | None = Query(default=None, alias="status"),
    country: str | None = Query(default=None, max_length=80),
    role: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=5000),
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachProspect]:
    query = _prospect_query(
        db,
        org_id=auth.org_id,
        q=q,
        prospect_status=prospect_status,
        country=country,
        role=role,
    )
    return query.order_by(OutreachProspect.updated_at.desc()).offset(offset).limit(limit).all()


@router.get("/prospects/page", response_model=ProspectPageOut)
def list_prospects_paginated(
    q: str | None = Query(default=None, max_length=160),
    prospect_status: str | None = Query(default=None, alias="status"),
    country: str | None = Query(default=None, max_length=80),
    role: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=5000),
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> ProspectPageOut:
    query = _prospect_query(
        db,
        org_id=auth.org_id,
        q=q,
        prospect_status=prospect_status,
        country=country,
        role=role,
    )
    total = int(query.count() or 0)
    items = query.order_by(OutreachProspect.updated_at.desc()).offset(offset).limit(limit).all()
    return ProspectPageOut(items=items, total=total, limit=limit, offset=offset)


@router.post("/import-from-ask", response_model=ImportFromAskResponse)
def import_from_ask(
    payload: ImportFromAskRequest,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> ImportFromAskResponse:
    """Promote evidence-backed DiscoveredCompanies from ASK into OutreachProspect + OutreachEvidence."""
    job = (
        db.query(ResearchJob)
        .filter(ResearchJob.id == payload.job_id, ResearchJob.organization_id == auth.org_id,
                ResearchJob.requested_by_user_id == auth.user_id)
        .first()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="ASK research job not found for this organization")

    comp_query = db.query(DiscoveredCompany).filter(
        DiscoveredCompany.organization_id == auth.org_id,
        DiscoveredCompany.job_id == payload.job_id,
    )
    if payload.discovered_company_ids:
        comp_query = comp_query.filter(DiscoveredCompany.id.in_(payload.discovered_company_ids))
    companies = comp_query.limit(50).all()
    if not companies:
        raise HTTPException(status_code=404, detail="No discovered companies found for this ASK job")

    imported_prospects: list[OutreachProspect] = []
    imported_count = 0
    skipped_count = 0

    for comp in companies:
        contacts = (
            db.query(AskContactObservation)
            .filter(
                AskContactObservation.organization_id == auth.org_id,
                AskContactObservation.discovered_company_id == comp.id,
            )
            .all()
        )
        evidences = (
            db.query(EvidenceObservation)
            .filter(
                EvidenceObservation.organization_id == auth.org_id,
                EvidenceObservation.discovered_company_id == comp.id,
            )
            .all()
        )
        from app.trade_ai.ask.orchestrator import supported_business_contact
        eligible_emails = [c for c in contacts if c.contact_type == "email"
            and supported_business_contact(c, evidences, comp.legal_name)
            and not any(e.is_conflicting and e.field_name == "business_email"
                        and e.field_value == c.normalized_value for e in evidences)]
        eligible_emails.sort(key=lambda c: not c.is_published_official)
        raw_email = eligible_emails[0].normalized_value if eligible_emails else None
        norm_email = normalize_email(raw_email) if raw_email else None
        existing = None
        if norm_email:
            existing = (
                db.query(OutreachProspect)
                .filter(
                    OutreachProspect.organization_id == auth.org_id,
                    OutreachProspect.normalized_email == norm_email,
                )
                .first()
            )
        if existing is None:
            existing = (
                db.query(OutreachProspect)
                .filter(
                    OutreachProspect.organization_id == auth.org_id,
                    func.lower(OutreachProspect.company_name) == comp.legal_name.strip().lower(),
                )
                .first()
            )

        role = payload.role_override or (comp.company_type if comp.company_type in {"buyer", "supplier"} else "unknown")
        category_slug = comp.categories_json[0] if comp.categories_json else None
        hs_code = comp.hs_codes_json[0] if comp.hs_codes_json else None

        if existing is None:
            prospect = OutreachProspect(
                organization_id=auth.org_id,
                created_by_user_id=auth.user_id,
                source_job_id=job.id,
                company_name=comp.legal_name.strip()[:220],
                domain=_domain(comp.website),
                website=comp.website,
                country=comp.country_code,
                role=role,
                category_slug=category_slug,
                hs_code=hs_code,
                contact_email=norm_email,
                normalized_email=norm_email,
                contact_status="unknown",
                opt_in_verified=False,
                stage="researched",
                notes="Imported from ASK evidence-backed discovery; verify email and opt-in basis before sending.",
                last_researched_at=_now(),
            )
            db.add(prospect)
            db.flush()
            imported_count += 1
            _log(db, auth, "prospect_imported_from_ask", prospect_id=prospect.id, job_id=str(job.id), company_id=str(comp.id))
        else:
            prospect = existing
            prospect.source_job_id = prospect.source_job_id or job.id
            prospect.last_researched_at = _now()
            if not prospect.contact_email and norm_email:
                prospect.contact_email = norm_email
                prospect.normalized_email = norm_email
            if not prospect.website and comp.website:
                prospect.website = comp.website
                prospect.domain = _domain(comp.website)
            skipped_count += 1

        existing_ev_keys = {
            (e.source_url, e.claim)
            for e in db.query(OutreachEvidence)
            .filter(
                OutreachEvidence.organization_id == auth.org_id,
                OutreachEvidence.prospect_id == prospect.id,
            )
            .all()
        }
        for ev in evidences:
            claim = f"{ev.field_name}: {ev.field_value or ev.confidence_reason or 'Observed in ASK'}"[:500]
            source_url = (ev.source_url or "https://agroverse.local/ask")[:500]
            if (source_url, claim) in existing_ev_keys:
                continue
            existing_ev_keys.add((source_url, claim))
            db.add(
                OutreachEvidence(
                    organization_id=auth.org_id,
                    prospect_id=prospect.id,
                    source_job_id=job.id,
                    source_url=source_url,
                    evidence_kind="ask_discovery",
                    claim=claim,
                    excerpt=ev.excerpt,
                    confidence=75 if (ev.verification_status or "").lower() == "verified" else 55,
                )
            )
        imported_prospects.append(prospect)

    db.commit()
    for p in imported_prospects:
        db.refresh(p)
    return ImportFromAskResponse(
        imported_count=imported_count,
        skipped_count=skipped_count,
        prospects=imported_prospects,
    )


@router.post("/prospects", response_model=ProspectOut, status_code=status.HTTP_201_CREATED)
def create_prospect(
    payload: ProspectCreate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachProspect:
    _require_category(payload.category_slug, hs_code=payload.hs_code, title=payload.company_name)
    if payload.source_job_id and not db.query(ResearchJob.id).filter(
        ResearchJob.id == payload.source_job_id, ResearchJob.organization_id == auth.org_id
    ).first():
        raise HTTPException(status_code=404, detail="ASK research job not found for this organization")
    if payload.source_company_id and not db.query(Company.id).filter(
        Company.id == payload.source_company_id,
        Company.organization_id == auth.org_id,
    ).first():
        raise HTTPException(status_code=404, detail="Source company not found for this organization")
    email = normalize_email(str(payload.contact_email)) if payload.contact_email else None
    row = OutreachProspect(
        organization_id=auth.org_id,
        created_by_user_id=auth.user_id,
        source_company_id=payload.source_company_id,
        source_job_id=payload.source_job_id,
        company_name=payload.company_name.strip(),
        domain=payload.domain.lower().strip() if payload.domain else None,
        website=str(payload.website) if payload.website else None,
        country=payload.country.strip() if payload.country else None,
        role=payload.role,
        category_slug=payload.category_slug,
        hs_code=payload.hs_code,
        contact_name=payload.contact_name.strip() if payload.contact_name else None,
        contact_title=payload.contact_title.strip() if payload.contact_title else None,
        contact_email=email,
        normalized_email=email,
        opt_in_verified=payload.opt_in_verified,
        opt_in_basis=payload.opt_in_basis.strip() if payload.opt_in_basis else None,
        stage="ready" if email else "new",
        notes=payload.notes,
    )
    db.add(row)
    db.flush()
    _log(db, auth, "prospect_created", prospect_id=row.id, source="manual_or_ask")
    db.commit()
    db.refresh(row)
    return row


@router.get("/prospects/{prospect_id}/evidence", response_model=list[EvidenceOut])
def list_evidence(
    prospect_id: uuid.UUID,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachEvidence]:
    _get_prospect(db, auth, prospect_id)
    return db.query(OutreachEvidence).filter(
        OutreachEvidence.organization_id == auth.org_id,
        OutreachEvidence.prospect_id == prospect_id,
    ).order_by(OutreachEvidence.observed_at.desc()).all()


@router.post("/prospects/{prospect_id}/evidence", response_model=EvidenceOut, status_code=status.HTTP_201_CREATED)
def add_evidence(
    prospect_id: uuid.UUID,
    payload: EvidenceCreate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachEvidence:
    prospect = _get_prospect(db, auth, prospect_id)
    if payload.source_job_id and not db.query(ResearchJob.id).filter(
        ResearchJob.id == payload.source_job_id, ResearchJob.organization_id == auth.org_id
    ).first():
        raise HTTPException(status_code=404, detail="ASK research job not found for this organization")
    row = OutreachEvidence(
        organization_id=auth.org_id,
        prospect_id=prospect.id,
        source_job_id=payload.source_job_id,
        source_url=str(payload.source_url),
        evidence_kind=payload.evidence_kind,
        claim=payload.claim.strip(),
        excerpt=payload.excerpt,
        confidence=payload.confidence,
    )
    if prospect.stage == "new":
        _transition(
            db,
            auth,
            prospect,
            "stage",
            "researched",
            workflow="outreach_prospect",
            resource_type="outreach_prospect",
            metadata={"trigger": "evidence_added"},
        )
    prospect.last_researched_at = _now()
    db.add(row)
    db.flush()
    _log(db, auth, "evidence_added", prospect_id=prospect.id, evidence_id=str(row.id), source_url=str(payload.source_url))
    db.commit()
    db.refresh(row)
    return row


@router.post("/prospects/{prospect_id}/verify-email", response_model=ProspectOut)
def verify_email(
    prospect_id: uuid.UUID,
    payload: ProspectEmailVerification,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachProspect:
    prospect = _get_prospect(db, auth, prospect_id)
    if not prospect.contact_email:
        raise HTTPException(status_code=409, detail="A contact email is required before verification")
    if payload.verdict == "verified" and not payload.verification_url:
        raise HTTPException(status_code=422, detail="Verified results require a source URL")
    _transition(
        db,
        auth,
        prospect,
        "contact_status",
        payload.verdict,
        workflow="contact_status",
        resource_type="outreach_prospect",
        metadata={"trigger": "email_verification"},
    )
    prospect.verification_source = payload.verification_source.strip()
    prospect.verification_url = str(payload.verification_url) if payload.verification_url else None
    next_stage = "ready" if payload.verdict == "verified" else "researched"
    if prospect.stage in {"new", "researched", "ready"}:
        _transition(
            db,
            auth,
            prospect,
            "stage",
            next_stage,
            workflow="outreach_prospect",
            resource_type="outreach_prospect",
            metadata={"trigger": "email_verification"},
        )
    prospect.updated_at = _now()
    _log(db, auth, "contact_verified", prospect_id=prospect.id, verdict=payload.verdict)
    db.commit()
    db.refresh(prospect)
    return prospect


@router.patch("/prospects/{prospect_id}/opt-in", response_model=ProspectOut)
def update_prospect_opt_in(
    prospect_id: uuid.UUID,
    payload: ProspectOptInUpdate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachProspect:
    prospect = _get_prospect(db, auth, prospect_id)
    prospect.opt_in_verified = payload.opt_in_verified
    prospect.opt_in_basis = payload.opt_in_basis.strip() if payload.opt_in_basis else None
    if payload.opt_in_verified and prospect.contact_status == "verified" and prospect.stage in {"new", "researched"}:
        _transition(
            db,
            auth,
            prospect,
            "stage",
            "ready",
            workflow="outreach_prospect",
            resource_type="outreach_prospect",
            metadata={"trigger": "opt_in_verified"},
        )
    prospect.updated_at = _now()
    _log(db, auth, "opt_in_updated", prospect_id=prospect.id, opt_in_verified=payload.opt_in_verified)
    db.commit()
    db.refresh(prospect)
    return prospect


@router.post("/campaigns", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
def create_campaign(
    payload: CampaignCreate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachCampaign:
    _require_category(payload.category_slug, hs_code=payload.hs_code, title=payload.product_context or "")
    row = OutreachCampaign(
        organization_id=auth.org_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        objective=payload.objective,
        product_context=payload.product_context,
        category_slug=payload.category_slug,
        hs_code=payload.hs_code,
        destination_country=payload.destination_country,
        approval_required=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("/campaigns", response_model=list[CampaignOut])
def list_campaigns(
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachCampaign]:
    return db.query(OutreachCampaign).filter(
        OutreachCampaign.organization_id == auth.org_id
    ).order_by(OutreachCampaign.updated_at.desc()).limit(100).all()


@router.post("/drafts", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def create_draft(
    payload: DraftCreate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachMessageDraft:
    prospect = _get_prospect(db, auth, payload.prospect_id)
    campaign = _get_campaign(db, auth, payload.campaign_id) if payload.campaign_id else None
    if payload.source_job_id and not db.query(ResearchJob.id).filter(
        ResearchJob.id == payload.source_job_id, ResearchJob.organization_id == auth.org_id
    ).first():
        raise HTTPException(status_code=404, detail="ASK research job not found for this organization")
    if not prospect.contact_email or prospect.contact_status == "invalid":
        raise HTTPException(status_code=409, detail="A valid contact email is required before drafting")

    evidence = []
    if payload.evidence_ids:
        evidence = db.query(OutreachEvidence).filter(
            OutreachEvidence.id.in_(payload.evidence_ids),
            OutreachEvidence.organization_id == auth.org_id,
            OutreachEvidence.prospect_id == prospect.id,
        ).all()
        if len(evidence) != len(set(payload.evidence_ids)):
            raise HTTPException(status_code=422, detail="Every evidence id must belong to this prospect")

    context = campaign.product_context if campaign and campaign.product_context else f"{prospect.category_slug or 'agricultural products'}"
    claims = "".join(f"\n- {item.claim}" for item in evidence[:3])
    recipient = prospect.contact_name or "Procurement team"
    subject = (payload.subject or f"Agricultural supply conversation for {prospect.company_name}").strip()
    body = (payload.body or (
        f"Hello {recipient},\n\n"
        f"I’m reaching out about {context}. "
        "I’m reviewing potential trade conversations on AGROVERSE AI and would value your current buying requirements."
        f"{(' The published evidence I have recorded is:' + claims) if claims else ''}\n\n"
        "If this is relevant, please share the product specification, destination, and indicative volume you are considering."
    )).strip()
    dedupe = hashlib.sha256(f"{auth.org_id}:{prospect.id}:{subject}:{body}".encode()).hexdigest()[:40]
    existing = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.organization_id == auth.org_id,
        OutreachMessageDraft.dedupe_key == dedupe,
    ).first()
    if existing:
        return existing
    row = OutreachMessageDraft(
        organization_id=auth.org_id,
        created_by_user_id=auth.user_id,
        prospect_id=prospect.id,
        campaign_id=campaign.id if campaign else None,
        source_job_id=payload.source_job_id or prospect.source_job_id,
        recipient_name=prospect.contact_name,
        recipient_email=prospect.contact_email,
        subject=subject,
        body=body,
        evidence_ids=[str(item.id) for item in evidence],
        status="draft",
        dedupe_key=dedupe,
    )
    db.add(row)
    db.flush()
    _transition(
        db,
        auth,
        row,
        "status",
        "pending_approval",
        workflow="outreach_draft",
        resource_type="outreach_message_draft",
        metadata={"prospect_id": str(prospect.id)},
    )
    _transition(
        db,
        auth,
        prospect,
        "stage",
        "drafted",
        workflow="outreach_prospect",
        resource_type="outreach_prospect",
        metadata={"trigger": "draft_created", "draft_id": str(row.id)},
    )
    _log(db, auth, "draft_created", prospect_id=prospect.id, draft_id=str(row.id), evidence_count=len(evidence))
    propose(db, org_id=auth.org_id, user_id=auth.user_id, action="outreach_draft", target=str(row.id), payload=draft_payload(row))
    db.commit()
    db.refresh(row)
    return row


@router.get("/drafts", response_model=list[DraftOut])
def list_drafts(
    draft_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachMessageDraft]:
    query = db.query(OutreachMessageDraft).filter(OutreachMessageDraft.organization_id == auth.org_id)
    if draft_status:
        query = query.filter(OutreachMessageDraft.status == draft_status)
    return query.order_by(OutreachMessageDraft.updated_at.desc()).limit(100).all()


@router.patch("/drafts/{draft_id}", response_model=DraftOut)
def edit_draft(
    draft_id: uuid.UUID,
    payload: DraftEdit,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachMessageDraft:
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status in {"sent", "approved"}:
        raise HTTPException(status_code=409, detail="Approved or sent drafts cannot be edited")
    row.subject = payload.subject.strip()
    row.body = payload.body.strip()
    _transition(
        db,
        auth,
        row,
        "status",
        "pending_approval",
        workflow="outreach_draft",
        resource_type="outreach_message_draft",
        metadata={"trigger": "draft_edited"},
    )
    row.updated_at = _now()
    propose(db, org_id=auth.org_id, user_id=auth.user_id, action="outreach_draft", target=str(row.id), payload=draft_payload(row))
    db.commit()
    db.refresh(row)
    return row


@router.post("/drafts/{draft_id}/approve", response_model=DraftOut)
def approve_draft(
    draft_id: uuid.UUID,
    payload: DraftApproval,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachMessageDraft:
    if not payload.approval_confirmed:
        raise HTTPException(status_code=409, detail="Explicit human approval is required")
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status not in {"draft", "pending_approval"}:
        raise HTTPException(status_code=409, detail="Only a pending draft can be approved")
    if payload.content_hash != content_hash(draft_payload(row)):
        raise HTTPException(status_code=409, detail="Draft changed or review hash is missing. Review the current draft.")
    prospect = _get_prospect(db, auth, row.prospect_id)
    if not prospect.contact_email or normalize_email(prospect.contact_email) != normalize_email(row.recipient_email):
        raise HTTPException(status_code=409, detail="Draft recipient no longer matches the prospect")
    if prospect.contact_status == "invalid":
        raise HTTPException(status_code=409, detail="Invalid contact cannot be approved")
    approval = propose(db, org_id=auth.org_id, user_id=row.created_by_user_id,
                       action="outreach_draft", target=str(row.id), payload=draft_payload(row))
    decide(db, approval, user_id=auth.user_id, decision="approved")
    _transition(
        db,
        auth,
        row,
        "status",
        "approved",
        workflow="outreach_draft",
        resource_type="outreach_message_draft",
        metadata={"trigger": "human_approval"},
    )
    row.approved_by_user_id = auth.user_id
    row.approved_at = _now()
    row.updated_at = _now()
    _log(db, auth, "draft_approved", prospect_id=prospect.id, draft_id=str(row.id))
    db.commit()
    db.refresh(row)
    return row


@router.post("/drafts/{draft_id}/reject", response_model=DraftOut)
def reject_draft(
    draft_id: uuid.UUID,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachMessageDraft:
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status not in {"draft", "pending_approval"}:
        raise HTTPException(status_code=409, detail="Only a pending draft can be rejected")
    approval = propose(db, org_id=auth.org_id, user_id=row.created_by_user_id,
                       action="outreach_draft", target=str(row.id), payload=draft_payload(row))
    decide(db, approval, user_id=auth.user_id, decision="rejected")
    _transition(
        db,
        auth,
        row,
        "status",
        "rejected",
        workflow="outreach_draft",
        resource_type="outreach_message_draft",
        metadata={"trigger": "human_rejection"},
    )
    row.updated_at = _now()
    _log(db, auth, "draft_rejected", prospect_id=row.prospect_id, draft_id=str(row.id))
    db.commit()
    db.refresh(row)
    return row


@router.post("/drafts/{draft_id}/send", response_model=DraftOut)
def send_draft(
    draft_id: uuid.UUID,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachMessageDraft:
    if not get_settings().OUTREACH_DELIVERY_ENABLED or get_settings().APP_ENV.lower() == "development":
        raise HTTPException(status_code=403, detail="Outreach delivery is disabled.")
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status != "approved":
        raise HTTPException(status_code=409, detail="Only an explicitly approved draft can be sent")
    prospect = _get_prospect(db, auth, row.prospect_id)
    if prospect.contact_status != "verified" or not prospect.opt_in_verified:
        raise HTTPException(status_code=409, detail="Verified, opted-in contact is required before sending")
    admin_db = get_admin_session()
    try:
        suppressed = is_email_suppressed(admin_db, row.recipient_email)
    finally:
        admin_db.close()
    if suppressed:
        raise HTTPException(status_code=409, detail="Recipient is on the suppression list")

    approval = approved_draft_request(db, auth.org_id, row)
    consume(db, org_id=auth.org_id, request_id=approval.id, action="outreach_draft",
            target=str(row.id), payload=draft_payload(row))
    # Never retry an ambiguous external delivery under the same approval.
    db.commit()

    result = get_email_adapter().send_transactional(
        to_email=row.recipient_email,
        subject=row.subject,
        text_body=row.body,
        dedupe_key=f"agroverse-outreach/{row.id}",
    )
    row.provider_used = result.provider
    row.provider_message_id = result.message_id or None
    row.error_message = result.error
    if result.status in {"failed", "suppressed", "unavailable"}:
        _transition(
            db,
            auth,
            row,
            "status",
            "failed",
            workflow="outreach_draft",
            resource_type="outreach_message_draft",
            metadata={"trigger": "email_delivery", "provider": result.provider},
        )
        db.commit()
        raise HTTPException(status_code=503, detail=result.error or "Email delivery failed")
    _transition(
        db,
        auth,
        row,
        "status",
        "sent",
        workflow="outreach_draft",
        resource_type="outreach_message_draft",
        metadata={"trigger": "email_delivery", "provider": result.provider},
    )
    row.sent_at = _now()
    _transition(
        db,
        auth,
        prospect,
        "stage",
        "contacted",
        workflow="outreach_prospect",
        resource_type="outreach_prospect",
        metadata={"trigger": "draft_sent", "draft_id": str(row.id)},
    )
    _log(db, auth, "draft_sent", prospect_id=prospect.id, draft_id=str(row.id), provider=result.provider)
    db.commit()
    db.refresh(row)
    return row


@router.post("/drafts/{draft_id}/gmail-draft")
def create_gmail_draft(
    draft_id: uuid.UUID,
    payload: DraftApproval,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, str]:
    """Copy an explicitly reviewed outreach message to this tenant's Gmail Drafts.

    The Gmail adapter has no send operation. Its OAuth access token is read only
    from this organization's encrypted Vault credential and is never returned.
    """
    if not payload.approval_confirmed:
        raise HTTPException(status_code=409, detail="Review confirmation is required before creating a Gmail draft")
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status != "approved":
        raise HTTPException(status_code=409, detail="Approve this exact draft before copying it to Gmail")
    if get_settings().APP_ENV.lower() == "development" or not get_settings().OUTREACH_DELIVERY_ENABLED:
        raise HTTPException(status_code=403, detail="External outreach actions are disabled.")
    approval = approved_draft_request(db, auth.org_id, row)
    consume(db, org_id=auth.org_id, request_id=approval.id, action="outreach_draft",
            target=str(row.id), payload=draft_payload(row))
    db.commit()
    try:
        token = get_tenant_gmail_access_token(db, organization_id=auth.org_id)
        result = GmailDraftAdapter(token).create_draft(
            to_email=row.recipient_email,
            subject=row.subject,
            text_body=row.body,
        )
    except Exception as exc:
        # Do not return provider payloads or credential-bearing exceptions.
        if isinstance(exc, GmailOAuthError) and "not configured" in str(exc):
            raise HTTPException(status_code=409, detail="Connect Gmail OAuth for this organization before creating Gmail drafts") from exc
        raise HTTPException(status_code=502, detail=f"Gmail draft creation failed ({type(exc).__name__})") from exc
    _log(
        db, auth, "gmail_draft_created", prospect_id=row.prospect_id,
        draft_id=str(row.id), gmail_draft_id=result["draft_id"],
    )
    db.commit()
    return result


@router.post("/replies", response_model=ReplyOut, status_code=status.HTTP_201_CREATED)
def create_reply(
    payload: ReplyCreate,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> OutreachReply:
    prospect = _get_prospect(db, auth, payload.prospect_id)
    if payload.campaign_id:
        _get_campaign(db, auth, payload.campaign_id)
    if payload.external_message_id:
        existing = db.query(OutreachReply).filter(
            OutreachReply.organization_id == auth.org_id,
            OutreachReply.external_message_id == payload.external_message_id,
        ).first()
        if existing:
            return existing
    row = OutreachReply(
        organization_id=auth.org_id,
        prospect_id=prospect.id,
        campaign_id=payload.campaign_id,
        external_message_id=payload.external_message_id,
        direction="inbound",
        subject=payload.subject,
        body=payload.body.strip(),
        intent=payload.intent,
        status="unread",
        source=payload.source,
    )
    _transition(
        db,
        auth,
        prospect,
        "stage",
        "replied",
        workflow="outreach_prospect",
        resource_type="outreach_prospect",
        metadata={"trigger": "reply_received"},
    )
    db.add(row)
    db.flush()
    _log(db, auth, "reply_received", prospect_id=prospect.id, reply_id=str(row.id))
    db.commit()
    db.refresh(row)
    return row


@router.get("/replies", response_model=list[ReplyOut])
def list_replies(
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachReply]:
    return db.query(OutreachReply).filter(
        OutreachReply.organization_id == auth.org_id
    ).order_by(OutreachReply.created_at.desc()).limit(100).all()


# ---------------------------------------------------------------------------
# Guided Gmail OAuth Connect & Dev Local Email Inbox Preview
# ---------------------------------------------------------------------------


@router.get("/gmail/status", response_model=GmailConnectionStatusOut)
def gmail_connection_status(
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> GmailConnectionStatusOut:
    return GmailConnectionStatusOut(**get_gmail_connection_status(db, organization_id=auth.org_id))


@router.post("/gmail/credentials", response_model=GmailConnectionStatusOut)
def save_gmail_credentials(
    payload: GmailConnectCredentialsBody,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> GmailConnectionStatusOut:
    if not any([payload.client_id, payload.client_secret, payload.refresh_token, payload.access_token]):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Supply at least one Gmail OAuth credential field.",
        )
    status_out = save_gmail_vault_credentials(
        db,
        organization_id=auth.org_id,
        client_id=payload.client_id,
        client_secret=payload.client_secret,
        refresh_token=payload.refresh_token,
        access_token=payload.access_token,
        expires_in_seconds=payload.expires_in_seconds,
    )
    _log(db, auth, "gmail_credentials_saved", mode=status_out["mode"])
    db.commit()
    return GmailConnectionStatusOut(**status_out)


@router.delete("/gmail/credentials", response_model=GmailConnectionStatusOut)
def delete_gmail_credentials(
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> GmailConnectionStatusOut:
    disconnect_gmail_credentials(db, organization_id=auth.org_id)
    _log(db, auth, "gmail_credentials_disconnected")
    db.commit()
    return GmailConnectionStatusOut(**get_gmail_connection_status(db, organization_id=auth.org_id))


@router.post("/gmail/oauth/start")
def start_gmail_oauth(
    payload: GmailOAuthStartBody,
    request: Request,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> dict[str, str]:
    if payload.client_id or payload.client_secret:
        save_gmail_vault_credentials(
            db,
            organization_id=auth.org_id,
            client_id=payload.client_id,
            client_secret=payload.client_secret,
        )
    callback_url = (payload.redirect_uri or str(request.url_for("gmail_oauth_callback"))).strip()
    try:
        authorize_url = build_gmail_oauth_authorize_url(
            db,
            organization_id=auth.org_id,
            redirect_uri=callback_url,
        )
    except GmailOAuthError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return {"authorize_url": authorize_url, "redirect_uri": callback_url}


@router.get("/gmail/oauth/callback", name="gmail_oauth_callback")
def gmail_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    settings = get_settings()
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    if error:
        return RedirectResponse(url=f"{frontend_base}/outreach?gmail=error", status_code=302)
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth code or state")
    try:
        parsed_state = verify_oauth_state(state)
        org_id = uuid.UUID(str(parsed_state["org_id"]))
        redirect_uri = str(parsed_state["redirect_uri"])
        nonce = str(parsed_state["nonce"])
    except (GmailOAuthError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db = get_admin_session()
    try:
        consume_oauth_state_nonce(db, nonce)
        exchange_gmail_oauth_code(
            db,
            organization_id=org_id,
            code=code,
            redirect_uri=redirect_uri,
        )
        db.commit()
    except GmailOAuthError as exc:
        db.rollback()
        if "already been used" in str(exc):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        db.close()
    return RedirectResponse(url=f"{frontend_base}/outreach?gmail=connected", status_code=302)


@router.get("/local-inbox")
def list_local_email_inbox(
    limit: int = Query(default=30, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    """Dev-only viewer for emails captured by EMAIL_BACKEND=local_inbox."""
    settings = get_settings()
    if settings.APP_ENV.strip().lower() not in {"development", "test"} or settings.EMAIL_BACKEND.strip().lower() != "local_inbox":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local email inbox viewer is available only when EMAIL_BACKEND=local_inbox outside production.",
        )
    adapter = LocalInboxEmailAdapter(settings.LOCAL_EMAIL_INBOX_PATH)
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role)
    draft_ids = {
        f"agroverse-outreach/{row.id}"
        for row in db.query(OutreachMessageDraft.id).filter(
            OutreachMessageDraft.organization_id == auth.org_id
        ).all()
    }
    messages = [message for message in adapter.list_messages(limit=1000) if message.get("dedupe_key") in draft_ids]
    return {
        "backend": settings.EMAIL_BACKEND,
        "inbox_path": "Local test inbox",
        "messages": messages[:limit],
    }
