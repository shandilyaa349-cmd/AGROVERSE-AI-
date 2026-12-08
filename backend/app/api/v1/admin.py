"""Admin and moderator governance endpoints (strictly server-authorized)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_rls_db, require_roles
from app.models import AuditLog, Company, OrgQuota, Product, VerificationRecord
from app.schemas.catalog import CompanyPrivateOut, ProductOut
from app.schemas.compliance import (
    AuditLogOut,
    ModerationDecisionBody,
    QuotaUpdateBody,
    VerificationOut,
    VerificationReviewBody,
)
from app.services.audit import record_audit_log
from app.services.notifications import notify_organization

router = APIRouter(prefix="/admin", tags=["admin-and-moderation"])


@router.get("/moderation/queue")
def get_moderation_queue(
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    pending_companies = db.query(Company).filter(Company.moderation_status == "pending").all()
    pending_products = db.query(Product).filter(Product.moderation_status == "pending").all()
    pending_verifications = (
        db.query(VerificationRecord).filter(VerificationRecord.status == "pending").all()
    )
    return {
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
        "verifications": [VerificationOut.model_validate(v) for v in pending_verifications],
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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
    rec = db.get(VerificationRecord, verification_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")

    rec.status = payload.status
    rec.reviewer_user_id = auth.user_id
    rec.review_notes = payload.review_notes
    if payload.verification_scope:
        rec.verification_scope = payload.verification_scope
    if payload.source_url:
        rec.source_url = payload.source_url
    if payload.status == "verified":
        rec.verified_at = datetime.now(timezone.utc)

    company = db.get(Company, rec.company_id)
    if company:
        if payload.status == "verified":
            company.verification_status = "verified"
        elif payload.status == "rejected":
            # Keep verified if another record is verified, else rejected
            other_verified = (
                db.query(VerificationRecord)
                .filter(
                    VerificationRecord.company_id == company.id,
                    VerificationRecord.id != rec.id,
                    VerificationRecord.status == "verified",
                )
                .first()
            )
            if not other_verified:
                company.verification_status = "rejected"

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


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    auth: AuthContext = Depends(require_roles("moderator", "admin")),
    db: Session = Depends(get_rls_db),
) -> list[AuditLogOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit).all()
    return [AuditLogOut.model_validate(r) for r in rows]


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
