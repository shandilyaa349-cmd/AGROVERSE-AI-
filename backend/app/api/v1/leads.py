"""Organization-private saved leads shortlist endpoints."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import RFQ, Company, Product, SavedLead, TradeObservation
from app.schemas.compliance import SavedLeadCreate, SavedLeadOut, SavedLeadUpdate
from app.services.marketplace_quality import public_trust

router = APIRouter(prefix="/leads", tags=["saved-leads"])


def _build_saved_lead_outs(
    db: Session,
    leads: list[SavedLead],
    auth: AuthContext,
) -> list[SavedLeadOut]:
    if not leads:
        return []
    company_ids = list({row.target_id for row in leads if row.target_type == "company"})
    product_ids = list({row.target_id for row in leads if row.target_type == "product"})
    rfq_ids = list({row.target_id for row in leads if row.target_type == "rfq"})
    obs_ids = list({row.target_id for row in leads if row.target_type == "observation"})

    companies: dict[uuid.UUID, Company] = {}
    products: dict[uuid.UUID, Product] = {}
    product_companies: dict[uuid.UUID, Company] = {}
    rfqs: dict[uuid.UUID, RFQ] = {}
    rfq_buyer_verif: dict[uuid.UUID, str] = {}
    observations: dict[uuid.UUID, TradeObservation] = {}
    buyer_companies: dict[uuid.UUID, uuid.UUID] = {}

    set_rls_context(db, bypass=True)
    try:
        if company_ids:
            for c in db.query(Company).filter(Company.id.in_(company_ids)).all():
                companies[c.id] = c
        if product_ids:
            prod_rows = db.query(Product).filter(Product.id.in_(product_ids)).all()
            for p in prod_rows:
                products[p.id] = p
            p_comp_ids = list({p.company_id for p in prod_rows})
            if p_comp_ids:
                for c in db.query(Company).filter(Company.id.in_(p_comp_ids)).all():
                    product_companies[c.id] = c
        if rfq_ids:
            rfq_rows = db.query(RFQ).filter(RFQ.id.in_(rfq_ids)).all()
            for r in rfq_rows:
                rfqs[r.id] = r
            b_orgs = list({r.buyer_org_id for r in rfq_rows})
            if b_orgs:
                buyer_companies = {c.organization_id: c.id for c in
                    db.query(Company).filter(Company.organization_id.in_(b_orgs)).all()}
        trust = public_trust(db, list(set(companies) | set(product_companies) | set(buyer_companies.values())))
        rfq_buyer_verif = {oid: trust.get(cid, {}).get("status", "unverified") for oid, cid in buyer_companies.items()}
        if obs_ids:
            for o in db.query(TradeObservation).filter(
                TradeObservation.id.in_(obs_ids), TradeObservation.is_public_aggregate.is_(True),
                or_(TradeObservation.organization_id.is_(None), TradeObservation.organization_id == auth.org_id),
            ).all():
                observations[o.id] = o
    finally:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    out: list[SavedLeadOut] = []
    is_mod = auth.role in {"admin", "moderator"}
    for row in leads:
        target_title: Optional[str] = None
        target_subtitle: Optional[str] = None
        target_country: Optional[str] = None
        target_verification_status: Optional[str] = None
        target_category: Optional[str] = None
        target_url: Optional[str] = None
        company_type: Optional[str] = None
        target_is_demo = False

        if row.target_type == "company":
            c = companies.get(row.target_id)
            target_url = f"/companies/{row.target_id}"
            if c and (c.moderation_status == "approved" or c.organization_id == auth.org_id or is_mod):
                target_is_demo = c.is_demo
                target_title = c.display_name
                target_subtitle = f"{c.company_type.title()} • {c.city or c.country}"
                target_country = c.country
                target_verification_status = trust.get(c.id, {}).get("status", "unverified" if c.verification_status == "verified" else c.verification_status)
                target_category = (c.primary_categories or [None])[0]
                company_type = c.company_type
        elif row.target_type == "product":
            p = products.get(row.target_id)
            target_url = f"/products/{row.target_id}"
            if p and (p.moderation_status == "approved" or p.organization_id == auth.org_id or is_mod):
                target_is_demo = p.is_demo
                comp = product_companies.get(p.company_id)
                target_title = p.title
                target_subtitle = f"HS {p.hs_code} • {comp.display_name}" if comp else f"HS {p.hs_code}"
                target_country = p.origin_country
                target_verification_status = trust.get(comp.id, {}).get("status", "unverified" if comp.verification_status == "verified" else comp.verification_status) if comp else None
                target_category = p.category_slug
        elif row.target_type == "rfq":
            r = rfqs.get(row.target_id)
            target_url = f"/rfqs/{row.target_id}"
            if r and (r.is_public_to_suppliers or r.buyer_org_id == auth.org_id or is_mod):
                target_is_demo = r.is_demo
                target_title = r.title
                target_subtitle = f"{r.quantity} {r.unit.upper()} • {r.incoterm} {r.destination_country}"
                target_country = r.destination_country
                target_verification_status = rfq_buyer_verif.get(r.buyer_org_id)
                target_category = r.category_slug
        elif row.target_type == "observation":
            o = observations.get(row.target_id)
            target_url = "/trade-intelligence"
            if o:
                target_title = o.commodity_name
                target_subtitle = f"{o.source_name} • {o.reporter_country} → {o.partner_country or 'WORLD'}"
                target_country = o.reporter_country
                target_category = o.category_slug

        out.append(
            SavedLeadOut(
                id=row.id,
                organization_id=row.organization_id,
                user_id=row.user_id,
                target_type=row.target_type,
                target_id=row.target_id,
                status=row.status,
                notes=row.notes,
                tags=row.tags or [],
                target_title=target_title,
                target_subtitle=target_subtitle,
                target_country=target_country,
                target_verification_status=target_verification_status,
                target_category=target_category,
                target_url=target_url,
                company_type=company_type,
                target_is_demo=target_is_demo,
                created_at=row.created_at,
            )
        )
    return out


@router.get("", response_model=list[SavedLeadOut])
def list_saved_leads(
    target_type: Optional[str] = Query(default=None, pattern="^(company|product|rfq|observation)$"),
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        pattern="^(shortlisted|contacted|evaluating|archived)$",
    ),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[SavedLeadOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(SavedLead).filter(SavedLead.organization_id == auth.org_id, SavedLead.user_id == auth.user_id)
    if target_type:
        query = query.filter(SavedLead.target_type == target_type)
    if status_filter:
        query = query.filter(SavedLead.status == status_filter)
    rows = query.order_by(desc(SavedLead.created_at)).all()
    return _build_saved_lead_outs(db, rows, auth)


@router.post("", response_model=SavedLeadOut, status_code=status.HTTP_201_CREATED)
def save_lead(
    payload: SavedLeadCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> SavedLeadOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    existing = (
        db.query(SavedLead)
        .filter(
            SavedLead.organization_id == auth.org_id,
            SavedLead.user_id == auth.user_id,
            SavedLead.target_type == payload.target_type,
            SavedLead.target_id == payload.target_id,
        )
        .first()
    )
    if existing:
        existing.notes = payload.notes
        existing.tags = payload.tags
        existing.status = payload.status
        db.commit()
        db.refresh(existing)
        return _build_saved_lead_outs(db, [existing], auth)[0]

    lead = SavedLead(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        status=payload.status,
        notes=payload.notes,
        tags=payload.tags,
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return _build_saved_lead_outs(db, [lead], auth)[0]


@router.patch("/{lead_id}", response_model=SavedLeadOut)
def update_saved_lead(
    lead_id: uuid.UUID,
    payload: SavedLeadUpdate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> SavedLeadOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    lead = db.get(SavedLead, lead_id)
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved lead not found.")
    if lead.organization_id != auth.org_id or (lead.user_id != auth.user_id and auth.role != "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant update denied.")

    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(lead, k, v)
    db.commit()
    db.refresh(lead)
    return _build_saved_lead_outs(db, [lead], auth)[0]


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_lead(
    lead_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    lead = db.get(SavedLead, lead_id)
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved lead not found.")
    if lead.organization_id != auth.org_id or (lead.user_id != auth.user_id and auth.role != "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant deletion denied.")
    db.delete(lead)
    db.commit()
