"""Admin and moderator governance endpoints (strictly server-authorized)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_rls_db, require_roles
from app.models import (
    AuditLog,
    Company,
    MarketplaceQualityReview,
    OrgQuota,
    Product,
    StoredFile,
    VerificationEvidence,
    VerificationRecord,
)
from app.schemas.catalog import CompanyPrivateOut, ProductOut
from app.schemas.compliance import (
    AuditLogOut,
    ModerationDecisionBody,
    QuotaUpdateBody,
    VerificationOut,
    VerificationReviewBody,
)
from app.services.audit import record_audit_log
from app.services.marketplace_quality import (
    current_verification_filter,
    effective_record_status,
    public_source_url,
    refresh_company_verification,
)
from app.services.notifications import notify_organization

router = APIRouter(prefix="/admin", tags=["admin-and-moderation"])


@router.get("/performance")
def performance_snapshot(auth: AuthContext = Depends(require_roles("admin"))) -> dict:
    from app.services.performance_metrics import snapshot
    return snapshot()


@router.get("/moderation/queue")
def get_moderation_queue(
    page: int = Query(1, ge=1),
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    size = 25

    def queue_page(query, model):
        rows = query.order_by(model.created_at, model.id).offset((page - 1) * size).limit(size + 1).all()
        return rows[:size], len(rows) > size

    pending_companies, more_companies = queue_page(db.query(Company).filter(Company.moderation_status == "pending"), Company)
    pending_products, more_products = queue_page(db.query(Product).filter(Product.moderation_status == "pending"), Product)
    pending_verifications, more_verifications = queue_page(
        db.query(VerificationRecord).filter(
            VerificationRecord.status.in_(["pending", "needs_clarification"]) |
            ((VerificationRecord.status == "verified") & ~current_verification_filter(include_documents=True))
        ), VerificationRecord
    )
    quality_reviews, more_quality = queue_page(db.query(MarketplaceQualityReview).filter(
        MarketplaceQualityReview.status.in_(["pending", "needs_clarification"])
    ), MarketplaceQualityReview)
    quality_names = {}
    for model, kind, field in ((Company, "company", Company.display_name), (Product, "product", Product.title)):
        ids = [r.target_id for r in quality_reviews if r.target_type == kind]
        if ids:
            quality_names.update({(kind, ident): name for ident, name in db.query(model.id, field).filter(model.id.in_(ids)).all()})
    return {
        "page": page, "has_more": any((more_companies, more_products, more_verifications, more_quality)),
        "companies": [
            CompanyPrivateOut(
                id=c.id,
                organization_id=c.organization_id,
                display_name=c.display_name,
                legal_name=c.legal_name,
                company_type=c.company_type,
                country=c.country,
                state_province=c.state_province,
                city=c.city,
                description=c.description,
                primary_categories=c.primary_categories or [],
                export_markets=c.export_markets or [],
                website=c.website,
                public_contact_email=c.public_contact_email,
                public_contact_phone=c.public_contact_phone,
                show_contact_publicly=c.show_contact_publicly,
                iec_number=c.iec_number,
                gstin_number=c.gstin_number,
                apeda_rcmc_number=c.apeda_rcmc_number,
                verification_status=c.verification_status,
                moderation_status=c.moderation_status,
                is_demo=c.is_demo,
                created_at=c.created_at,
            )
            for c in pending_companies
        ],
        "products": [ProductOut.model_validate(p) for p in pending_products],
        "verifications": [VerificationOut.model_validate(v).model_copy(update={"status": effective_record_status(v)})
                          for v in pending_verifications],
        "quality_reviews": [
            {"id": str(r.id), "target_type": r.target_type, "target_id": str(r.target_id),
             "target_name": quality_names.get((r.target_type, r.target_id)),
             "reason": r.reason, "status": r.status, "created_at": r.created_at}
            for r in quality_reviews
        ],
    }


@router.post("/moderation/companies/{company_id}")
def moderate_company(
    company_id: uuid.UUID,
    payload: ModerationDecisionBody,
    request: Request,
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if payload.status not in {"approved", "suspended", "pending"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Company moderation status must be approved, suspended, or pending.",
        )
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")
    company.moderation_status = payload.status
    notify_organization(
        db,
        organization_id=company.organization_id,
        kind="moderation_update",
        title=f"Company profile {payload.status}",
        body=payload.notes or f"Your company profile status is now {payload.status}.",
        link_url="/dashboard",
    )
    record_audit_log(
        db,
        action="admin.moderate_company",
        resource_type="company",
        resource_id=str(company.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": payload.status, "notes": payload.notes},
    )
    db.commit()
    return {"id": str(company.id), "moderation_status": company.moderation_status}


@router.post("/moderation/products/{product_id}")
def moderate_product(
    product_id: uuid.UUID,
    payload: ModerationDecisionBody,
    request: Request,
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if payload.status not in {"approved", "rejected", "pending"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Product moderation status must be approved, rejected, or pending.",
        )
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    product.moderation_status = payload.status
    record_audit_log(
        db,
        action="admin.moderate_product",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": payload.status, "notes": payload.notes},
    )
    db.commit()
    return {"id": str(product.id), "moderation_status": product.moderation_status}


@router.post("/moderation/verifications/{verification_id}", response_model=VerificationOut)
def review_verification(
    verification_id: uuid.UUID,
    payload: VerificationReviewBody,
    request: Request,
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> VerificationOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rec = db.query(VerificationRecord).filter(VerificationRecord.id == verification_id).with_for_update().first()
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    if rec.organization_id == auth.org_id:
        raise HTTPException(status_code=403, detail="A separate organization reviewer is required.")

    if payload.status == "verified":
        if rec.expires_at and rec.expires_at < datetime.now(timezone.utc).date():
            raise HTTPException(status_code=409, detail="Expired evidence requires a new submission.")
        clean = db.query(VerificationEvidence.id).join(StoredFile, StoredFile.id == VerificationEvidence.file_id).filter(
            VerificationEvidence.verification_record_id == rec.id,
            VerificationEvidence.organization_id == rec.organization_id,
            StoredFile.organization_id == rec.organization_id,
            StoredFile.quarantine_status == "clean",
        ).first()
        if not clean:
            raise HTTPException(status_code=409, detail="A clean supporting document or registry snapshot is required.")
    try:
        public_url = public_source_url(payload.public_source_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rec.status = payload.status
    rec.reviewer_user_id = auth.user_id
    rec.reviewed_at = datetime.now(timezone.utc)
    rec.public_source_url = public_url if payload.status == "verified" else None
    rec.review_notes = payload.review_notes
    if payload.verification_scope:
        rec.verification_scope = payload.verification_scope
    if payload.source_url:
        rec.source_url = payload.source_url
    rec.verified_at = rec.reviewed_at if payload.status == "verified" else None

    company = db.get(Company, rec.company_id)
    if company:
        refresh_company_verification(db, company)

    notify_organization(
        db,
        organization_id=rec.organization_id,
        kind="verification_reviewed",
        title=f"Verification {rec.verification_type} {payload.status}",
        body=payload.review_notes,
        link_url="/verification",
    )
    record_audit_log(
        db,
        action="admin.review_verification",
        resource_type="verification_record",
        resource_id=str(rec.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": payload.status},
    )
    db.commit()
    db.refresh(rec)
    return VerificationOut.model_validate(rec)


@router.post("/moderation/quality/{review_id}")
def review_marketplace_quality(
    review_id: uuid.UUID, payload: ModerationDecisionBody, request: Request,
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    review = db.query(MarketplaceQualityReview).filter(MarketplaceQualityReview.id == review_id).with_for_update().first()
    if not review:
        raise HTTPException(status_code=404, detail="Quality review not found.")
    mapping = {"approved": "resolved", "rejected": "dismissed", "pending": "needs_clarification"}
    if payload.status not in mapping or not payload.notes or len(payload.notes.strip()) < 3:
        raise HTTPException(status_code=422, detail="Provide a decision and a review reason.")
    review.status = mapping[payload.status]
    review.decision_notes = payload.notes.strip()
    review.reviewer_user_id = auth.user_id
    review.reviewed_at = datetime.now(timezone.utc)
    target = db.get(Company if review.target_type == "company" else Product, review.target_id)
    if target:
        notify_organization(db, organization_id=target.organization_id, kind="quality_reviewed",
                            title=f"Marketplace quality review {review.status}", body=review.decision_notes,
                            link_url="/companies/me" if review.target_type == "company" else f"/products/{review.target_id}")
    record_audit_log(db, action="marketplace.quality_reviewed", resource_type="quality_review",
                     resource_id=str(review.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id,
                     request=request, metadata={"status": review.status})
    db.commit()
    return {"id": str(review.id), "status": review.status}


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> list[AuditLogOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit).all()
    # The moderation view needs the event identity, not arbitrary audit metadata.
    return [AuditLogOut.model_validate(r).model_copy(update={"metadata_json": {}}) for r in rows]


@router.get("/quotas")
def list_org_quotas(
    auth: AuthContext = Depends(require_roles("admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    quotas = db.query(OrgQuota).all()
    return {
        "items": [
            {
                "organization_id": str(q.organization_id),
                "daily_ai_jobs_limit": q.daily_ai_jobs_limit,
                "daily_ai_jobs_used": q.daily_ai_jobs_used,
                "storage_bytes_limit": q.storage_bytes_limit,
                "storage_bytes_used": q.storage_bytes_used,
                "daily_rfqs_limit": q.daily_rfqs_limit,
                "daily_rfqs_used": q.daily_rfqs_used,
                "alert_threshold_pct": q.alert_threshold_pct,
            }
            for q in quotas
        ]
    }


@router.patch("/quotas/{org_id}")
def update_org_quota(
    org_id: uuid.UUID,
    payload: QuotaUpdateBody,
    request: Request,
    auth: AuthContext = Depends(require_roles("admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == org_id).first()
    if not quota:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization quota not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(quota, k, v)
    record_audit_log(
        db,
        action="admin.quota_updated",
        resource_type="org_quota",
        resource_id=str(org_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return {
        "organization_id": str(quota.organization_id),
        "daily_ai_jobs_limit": quota.daily_ai_jobs_limit,
        "storage_bytes_limit": quota.storage_bytes_limit,
        "daily_rfqs_limit": quota.daily_rfqs_limit,
        "alert_threshold_pct": quota.alert_threshold_pct,
    }
