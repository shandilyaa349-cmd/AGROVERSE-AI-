"""Agriculture Sales & Outreach workspace API.

The API is deliberately evidence-first: discovery only promotes public
AGROVERSE marketplace records, evidence is stored with its source, and a
message remains pending approval until a human reviews the exact content.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.categories import NonAgriculturalCategoryError, validate_agricultural_category
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import Company, Product, ResearchJob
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
    OutreachOverviewOut,
    ProspectCreate,
    ProspectEmailVerification,
    ProspectOut,
    ReplyCreate,
    ReplyOut,
)
from app.services.email import GmailDraftAdapter, get_email_adapter
from app.services.email_suppressions import is_email_suppressed, normalize_email
from app.services.gmail_oauth import GmailOAuthError, get_tenant_gmail_access_token

router = APIRouter(prefix="/outreach", tags=["sales-outreach"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_category(category_slug: str | None, *, hs_code: str | None = None, title: str = "") -> None:
    if not category_slug:
        return
    try:
        validate_agricultural_category(category_slug, title=title, hs_code=hs_code)
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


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
    if payload.q:
        term = f"%{payload.q.strip()}%"
        query = query.filter(or_(Company.display_name.ilike(term), Company.description.ilike(term)))
    if payload.country:
        query = query.filter(Company.country.ilike(payload.country.strip()))
    if payload.category_slug:
        query = query.filter(Product.category_slug == payload.category_slug)
    if payload.hs_code:
        query = query.filter(Product.hs_code.like(f"{payload.hs_code}%"))
    if payload.role and payload.role != "unknown":
        query = query.filter(Company.company_type.in_([payload.role, "both"]))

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


@router.get("/prospects", response_model=list[ProspectOut])
def list_prospects(
    q: str | None = Query(default=None, max_length=160),
    prospect_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> list[OutreachProspect]:
    query = db.query(OutreachProspect).filter(OutreachProspect.organization_id == auth.org_id)
    if prospect_status:
        query = query.filter(OutreachProspect.stage == prospect_status)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(OutreachProspect.company_name.ilike(term), OutreachProspect.contact_email.ilike(term)))
    return query.order_by(OutreachProspect.updated_at.desc()).limit(limit).all()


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
    ).first()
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
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status == "sent":
        raise HTTPException(status_code=409, detail="Draft was already sent")
    prospect = _get_prospect(db, auth, row.prospect_id)
    if not prospect.contact_email or normalize_email(prospect.contact_email) != normalize_email(row.recipient_email):
        raise HTTPException(status_code=409, detail="Draft recipient no longer matches the prospect")
    if prospect.contact_status == "invalid":
        raise HTTPException(status_code=409, detail="Invalid contact cannot be approved")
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
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status == "sent":
        raise HTTPException(status_code=409, detail="Sent drafts cannot be rejected")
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
    row = db.query(OutreachMessageDraft).filter(
        OutreachMessageDraft.id == draft_id,
        OutreachMessageDraft.organization_id == auth.org_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if row.status != "approved":
        raise HTTPException(status_code=409, detail="Only an explicitly approved draft can be sent")
    prospect = _get_prospect(db, auth, row.prospect_id)
    if prospect.contact_status != "verified" or not prospect.opt_in_verified:
        raise HTTPException(status_code=409, detail="Verified, opted-in contact is required before sending")
    if is_email_suppressed(db, row.recipient_email):
        raise HTTPException(status_code=409, detail="Recipient is on the suppression list")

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
    if row.status not in {"pending_approval", "approved"}:
        raise HTTPException(status_code=409, detail="Only an unsent outreach draft can be copied to Gmail")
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
