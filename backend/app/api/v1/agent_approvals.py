"""Organization approval center. Decisions do not execute tools or deliver messages."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import AgentApprovalRequest
from app.models.outreach import OutreachMessageDraft
from app.schemas.outreach import DraftApproval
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


def _out(row: AgentApprovalRequest) -> dict:
    return {"id": str(row.id), "action_type": row.action_type, "target_id": row.target_id,
            "payload": row.payload_json, "content_hash": row.content_hash, "status": row.status,
            "requested_by": str(row.requested_by), "decided_by": str(row.decided_by) if row.decided_by else None,
            "created_at": row.created_at, "decided_at": row.decided_at, "consumed_at": row.consumed_at}


@router.post("/refresh-outreach")
def refresh_outreach(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> dict:
    """Import existing pending drafts into the review queue without approving them."""
    _scope(db, auth)
    already_queued = select(AgentApprovalRequest.target_id).where(
        AgentApprovalRequest.organization_id == auth.org_id, AgentApprovalRequest.action_type == "outreach_draft")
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
    allowed = ["outreach_draft"]
    if auth.role in {"admin", "moderator"}:
        allowed.append("mcp_call")
    if permits(auth.membership, "approvals.decide"):
        allowed.append("workspace_action")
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
    if row is None or (row.action_type == "mcp_call" and auth.role not in {"admin", "moderator"}):
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if row.action_type == "workspace_action":
        require(auth.membership, "approvals.decide")
        row = locked_request(db, auth.org_id, request_id)
        if row.requested_by == auth.user_id or row.content_hash != payload.content_hash:
            raise HTTPException(409, "A different authorized reviewer must confirm the unchanged proposal.")
        decide(db, row, user_id=auth.user_id, decision=payload.decision)
        from app.services.audit import record_audit_log
        record_audit_log(db, action="ai_workspace.review_" + payload.decision, resource_type="agent_approval",
                         resource_id=str(row.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id)
        db.commit()
        return {"id": str(request_id), "status": payload.decision}
    if row.action_type == "outreach_draft":
        from app.api.v1.outreach import approve_draft, reject_draft

        draft = (db.query(OutreachMessageDraft).filter_by(id=uuid.UUID(row.target_id), organization_id=auth.org_id)
                 .with_for_update().first())
        if not draft:
            raise HTTPException(status_code=404, detail="Draft no longer exists.")
        row = locked_request(db, auth.org_id, request_id)
        if row.status != "pending" or row.content_hash != payload.content_hash or content_hash(draft_payload(draft)) != row.content_hash:
            raise HTTPException(status_code=409, detail="Draft changed or review is no longer pending.")
        if payload.decision == "approved":
            approve_draft(draft.id, DraftApproval(approval_confirmed=True, content_hash=row.content_hash), db, auth)
        else:
            reject_draft(draft.id, db, auth)
        return {"id": str(request_id), "status": payload.decision}
    row = locked_request(db, auth.org_id, request_id)
    if row.content_hash != payload.content_hash:
        raise HTTPException(status_code=409, detail="Proposal changed; review it again.")
    decide(db, row, user_id=auth.user_id, decision=payload.decision)
    db.commit()
    return {"id": str(request_id), "status": payload.decision}
