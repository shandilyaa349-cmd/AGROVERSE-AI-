"""Content-bound approval requests. Recording a decision never invokes a tool or sends mail."""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import AgentApprovalRequest


def content_hash(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def draft_payload(draft) -> dict[str, Any]:
    return {"draft_id": str(draft.id), "prospect_id": str(draft.prospect_id),
            "recipient": draft.recipient_email, "subject": draft.subject, "body": draft.body}


def propose(db: Session, *, org_id: uuid.UUID, user_id: uuid.UUID, action: str,
            target: str, payload: dict[str, Any]) -> AgentApprovalRequest:
    digest = content_hash(payload)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                   {"key": f"approval:{org_id}:{action}:{target}"})
    query = db.query(AgentApprovalRequest).filter_by(organization_id=org_id, action_type=action, target_id=target)
    existing = query.filter(AgentApprovalRequest.status != "superseded").order_by(AgentApprovalRequest.created_at.desc()).first()
    if existing and existing.content_hash == digest and not (
        action == "mcp_call" and existing.status in {"consumed", "rejected"}
    ):
        return existing
    for old in query.filter(AgentApprovalRequest.status.in_(["pending", "approved"])).all():
        old.status = "superseded"
    row = AgentApprovalRequest(organization_id=org_id, requested_by=user_id, action_type=action,
                               target_id=target, payload_json=payload, content_hash=digest, status="pending")
    db.add(row)
    db.flush()
    return row


def decide(db: Session, row: AgentApprovalRequest, *, user_id: uuid.UUID, decision: str) -> None:
    if row.status != "pending":
        raise HTTPException(status_code=409, detail="This proposal is no longer pending review.")
    row.status = decision
    row.decided_by = user_id
    row.decided_at = datetime.now(timezone.utc)


def locked_request(db: Session, org_id: uuid.UUID, request_id: uuid.UUID) -> AgentApprovalRequest:
    row = db.query(AgentApprovalRequest).filter_by(organization_id=org_id, id=request_id).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    return row


def consume(db: Session, *, org_id: uuid.UUID, request_id: uuid.UUID, action: str,
            target: str, payload: dict[str, Any]) -> None:
    row = locked_request(db, org_id, request_id)
    if (row.status != "approved" or row.action_type != action or row.target_id != target
            or row.content_hash != content_hash(payload)):
        raise HTTPException(status_code=409, detail="Approval is missing, used, or does not match this action.")
    row.status = "consumed"
    row.consumed_at = datetime.now(timezone.utc)


def approved_draft_request(db: Session, org_id: uuid.UUID, draft) -> AgentApprovalRequest:
    row = (db.query(AgentApprovalRequest).filter_by(organization_id=org_id, action_type="outreach_draft",
             target_id=str(draft.id), status="approved").order_by(AgentApprovalRequest.created_at.desc()).first())
    if not row or row.content_hash != content_hash(draft_payload(draft)):
        raise HTTPException(status_code=409, detail="The current draft needs a fresh content review.")
    return row
