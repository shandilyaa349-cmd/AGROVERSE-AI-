"""Verification records, private evidence uploads, and short-lived authorized file downloads."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import (
    AuthContext,
    create_file_download_token,
    decode_jwt_token,
    get_current_auth,
    get_rls_db,
)
from app.models import Company, OrgQuota, StoredFile, VerificationEvidence, VerificationRecord
from app.schemas.compliance import (
    ConnectorStatusOut,
    DownloadTokenResponse,
    VerificationCheckOut,
    VerificationCreate,
    VerificationEvidenceOut,
    VerificationOut,
)
from app.services.audit import record_audit_log
from app.services.billing import guard_storage
from app.services.marketplace_quality import effective_record_status
from app.services.registry_connectors import get_registry_connector, list_registry_connector_statuses
from app.services.storage import (
    create_presigned_download_url_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)

router = APIRouter(tags=["verification-and-storage"])

_UPLOAD_READ_CHUNK_BYTES = 64 * 1024


async def _read_upload_with_limit(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload incrementally and stop after the first byte over the cap."""
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = max_bytes - total
        chunk = await file.read(min(_UPLOAD_READ_CHUNK_BYTES, remaining + 1))
        if not chunk:
            break
        if len(chunk) > remaining:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Upload exceeds the {max_bytes}-byte size limit.",
            )
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def _to_verification_out(rec: VerificationRecord) -> VerificationOut:
    connector = get_registry_connector(rec.verification_type)
    external_status = rec.registry_result_status or ("unverified" if connector.is_configured() else "unavailable")
    return VerificationOut.model_validate(rec).model_copy(update={"external_status": external_status,
                                                                "status": effective_record_status(rec)})


@router.get("/verifications/connectors/status", response_model=list[ConnectorStatusOut])
def get_verification_connectors_status(
    auth: AuthContext = Depends(get_current_auth),
) -> list[ConnectorStatusOut]:
    _ = auth
    return [
        ConnectorStatusOut(
            verification_type=item.verification_type,
            label=item.label,
            configured=item.configured,
            status=item.status,
            official_portal_url=item.official_portal_url,
            reason=item.reason,
            checked_at=item.checked_at,
        )
        for item in list_registry_connector_statuses()
    ]


