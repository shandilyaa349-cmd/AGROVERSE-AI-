"""Keep verification evidence tied to the business identity it was reviewed for."""

from sqlalchemy.orm import Session

from app.models import Company, VerificationRecord


def invalidate_identity_verification(db: Session, company: Company) -> None:
    company.verification_status = "unverified"
    company.moderation_status = "pending"
    db.query(VerificationRecord).filter(
        VerificationRecord.company_id == company.id,
        VerificationRecord.organization_id == company.organization_id,
        VerificationRecord.status.in_(["verified", "pending"]),
    ).update({"status": "expired"}, synchronize_session="fetch")
