"""Local extraction queue, review validation and comparison helpers."""
import asyncio
import json
import logging
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import get_settings
from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.models.compliance import StoredFile
from app.models.document_intelligence import IntelligenceDocument
from app.models.organization import Membership
from app.services.document_intelligence_extract import LABELS, extract_fields, validate_fields
from app.services.storage import get_storage, read_private_bytes_async

logger = logging.getLogger("agroverse.document_intelligence")
MAX_ATTEMPTS = 3
PROCESS_SECONDS = 120
LEASE_SECONDS = 180
MAX_BYTES = 20 * 1024 * 1024
KINDS = ("commercial_invoice", "proforma_invoice", "packing_list", "certificate_of_origin", "bill_of_lading",
         "purchase_order", "supplier_quotation", "trade_contract", "shipment_record", "certificate_of_analysis")


def local_embeddings_allowed():
    settings = get_settings()
    if settings.ASK_EMBEDDING_PROVIDER.strip().lower() == "native":
        # The native provider loads local files only after fingerprint verification.
        import os
        return bool(os.getenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST"))
    url = urlsplit(settings.ASK_EMBEDDING_BASE_URL)
    model = settings.ASK_EMBEDDING_MODEL.lower()
    return (settings.ASK_EMBEDDING_PROVIDER.lower() == "ollama" and url.scheme == "http"
            and url.hostname in {"localhost", "127.0.0.1", "::1"} and not url.username and not url.password
            and ":cloud" not in model and "-cloud" not in model)


def compare_fields(left, right):
    """Compare recorded values without converting units or declaring authenticity."""
    result = []
    for key in LABELS:
        a = (left.get("fields", {}).get(key) or {}).get("value")
        b = (right.get("fields", {}).get(key) or {}).get("value")
        if a is None and b is None:
            continue
        same = str(a).strip().casefold() == str(b).strip().casefold() if a is not None and b is not None else False
        result.append({"field": key, "left": a, "right": b, "status": "missing" if a is None or b is None
                       else "same" if same else "different"})
    a, b = left.get("line_items", []), right.get("line_items", [])
    if a or b:
        for i in range(max(len(a), len(b))):
            for key in ("commodity", "quantity", "unit", "unit_price", "currency", "total"):
                x = a[i].get(key) if i < len(a) else None
                y = b[i].get(key) if i < len(b) else None
                if x is None and y is None:
                    continue
                status = "missing" if x is None or y is None else (
                    "same" if str(x).strip().casefold() == str(y).strip().casefold() else "different"
                )
                result.append({"field": f"line_{i + 1}.{key}", "left": x, "right": y, "status": status})
    return result


def run_document_tick():
    """Claim one durable job. Expired leases are recovered without duplicate indexing."""
    now = datetime.now(UTC)
    with get_admin_session() as admin:
        row = (admin.query(IntelligenceDocument)
               .filter((IntelligenceDocument.status == "queued") |
                       ((IntelligenceDocument.status == "processing") &
                        (IntelligenceDocument.lease_expires_at < now)))
               .order_by(IntelligenceDocument.created_at).with_for_update(skip_locked=True).first())
        if not row:
            return False
        member = admin.query(Membership).filter_by(user_id=row.owner_id, organization_id=row.organization_id).first()
        if not member or row.attempts >= MAX_ATTEMPTS:
            row.status, row.error = "failed", "Processing stopped. Check workspace access or upload a new document."
            row.progress_stage = "failed"
            row.lease_token, row.lease_expires_at = None, None
            admin.commit()
            return True
        token = uuid.uuid4()
        row.status, row.lease_token = "processing", token
        row.progress_stage = "reading"
        row.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        row.attempts += 1
        doc_id, org_id, user_id, role, file_id = row.id, row.organization_id, row.owner_id, member.role, row.file_id
        admin.commit()
    try:
        with SessionLocal() as db:
            set_rls_context(db, org_id=org_id, user_id=user_id, role=role)
            file = db.query(StoredFile).filter_by(id=file_id, organization_id=org_id, uploaded_by_user_id=user_id,
                                                  is_private=True, quarantine_status="clean").first()
            if not file or file.size_bytes > MAX_BYTES:
                raise ValueError("File is unavailable or exceeds the processing limit.")
            data = asyncio.run(read_private_bytes_async(get_storage(), file.storage_key))
            suffix = Path(file.original_filename).suffix.lower()
            active = db.query(IntelligenceDocument).filter_by(id=doc_id, organization_id=org_id,
                                                               lease_token=token).with_for_update().first()
            if not active:
                return True
            active.progress_stage = "extracting"
            db.commit()
        result = subprocess.run([sys.executable, "-m", "app.services.document_intelligence_extract", suffix],
                                input=data, capture_output=True, timeout=PROCESS_SECONDS, check=False)
        if result.returncode or len(result.stdout) > 12 * 1024 * 1024:
            raise ValueError("Local extraction failed or exceeded its limit.")
        payload = json.loads(result.stdout)
        if payload.get("error"):
            raise ValueError(payload["error"][:250])
        with SessionLocal() as db:
            set_rls_context(db, org_id=org_id, user_id=user_id, role=role)
            row = db.query(IntelligenceDocument).filter_by(id=doc_id, organization_id=org_id,
                                                           lease_token=token).with_for_update().first()
            if row and row.status == "processing":
                row.pages = payload["pages"]
                row.extracted = extract_fields(row.pages)
                row.warnings = payload.get("warnings", []) + validate_fields(row.extracted, row.kind)
                row.status, row.error = "ready_for_review", None
                row.progress_stage = "ready_for_review"
                row.lease_token, row.lease_expires_at = None, None
                row.version += 1
                db.commit()
    except Exception as exc:
        # Only our own bounded messages are safe to display. Never log parser output.
        message = str(exc) if type(exc) is ValueError and str(exc) in {
            "File is unavailable or exceeds the processing limit.", "Local extraction failed or exceeded its limit.",
            "Local OCR is unavailable. Install Tesseract and retry.",
            "Document extraction failed or exceeded a local processing limit.",
        } else "Local extraction failed or timed out. Check the file and local OCR setup, then retry."
        logger.warning("Document processing failed (%s)", type(exc).__name__)
        with SessionLocal() as db:
            set_rls_context(db, org_id=org_id, user_id=user_id, role=role)
            row = db.query(IntelligenceDocument).filter_by(id=doc_id, organization_id=org_id,
                                                           lease_token=token).with_for_update().first()
            if row and row.status == "processing":
                row.status, row.error = "failed", message
                row.progress_stage = "failed"
                row.lease_token, row.lease_expires_at = None, None
                row.version += 1
                db.commit()
    return True
