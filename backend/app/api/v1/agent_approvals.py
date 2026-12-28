"""Organization approval center. Decisions do not execute tools or deliver messages."""
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import AgentApprovalRequest
from app.models.outreach import OutreachMessageDraft
from app.services.agent_action_policy import APPROVAL_LIFETIME, approval_expires_at, approval_is_current
from app.services.agent_approvals import content_hash, decide, draft_payload, locked_request, propose
from app.services.workspace_policy import permits, require

router = APIRouter(prefix="/agent-approvals", tags=["agent-approvals"])


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    content_hash: str = Field(min_length=64, max_length=64)
    confirmed: bool = False


def _scope(db: Session, auth: AuthContext) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def _preview(action: str, payload: dict) -> dict:
    """Expose only the fields used to review supported proposals."""
    def strings(data, limits):
        if not isinstance(data, dict):
            return {}
        return {key: data[key] for key, limit in limits.items()
                if isinstance(data.get(key), str) and len(data[key]) <= limit}

    if not isinstance(payload, dict):
        return {}
    if action == "outreach_draft":
        return strings(payload, {"draft_id": 36, "prospect_id": 36, "recipient": 320,
                                 "subject": 255, "body": 12000})
    if action == "mcp_call":
        result = strings(payload, {"instance_id": 36, "tool_name": 200, "capability": 100, "destination": 500,
                                   "contract_sha256": 64})
        if isinstance(payload.get("arguments"), dict):
            result["arguments"] = strings(payload["arguments"], {"query": 2000})
        return result
    if action == "dataset_export":
        return strings(payload, {"dataset_id": 64, "format": 16, "reason": 500})
    if action == "workspace_action":
        result = strings(payload, {"run_id": 36, "action": 100})
        if type(payload.get("step")) is int:
            result["step"] = payload["step"]
        draft = payload.get("draft")
        if isinstance(draft, dict):
            preview = strings(draft, {"description": 12000})
            if isinstance(draft.get("published"), bool):
                preview["published"] = draft["published"]
            fields = draft.get("draft_fields")
            if isinstance(fields, dict):
                preview["draft_fields"] = strings(fields, {key: 1000 for key in (
                    "commodity", "origin", "destination", "quantity", "description")})
            result["draft"] = preview
        return result
    return {}


def _out(row: AgentApprovalRequest) -> dict:
    preview = _preview(row.action_type, row.payload_json)
    return {"id": str(row.id), "action_type": row.action_type, "target_id": row.target_id,
            "payload": preview, "preview_incomplete": preview != row.payload_json,
            "expires_at": approval_expires_at(row), "expired": not approval_is_current(row),
            "content_hash": row.content_hash, "status": row.status,
            "requested_by": str(row.requested_by), "decided_by": str(row.decided_by) if row.decided_by else None,
            "created_at": row.created_at, "decided_at": row.decided_at, "consumed_at": row.consumed_at}


def _check_approval(row: AgentApprovalRequest, decision: str) -> None:
    if decision != "approved":
        return
    if not approval_is_current(row):
        raise HTTPException(status_code=409, detail="Proposal expired. Request a fresh review.")
    if _preview(row.action_type, row.payload_json) != row.payload_json:
        raise HTTPException(status_code=409, detail="Proposal cannot be fully previewed for review.")