@router.get("/verifications", response_model=list[VerificationOut])
def list_verifications(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[VerificationOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    query = db.query(VerificationRecord)
    if auth.role not in {"admin", "moderator"}:
        query = query.filter(VerificationRecord.organization_id == auth.org_id)
    rows = query.order_by(desc(VerificationRecord.created_at)).all()
    return [_to_verification_out(r) for r in rows]


@router.post("/verifications", response_model=VerificationOut, status_code=status.HTTP_201_CREATED)
def submit_verification_record(
    payload: VerificationCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> VerificationOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company profile required.")

    rec = VerificationRecord(
        company_id=company.id,
        organization_id=auth.org_id,
        verification_type=payload.verification_type,
        identifier_value=payload.identifier_value.strip(),
        source_name=payload.source_name.strip(),
        source_url=payload.source_url,
        verification_scope=payload.verification_scope.strip(),
        status="pending",
        expires_at=payload.expires_at,
        is_demo=auth.org.is_demo,
    )
    db.add(rec)
    if company.verification_status == "unverified":
        company.verification_status = "pending"
    db.flush()

    record_audit_log(
        db,
        action="verification.submitted",
        resource_type="verification_record",
        resource_id=str(rec.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"verification_type": payload.verification_type},
    )
    db.commit()
    db.refresh(rec)
    return _to_verification_out(rec)


@router.post("/verifications/{verification_id}/check", response_model=VerificationCheckOut)
async def run_verification_connector_check(
    verification_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> VerificationCheckOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rec = db.get(VerificationRecord, verification_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    if rec.organization_id != auth.org_id and auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant verification check denied.")

    company = db.get(Company, rec.company_id)
    connector = get_registry_connector(rec.verification_type)
    outcome = connector.lookup(
        identifier_value=rec.identifier_value,
        company_name=company.legal_name if company else None,
        country_code=company.country if company else "IN",
    )

    rec.checked_at = outcome.checked_at
    rec.registry_result_status = outcome.status
    # A registry response is evidence for a reviewer. It cannot decide the record
    # or change the company's identity or verification status.
    if not rec.reviewed_at:
        rec.review_notes = outcome.message
    if outcome.status == "verified" and not rec.source_url:
        rec.source_url = outcome.official_portal_url

    evidence_file_id: uuid.UUID | None = None
    if outcome.status == "verified" and outcome.raw_summary is not None:
        snapshot = json.dumps(
            {
                "verification_type": rec.verification_type,
                "identifier_value": rec.identifier_value,
                "checked_at": outcome.checked_at.isoformat(),
                "official_portal_url": outcome.official_portal_url,
                "summary": outcome.raw_summary,
            },
            indent=2,
            sort_keys=True,
        ).encode("utf-8")
        cross_tenant_admin = auth.org_id != rec.organization_id
        try:
            if cross_tenant_admin:
                set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=True)
            guard_storage(db, rec.organization_id, len(snapshot))
            quota = db.query(OrgQuota).filter_by(organization_id=rec.organization_id).first()
            storage = get_storage()
            stored = await save_private_upload_async(
                storage,
                org_id=rec.organization_id,
                purpose="verification_evidence",
                filename=f"registry-check-{rec.verification_type}.txt",
                content_type="text/plain",
                data=snapshot,
            )
            if quota:
                quota.storage_bytes_used += stored.size_bytes
            stored_file = StoredFile(
                organization_id=rec.organization_id,
                uploaded_by_user_id=auth.user_id,
                purpose="verification_evidence",
                original_filename=stored.safe_filename,
                content_type=stored.content_type,
                size_bytes=stored.size_bytes,
                sha256_hex=stored.sha256_hex,
                storage_key=stored.storage_key,
                quarantine_status=stored.quarantine_status,
                is_private=True,
            )
            db.add(stored_file)
            db.flush()
            ev = VerificationEvidence(
                verification_record_id=rec.id,
                organization_id=rec.organization_id,
                file_id=stored_file.id,
                evidence_label=f"Official {rec.verification_type.upper()} connector lookup snapshot",
                submitted_by_user_id=auth.user_id,
            )
            db.add(ev)
            db.flush()
            evidence_file_id = stored_file.id
        finally:
            if cross_tenant_admin:
                set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)

    record_audit_log(
        db,
        action="verification.connector_checked",
        resource_type="verification_record",
        resource_id=str(rec.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={
            "verification_type": rec.verification_type,
            "connector_status": outcome.status,
            "connector_configured": outcome.connector_configured,
        },
    )
    db.commit()
    db.refresh(rec)
    verification_out = _to_verification_out(rec)
    return VerificationCheckOut(
        verification=verification_out,
        connector_status=outcome.status,
        connector_configured=outcome.connector_configured,
        official_portal_url=outcome.official_portal_url,
        checked_at=outcome.checked_at,
        message=outcome.message,
        evidence_file_id=evidence_file_id,
        raw_summary=outcome.raw_summary,
    )


@router.get("/verifications/{verification_id}/evidence", response_model=list[VerificationEvidenceOut])
def list_verification_evidence(
    verification_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[VerificationEvidenceOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rec = db.get(VerificationRecord, verification_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    if rec.organization_id != auth.org_id and auth.role not in {"admin", "moderator"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant evidence access denied."
        )
    items = (
        db.query(VerificationEvidence)
        .filter(VerificationEvidence.verification_record_id == verification_id)
        .order_by(desc(VerificationEvidence.created_at))
        .all()
    )
    return [VerificationEvidenceOut.model_validate(i) for i in items]


@router.post(
    "/verifications/{verification_id}/evidence",
    response_model=VerificationEvidenceOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_verification_evidence(
    verification_id: uuid.UUID,
    request: Request,
    evidence_label: str = Form(default="Supporting Verification Document", min_length=2, max_length=160),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> VerificationEvidenceOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rec = db.get(VerificationRecord, verification_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification record not found.")
    if rec.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant upload denied.")
    if rec.organization_id != auth.org_id:
        raise HTTPException(status_code=403, detail="Evidence must be submitted by the owning organization.")
    if rec.status not in {"pending", "needs_clarification"}:
        raise HTTPException(status_code=409, detail="Submit a new verification request to replace reviewed evidence.")

    settings = get_settings()
    data = await _read_upload_with_limit(file, settings.MAX_UPLOAD_BYTES)
    guard_storage(db, auth.org_id, len(data))
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).first()
    if quota and (quota.storage_bytes_used + len(data) > quota.storage_bytes_limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Organization private storage quota exceeded.",
        )

    sec = getattr(request.app.state, "security_runtime", None)
    if sec is not None:
        sec.quotas.consume(str(auth.org_id), "uploads", 1)
        sec.quotas.consume(str(auth.org_id), "storage_bytes", len(data))

    storage = get_storage()
    stored = await save_private_upload_async(
        storage,
        org_id=auth.org_id,
        purpose="verification_evidence",
        filename=file.filename or "evidence.pdf",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )

    stored_file = StoredFile(
        organization_id=auth.org_id,
        uploaded_by_user_id=auth.user_id,
        purpose="verification_evidence",
        original_filename=stored.safe_filename,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256_hex=stored.sha256_hex,
        storage_key=stored.storage_key,
        quarantine_status=stored.quarantine_status,
        is_private=True,
    )
    db.add(stored_file)
    db.flush()

    if quota:
        quota.storage_bytes_used += stored.size_bytes

    ev = VerificationEvidence(
        verification_record_id=rec.id,
        organization_id=auth.org_id,
        file_id=stored_file.id,
        evidence_label=evidence_label.strip(),
        submitted_by_user_id=auth.user_id,
    )
    db.add(ev)
    db.flush()
    if rec.status == "needs_clarification":
        rec.status = "pending"

    record_audit_log(
        db,
        action="verification.evidence_uploaded",
        resource_type="verification_evidence",
        resource_id=str(ev.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"size_bytes": stored.size_bytes, "content_type": stored.content_type},
    )
    db.commit()
    db.refresh(ev)
    return VerificationEvidenceOut.model_validate(ev)


@router.get(
    "/verifications/{verification_id}/evidence/{doc_id}/download-token",
    response_model=DownloadTokenResponse,
)
def get_evidence_download_token(
    verification_id: uuid.UUID,
    doc_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> DownloadTokenResponse:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    ev = (
        db.query(VerificationEvidence)
        .filter(
            VerificationEvidence.id == doc_id,
            VerificationEvidence.verification_record_id == verification_id,
        )
        .first()
    )
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence document not found.")
    if ev.organization_id != auth.org_id and auth.role not in {"admin", "moderator"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant download token denied."
        )

    settings = get_settings()
    token, ttl = create_file_download_token(
        file_id=ev.file_id,
        org_id=ev.organization_id,
        user_id=auth.user_id,
        role=auth.role,
        expires_seconds=min(settings.DOWNLOAD_TOKEN_EXPIRE_SECONDS, settings.S3_PRESIGNED_URL_TTL_SECONDS),
    )
    record_audit_log(
        db,
        action="file.download_token_issued",
        resource_type="stored_file",
        resource_id=str(ev.file_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    return DownloadTokenResponse(
        file_id=ev.file_id,
        download_token=token,
        expires_in_seconds=ttl,
        download_url=f"/api/v1/files/download/{token}",
    )


@router.get("/files/download/{token}")
async def download_private_file(
    token: str,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    claims = decode_jwt_token(token, expected_type="file_download")
    try:
        file_id = uuid.UUID(claims["file_id"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed download token."
        ) from exc

    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    stored = db.get(StoredFile, file_id)
    if not stored:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")

    if stored.organization_id != auth.org_id and auth.role not in {"admin", "moderator"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant file download denied."
        )
    if stored.quarantine_status != "clean":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File is quarantined.")

    storage = get_storage()
    presigned_url = await create_presigned_download_url_async(
        storage,
        storage_key=stored.storage_key,
        expires_seconds=int(claims.get("exp", 0)) - int(datetime.now(timezone.utc).timestamp()),
    )
    record_audit_log(
        db,
        action="file.downloaded",
        resource_type="stored_file",
        resource_id=str(stored.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    data = await read_private_bytes_async(storage, stored.storage_key)
    return Response(
        content=data,
        media_type=stored.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{stored.original_filename}"',
            "Cache-Control": "no-store",
        },
    )
