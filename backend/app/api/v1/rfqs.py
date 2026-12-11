"""RFQ, matching, and supplier quotation endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.api.v1.auth import check_turnstile_if_applicable
from app.core.categories import (
    NonAgriculturalCategoryError,
    normalize_category_slug,
    validate_agricultural_category,
)
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db, require_roles
from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import RFQ, Company, OrgQuota, Product, Quote
from app.schemas.common import PaginatedResponse
from app.schemas.trade import QuoteCreate, QuoteOut, QuoteStatusPatch, RFQCreate, RFQOut, RFQUpdate
from app.services.audit import record_audit_log
from app.services.email import get_email_adapter
from app.services.notifications import notify_organization

router = APIRouter(tags=["rfqs-and-quotes"])


@router.get("/rfqs", response_model=PaginatedResponse[RFQOut])
def list_rfqs(
    category: Optional[str] = Query(default=None, max_length=80),
    destination_country: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, max_length=20),
    status_filter: Optional[str] = Query(default=None, alias="status", max_length=30),
    include_demo: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> PaginatedResponse[RFQOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(RFQ)

    if auth.role == "buyer":
        query = query.filter(RFQ.buyer_org_id == auth.org_id)
    elif auth.role == "supplier":
        quoted_ids = [
            q.rfq_id for q in db.query(Quote.rfq_id).filter(Quote.supplier_org_id == auth.org_id).all()
        ]
        query = query.filter(
            or_(
                (RFQ.is_public_to_suppliers.is_(True)) & (RFQ.status.in_(["open", "quoted", "negotiating"])),
                RFQ.id.in_(quoted_ids) if quoted_ids else False,
            )
        )

    if not include_demo:
        query = query.filter(RFQ.is_demo.is_(False))
    if category:
        query = query.filter(RFQ.category_slug == normalize_category_slug(category))
    if destination_country:
        query = query.filter(RFQ.destination_country.ilike(destination_country.strip()))
    if hs_code:
        digits = re.sub(r"[^0-9]", "", hs_code)
        query = query.filter(RFQ.hs_code.startswith(digits))
    if status_filter:
        query = query.filter(RFQ.status == status_filter.strip().lower())

    rows = query.order_by(desc(RFQ.created_at)).all()
    total = len(rows)
    start = (page - 1) * page_size
    return PaginatedResponse(
        items=[RFQOut.model_validate(r) for r in rows[start : start + page_size]],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/rfqs", response_model=RFQOut, status_code=status.HTTP_201_CREATED)
def create_rfq(
    payload: RFQCreate,
    request: Request,
    auth: AuthContext = Depends(require_roles("buyer", "admin")),
    db: Session = Depends(get_rls_db),
) -> RFQOut:
    check_turnstile_if_applicable(request, payload.turnstile_token)
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    try:
        cat = validate_agricultural_category(
            payload.category_slug,
            title=payload.title,
            description=payload.description,
            hs_code=payload.hs_code,
        )
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).first()
    if quota:
        if quota.daily_rfqs_used >= quota.daily_rfqs_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Daily RFQ quota exceeded for your organization.",
            )
        quota.daily_rfqs_used += 1

    rfq = RFQ(
        buyer_org_id=auth.org_id,
        buyer_user_id=auth.user_id,
        title=payload.title.strip(),
        category_slug=cat.slug,
        hs_code=re.sub(r"[^0-9]", "", payload.hs_code) if payload.hs_code else None,
        description=payload.description,
        quantity=payload.quantity,
        unit=payload.unit.strip().lower(),
        target_price_usd=payload.target_price_usd,
        origin_country_preference=(
            payload.origin_country_preference.strip().upper()
            if payload.origin_country_preference
            else None
        ),
        destination_country=payload.destination_country.strip().upper(),
        incoterm=payload.incoterm.strip().upper(),
        delivery_timeline=payload.delivery_timeline,
        status="open",
        is_public_to_suppliers=payload.is_public_to_suppliers,
        is_demo=auth.org.is_demo,
    )
    db.add(rfq)
    db.flush()

    record_audit_log(
        db,
        action="rfq.created",
        resource_type="rfq",
        resource_id=str(rfq.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"category_slug": cat.slug, "destination_country": rfq.destination_country},
    )
    get_email_adapter().send_transactional(
        to_email=auth.user.email,
        subject=f"AGROVERSE AI RFQ Created: {rfq.title}",
        text_body=f"Your RFQ ({rfq.id}) for {rfq.quantity} {rfq.unit} to {rfq.destination_country} is now open.",
        dedupe_key=f"rfq-created-{rfq.id}",
    )
    db.commit()
    db.refresh(rfq)
    return RFQOut.model_validate(rfq)


def _get_accessible_rfq(db: Session, rfq_id: uuid.UUID, auth: AuthContext) -> RFQ:
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFQ not found.")
    if auth.role in {"admin", "moderator"} or rfq.buyer_org_id == auth.org_id:
        return rfq
    if auth.role == "supplier" and rfq.is_public_to_suppliers:
        return rfq
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this RFQ.")


@router.get("/rfqs/{rfq_id}", response_model=RFQOut)
def get_rfq(
    rfq_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> RFQOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    return RFQOut.model_validate(_get_accessible_rfq(db, rfq_id, auth))


@router.patch("/rfqs/{rfq_id}", response_model=RFQOut)
def update_rfq(
    rfq_id: uuid.UUID,
    payload: RFQUpdate,
    request: Request,
    auth: AuthContext = Depends(require_roles("buyer", "admin")),
    db: Session = Depends(get_rls_db),
) -> RFQOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFQ not found.")
    if rfq.buyer_org_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant RFQ edit denied.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rfq, k, v)
    record_audit_log(
        db,
        action="rfq.updated",
        resource_type="rfq",
        resource_id=str(rfq.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    db.refresh(rfq)
    return RFQOut.model_validate(rfq)


@router.get("/rfqs/{rfq_id}/matches")
def match_rfq_suppliers(
    rfq_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFQ not found.")
    if rfq.buyer_org_id != auth.org_id and auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant match access denied.")

    from app.trade_ai import matching_service
    from app.trade_ai.schemas import MatchCandidate

    products = (
        db.query(Product)
        .join(Company, Product.company_id == Company.id)
        .filter(Product.moderation_status == "approved", Company.moderation_status == "approved")
        .all()
    )
    candidates: list[MatchCandidate] = []
    for p in products:
        comp = p.company
        tier = "verified_registry" if (comp and comp.verification_status == "verified") else "unverified"
        candidates.append(
            MatchCandidate(
                candidate_id=str(p.id),
                company_id=str(p.company_id),
                org_id=str(p.organization_id),
                company_name=comp.display_name if comp else "Supplier",
                role="supplier",
                country=p.origin_country,
                category=p.category_slug,
                hs_codes=[p.hs_code],
                product_title=p.title,
                moq=float(p.moq),
                unit=p.unit,
                destination_markets=list(p.destination_markets or []),
                verification_tier=tier,
                availability_status=p.availability_status,
                is_demo=p.is_demo,
            )
        )

    matches = matching_service.match_for_rfq(
        {
            "id": str(rfq.id),
            "title": rfq.title,
            "category": rfq.category_slug,
            "hs_code": rfq.hs_code,
            "origin_country": rfq.origin_country_preference,
            "destination_country": rfq.destination_country,
            "quantity": float(rfq.quantity),
            "unit": rfq.unit,
        },
        candidates,
    )
    return {"rfq_id": str(rfq.id), "matches": [m.model_dump() for m in matches]}


@router.get("/rfqs/{rfq_id}/quotes", response_model=list[QuoteOut])
def list_rfq_quotes(
    rfq_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[QuoteOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFQ not found.")

    if auth.role in {"admin", "moderator"} or rfq.buyer_org_id == auth.org_id:
        quotes = db.query(Quote).filter(Quote.rfq_id == rfq_id).order_by(desc(Quote.created_at)).all()
    elif auth.role == "supplier":
        quotes = (
            db.query(Quote)
            .filter(Quote.rfq_id == rfq_id, Quote.supplier_org_id == auth.org_id)
            .order_by(desc(Quote.created_at))
            .all()
        )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant quote access denied.")

    return [QuoteOut.model_validate(q) for q in quotes]


@router.post("/rfqs/{rfq_id}/quotes", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
def submit_quote(
    rfq_id: uuid.UUID,
    payload: QuoteCreate,
    request: Request,
    auth: AuthContext = Depends(require_roles("supplier", "admin")),
    db: Session = Depends(get_rls_db),
) -> QuoteOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFQ not found.")
    if rfq.buyer_org_id == auth.org_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot quote your own RFQ.")
    if rfq.status not in {"open", "quoted", "negotiating"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"RFQ is '{rfq.status}' and closed to quotes.")

    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supplier company profile required.")

    quote = Quote(
        rfq_id=rfq.id,
        supplier_org_id=auth.org_id,
        supplier_company_id=company.id,
        supplier_user_id=auth.user_id,
        product_id=payload.product_id,
        unit_price_usd=payload.unit_price_usd,
        quantity_offered=payload.quantity_offered,
        unit=payload.unit.strip().lower(),
        moq_offered=payload.moq_offered,
        incoterm=payload.incoterm.strip().upper(),
        lead_time_days=payload.lead_time_days,
        valid_until=payload.valid_until,
        notes=payload.notes,
        status="submitted",
        is_demo=auth.org.is_demo or rfq.is_demo,
    )
    db.add(quote)
    db.flush()

    if rfq.status == "open":
        # Transition RFQ from open -> quoted after supplier quote is persisted under supplier RLS
        try:
            apply_state_transition(
                db,
                rfq,
                "status",
                "quoted",
                workflow="rfq",
                actor_role=auth.role,
                resource_type="rfq",
                resource_id=rfq.id,
                actor_user_id=auth.user_id,
                actor_org_id=auth.org_id,
                request=request,
                metadata={"trigger": "quote_submitted"},
            )
        except TransitionViolation as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        set_rls_context(db, bypass=True)
        db.flush()
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    notify_organization(
        db,
        organization_id=rfq.buyer_org_id,
        kind="quote_received",
        title=f"New quote received on {rfq.title}",
        body=f"{company.display_name} quoted ${payload.unit_price_usd}/{payload.unit} ({payload.incoterm}).",
        link_url=f"/rfqs/{rfq.id}",
    )
    record_audit_log(
        db,
        action="quote.submitted",
        resource_type="quote",
        resource_id=str(quote.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"rfq_id": str(rfq.id)},
    )
    db.commit()
    db.refresh(quote)
    return QuoteOut.model_validate(quote)


@router.patch("/quotes/{quote_id}", response_model=QuoteOut)
def update_quote_status(
    quote_id: uuid.UUID,
    payload: QuoteStatusPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> QuoteOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    quote = db.get(Quote, quote_id)
    if not quote:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found.")
    rfq = db.get(RFQ, quote.rfq_id)
    if not rfq:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent RFQ not found.")

    if payload.status == "withdrawn":
        if quote.supplier_org_id != auth.org_id and auth.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only supplier owner can withdraw quote.")
    else:
        if rfq.buyer_org_id != auth.org_id and auth.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only RFQ buyer owner can review/accept/reject quote.")

    try:
        apply_state_transition(
            db,
            quote,
            "status",
            payload.status,
            workflow="quote",
            actor_role=auth.role,
            resource_type="quote",
            resource_id=quote.id,
            actor_user_id=auth.user_id,
            actor_org_id=auth.org_id,
            request=request,
            metadata={"rfq_id": str(rfq.id)},
        )
    except TransitionViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if payload.notes is not None:
        quote.notes = payload.notes
    if payload.status == "accepted":
        try:
            apply_state_transition(
                db,
                rfq,
                "status",
                "awarded",
                workflow="rfq",
                actor_role=auth.role,
                resource_type="rfq",
                resource_id=rfq.id,
                actor_user_id=auth.user_id,
                actor_org_id=auth.org_id,
                request=request,
                metadata={"trigger": "quote_accepted", "quote_id": str(quote.id)},
            )
        except TransitionViolation as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        notify_organization(
            db,
            organization_id=quote.supplier_org_id,
            kind="quote_accepted",
            title=f"Quote accepted for {rfq.title}",
            body="Buyer accepted your quotation. Proceed to agreed order record.",
            link_url=f"/rfqs/{rfq.id}",
        )
    elif payload.status == "rejected":
        notify_organization(
            db,
            organization_id=quote.supplier_org_id,
            kind="quote_rejected",
            title=f"Quote update on {rfq.title}",
            body="Buyer marked your quotation as rejected.",
            link_url=f"/rfqs/{rfq.id}",
        )

    record_audit_log(
        db,
        action=f"quote.{payload.status}",
        resource_type="quote",
        resource_id=str(quote.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"rfq_id": str(rfq.id), "updated_at": datetime.now(timezone.utc).isoformat()},
    )
    db.commit()
    db.refresh(quote)
    return QuoteOut.model_validate(quote)