@router.post("/refresh-outreach")
def refresh_outreach(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> dict:
    """Import existing pending drafts into the review queue without approving them."""
    _scope(db, auth)
    if auth.role in {"admin", "moderator"} and not permits(auth.membership, "approvals.decide"):
        return {"checked": 0}  # Platform reviewers may only review MCP proposals.
    require(auth.membership, "approvals.decide")
    already_queued = select(AgentApprovalRequest.target_id).where(
        AgentApprovalRequest.organization_id == auth.org_id, AgentApprovalRequest.action_type == "outreach_draft",
        AgentApprovalRequest.status != "superseded",
        or_(AgentApprovalRequest.status.notin_(["pending", "approved"]),
            AgentApprovalRequest.created_at > datetime.now(timezone.utc) - APPROVAL_LIFETIME))
    drafts = (db.query(OutreachMessageDraft).filter(OutreachMessageDraft.organization_id == auth.org_id,
              OutreachMessageDraft.status.in_(["draft", "pending_approval"]),
              cast(OutreachMessageDraft.id, String).notin_(already_queued))
              .order_by(OutreachMessageDraft.id).with_for_update().limit(200).all())
    for draft in drafts:
        propose(db, org_id=auth.org_id, user_id=draft.created_by_user_id, action="outreach_draft",
                target=str(draft.id), payload=draft_payload(draft))
    db.commit()
    return {"checked": len(drafts)}


@router.get("")
def list_requests(status: str | None = Query(default=None, pattern="^(pending|approved|rejected|superseded|consumed)$"),
                  limit: int = Query(default=100, ge=1, le=200),
                  auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> list[dict]:
    _scope(db, auth)
    query = db.query(AgentApprovalRequest).filter_by(organization_id=auth.org_id)
    allowed = []
    if permits(auth.membership, "approvals.decide"):
        allowed.extend(["outreach_draft", "workspace_action", "dataset_export"])
    if auth.role in {"admin", "moderator"}:
        allowed.append("mcp_call")
    query = query.filter(AgentApprovalRequest.action_type.in_(allowed))
    if status:
        query = query.filter_by(status=status)
    return [_out(row) for row in query.order_by(AgentApprovalRequest.created_at.desc()).limit(limit).all()]


@router.post("/{request_id}/decision")
def record_decision(request_id: uuid.UUID, payload: DecisionBody,
                    auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> dict:
    _scope(db, auth)
    if not payload.confirmed:
        raise HTTPException(status_code=409, detail="Explicit review confirmation is required.")
    row = db.query(AgentApprovalRequest).filter_by(id=request_id, organization_id=auth.org_id).first()
    if row is None or row.action_type not in {"outreach_draft", "mcp_call", "workspace_action", "dataset_export"}:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if row.action_type == "mcp_call" and auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if row.action_type in {"outreach_draft", "workspace_action", "dataset_export"}:
        require(auth.membership, "approvals.decide")
    if row.action_type in {"workspace_action", "dataset_export"}:
        row = locked_request(db, auth.org_id, request_id)
        if row.requested_by == auth.user_id or row.content_hash != payload.content_hash:
            raise HTTPException(409, "A different authorized reviewer must confirm the unchanged proposal.")
        _check_approval(row, payload.decision)
        decide(db, row, user_id=auth.user_id, decision=payload.decision)
        from app.services.audit import record_audit_log
        record_audit_log(db, action="ai_workspace.review_" + payload.decision, resource_type="agent_approval",
                         resource_id=str(row.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
        db.commit()
        return {"id": str(request_id), "status": payload.decision}
    if row.action_type == "outreach_draft":
        from app.api.v1.outreach import _get_prospect, _log, _now, _transition, normalize_email

        try:
            draft_id = uuid.UUID(row.target_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(404, "Draft no longer exists.") from exc
        draft = (db.query(OutreachMessageDraft).filter_by(id=draft_id, organization_id=auth.org_id)
                 .with_for_update().first())
        if not draft:
            raise HTTPException(status_code=404, detail="Draft no longer exists.")
        row = locked_request(db, auth.org_id, request_id)
        if row.status != "pending" or row.content_hash != payload.content_hash or content_hash(draft_payload(draft)) != row.content_hash:
            raise HTTPException(status_code=409, detail="Draft changed or review is no longer pending.")
        _check_approval(row, payload.decision)
        if draft.status not in {"draft", "pending_approval"}:
            raise HTTPException(409, "Only a pending draft can be reviewed.")
        if payload.decision == "approved":
            prospect = _get_prospect(db, auth, draft.prospect_id)
            if not prospect.contact_email or normalize_email(prospect.contact_email) != normalize_email(draft.recipient_email):
                raise HTTPException(409, "Draft recipient no longer matches the prospect.")
            if prospect.contact_status == "invalid":
                raise HTTPException(409, "Invalid contact cannot be approved.")
            decide(db, row, user_id=auth.user_id, decision="approved")
            _transition(db, auth, draft, "status", "approved", workflow="outreach_draft",
                        resource_type="outreach_message_draft", metadata={"trigger": "human_approval"})
            draft.approved_by_user_id = auth.user_id
            draft.approved_at = _now()
            draft.updated_at = _now()
            _log(db, auth, "draft_approved", prospect_id=prospect.id, draft_id=str(draft.id))
            db.commit()
        else:
            # Reject the locked request itself. Re-proposing an expired draft would
            # supersede it and record the rejection against a different request.
            decide(db, row, user_id=auth.user_id, decision="rejected")
            _transition(db, auth, draft, "status", "rejected", workflow="outreach_draft",
                        resource_type="outreach_message_draft", metadata={"trigger": "human_rejection"})
            draft.updated_at = _now()
            _log(db, auth, "draft_rejected", prospect_id=draft.prospect_id, draft_id=str(draft.id))
            db.commit()
        return {"id": str(request_id), "status": payload.decision}
    row = locked_request(db, auth.org_id, request_id)
    if row.content_hash != payload.content_hash:
        raise HTTPException(status_code=409, detail="Proposal changed; review it again.")
    _check_approval(row, payload.decision)
    decide(db, row, user_id=auth.user_id, decision=payload.decision)
    db.commit()
    return {"id": str(request_id), "status": payload.decision}
