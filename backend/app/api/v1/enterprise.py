"""Private enterprise workspace. No email, payment or external action is performed here."""
import csv
import hashlib
import io
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func

from app.core.database import get_admin_session, set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import Company
from app.models.ask import AskDocument
from app.models.billing import BillingUsage
from app.models.compliance import AuditLog, StoredFile
from app.models.enterprise import WorkspaceApproval, WorkspaceInvite, WorkspaceSettings, WorkspaceShare
from app.models.integrations import (
    IntegrationCredential,
    IntegrationGrant,
    IntegrationInstance,
    IntegrationToolRegistry,
)
from app.models.intelligence import ResearchJob
from app.models.marketplace import SavedLead
from app.models.organization import Membership, User
from app.models.trade import RFQ, OrderRecord, Quote
from app.services.agent_approvals import content_hash
from app.services.audit import record_audit_log
from app.services.billing import limits, lock_subscription, month_start
from app.services.storage import get_storage, read_private_bytes_async
from app.services.workspace_policy import ROLES, grantable, permits, require, role_for
from app.services.workspace_reviews import proposal, request_review

router = APIRouter(prefix="/workspace", tags=["enterprise workspace"])
Role = Literal["owner", "admin", "procurement_manager", "supplier_manager", "research_analyst", "finance_viewer", "team_member"]
Action = Literal["rfq_publish", "quote_accept", "billing_plan", "billing_trial", "billing_cancel"]
ShareType = Literal["shortlist", "research", "document", "trade_document", "rfq"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InviteBody(Body):
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    role: Role = "team_member"
    trade_role: Literal["buyer", "supplier"]


class RoleBody(Body):
    role: Role


class TokenBody(Body):
    token: str = Field(min_length=30, max_length=100)


class ShareBody(Body):
    resource_type: ShareType
    resource_id: uuid.UUID
    title: str = Field(min_length=2, max_length=200)
    collection: str | None = Field(default=None, max_length=100)
    confirmed: bool = False


class RulesBody(Body):
    rfq_publish: bool = False
    quote_accept: bool = False
    billing_plan: bool = False


class ReviewBody(Body):
    action: Action
    target: str = Field(min_length=1, max_length=120)


class DecisionBody(Body):
    decision: Literal["approved", "rejected"]
    digest: str = Field(min_length=64, max_length=64)
    confirmed: bool = False


class ToolRevokeBody(Body):
    tool_name: str = Field(min_length=1, max_length=120)
    confirmed: bool = False


def scope(db, auth):
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def check(auth, permission):
    require(auth.membership, permission)


def audit(db, auth, request, action, target=None):
    record_audit_log(db, action="workspace." + action, resource_type="workspace", resource_id=str(target or auth.org_id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)


def digest(value):
    return hashlib.sha256(value.strip().encode()).hexdigest()


def valid_grant(auth, role, trade_role=None):
    if not grantable(auth.membership, role):
        raise HTTPException(403, "You cannot grant this workspace role.")
    kind = auth.org.org_type
    if trade_role and kind != "both" and trade_role != kind:
        raise HTTPException(422, "Trade role must match the organization type.")
    if role == "procurement_manager" and kind == "supplier" or role == "supplier_manager" and kind == "buyer":
        raise HTTPException(422, "Role is incompatible with the organization type.")


@router.get("")
def overview(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    scope(db, auth)
    sub = lock_subscription(db, auth.org_id)
    counts = {"team_members": db.query(func.count(Membership.id)).filter_by(organization_id=auth.org_id).scalar()}
    if permits(auth.membership, "rfq.read"):
        counts["active_rfqs"] = db.query(func.count(RFQ.id)).filter(RFQ.buyer_org_id == auth.org_id,
            RFQ.status.in_(["open", "quoted", "negotiating"])).scalar()
    if permits(auth.membership, "quote.read"):
        counts["pending_quotations"] = db.query(func.count(Quote.id)).join(RFQ, RFQ.id == Quote.rfq_id).filter(
            (RFQ.buyer_org_id == auth.org_id) | (Quote.supplier_org_id == auth.org_id), Quote.status == "submitted").scalar()
    if permits(auth.membership, "order.read"):
        counts["agreed_orders"] = db.query(func.count(OrderRecord.id)).filter(
            (OrderRecord.buyer_org_id == auth.org_id) | (OrderRecord.supplier_org_id == auth.org_id)).scalar()
    if permits(auth.membership, "shares.read"):
        counts["shared_resources"] = db.query(func.count(WorkspaceShare.id)).filter_by(organization_id=auth.org_id).scalar()
        counts["shared_shortlists"] = db.query(func.count(WorkspaceShare.id)).filter_by(
            organization_id=auth.org_id, resource_type="shortlist").scalar()
    if permits(auth.membership, "research.read"):
        counts["research_runs_this_month"] = db.query(func.coalesce(func.sum(BillingUsage.quantity), 0)).filter(
            BillingUsage.organization_id == auth.org_id, BillingUsage.metric == "research",
            BillingUsage.created_at >= month_start(datetime.now(UTC))).scalar()
    company = db.query(Company).filter_by(organization_id=auth.org_id).first()
    recent = []
    if permits(auth.membership, "audit.read"):
        recent = [{"action": row.action, "at": row.created_at} for row in db.query(AuditLog).filter(
            AuditLog.actor_org_id == auth.org_id, AuditLog.action.like("workspace.%")).order_by(
            AuditLog.created_at.desc()).limit(5)]
    result = {"id": auth.org_id, "name": auth.org.name, "role": role_for(auth.membership),
              "permissions": sorted(ROLES[role_for(auth.membership)]), "counts": counts,
              "verification_status": company.verification_status if company else None, "recent_activity": recent,
              "plan": sub.plan, "allowances": {k: v for k, v in limits(sub).items() if k != "features"}}
    db.commit()
    return result


@router.get("/roles")
def roles(auth: AuthContext = Depends(get_current_auth)):
    check(auth, "workspace.read")
    return {name: sorted(perms) for name, perms in ROLES.items()}


@router.get("/team")
def team(offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100), search: str = Query("", max_length=100),
         auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "team.manage")
    scope(db, auth)
    query = db.query(Membership, User).join(User, User.id == Membership.user_id).filter(Membership.organization_id == auth.org_id)
    if search:
        query = query.filter(User.full_name.contains(search, autoescape=True))
    return {"total": query.count(), "items": [{"id": m.id, "user_id": u.id, "name": u.full_name,
            "role": role_for(m), "trade_role": m.role, "primary": m.is_primary} for m, u in
            query.order_by(Membership.created_at, Membership.id).offset(offset).limit(limit)]}


@router.patch("/team/{membership_id}")
def change_role(membership_id: uuid.UUID, payload: RoleBody, request: Request,
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "roles.manage")
    valid_grant(auth, payload.role)
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    member = db.query(Membership).filter_by(id=membership_id, organization_id=auth.org_id).with_for_update().first()
    if not member:
        raise HTTPException(404, "Member not found.")
    if member.role in {"admin", "moderator"} or (member.is_primary and payload.role != "owner"):
        raise HTTPException(403, "The primary owner and platform staff cannot be changed here.")
    if role_for(member) == "owner" and role_for(auth.membership) != "owner":
        raise HTTPException(403, "Only an owner can change another owner.")
    if payload.role == "procurement_manager" and auth.org.org_type == "supplier" or payload.role == "supplier_manager" and auth.org.org_type == "buyer":
        raise HTTPException(422, "Role is incompatible with the organization type.")
    member.workspace_role = payload.role
    audit(db, auth, request, "role_changed", member.id)
    db.commit()
    return {"status": "updated"}


@router.delete("/team/{membership_id}")
def remove_member(membership_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "team.manage")
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    member = db.query(Membership).filter_by(id=membership_id, organization_id=auth.org_id).with_for_update().first()
    if not member:
        raise HTTPException(404, "Member not found.")
    if member.is_primary or role_for(member) == "owner" or member.role in {"admin", "moderator"} or member.user_id == auth.user_id:
        raise HTTPException(403, "Owners, platform staff and your own seat cannot be removed here.")
    if not grantable(auth.membership, role_for(member)):
        raise HTTPException(403, "You cannot remove this member.")
    db.delete(member)
    audit(db, auth, request, "member_removed", membership_id)
    db.commit()
    return {"status": "removed"}


@router.post("/invitations", status_code=201)
def invite(payload: InviteBody, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "team.manage")
    valid_grant(auth, payload.role, payload.trade_role)
    scope(db, auth)
    sub = lock_subscription(db, auth.org_id)
    count = db.query(func.count(Membership.id)).filter_by(organization_id=auth.org_id).scalar()
    if count >= limits(sub)["seats"]:
        raise HTTPException(409, "No organization seats are available.")
    token = secrets.token_urlsafe(32)
    row = WorkspaceInvite(organization_id=auth.org_id, email_digest=digest(payload.email.lower()), token_digest=digest(token),
                          role=payload.role, trade_role=payload.trade_role, created_by=auth.user_id,
                          expires_at=datetime.now(UTC) + timedelta(days=7))
    db.add(row)
    db.flush()
    audit(db, auth, request, "invitation_created", row.id)
    db.commit()
    return {"id": row.id, "token": token, "expires_at": row.expires_at, "delivery": "manual"}


@router.get("/invitations")
def invitations(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "team.manage")
    scope(db, auth)
    return [{"id": r.id, "role": r.role, "expires_at": r.expires_at, "revoked_at": r.revoked_at,
             "accepted_at": r.accepted_at} for r in db.query(WorkspaceInvite).filter_by(organization_id=auth.org_id)
            .order_by(WorkspaceInvite.created_at.desc()).limit(100)]


@router.post("/invitations/{invite_id}/revoke")
def revoke(invite_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "team.manage")
    scope(db, auth)
    row = db.query(WorkspaceInvite).filter_by(id=invite_id, organization_id=auth.org_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Invitation not found.")
    row.revoked_at = datetime.now(UTC)
    audit(db, auth, request, "invitation_revoked", row.id)
    db.commit()
    return {"status": "revoked"}


@router.post("/invitations/accept")
def accept(payload: TokenBody, request: Request, auth: AuthContext = Depends(get_current_auth)):
    from app.api.v1.auth import _issue_session_tokens
    with get_admin_session() as db:
        set_rls_context(db, bypass=True)
        row = db.query(WorkspaceInvite).filter_by(token_digest=digest(payload.token)).first()
        if not row or not secrets.compare_digest(row.email_digest, digest(auth.user.email.lower())):
            raise HTTPException(404, "Invitation not found.")
        if not auth.user.is_verified_email:
            raise HTTPException(403, "Verify your account email before accepting an invitation.")
        sub = lock_subscription(db, row.organization_id)
        db.refresh(row, with_for_update=True)
        if row.revoked_at or row.accepted_at or row.expires_at <= datetime.now(UTC):
            raise HTTPException(409, "Invitation is expired, revoked or already used.")
        creator = db.query(Membership).filter_by(organization_id=row.organization_id, user_id=row.created_by).first()
        if not creator or not permits(creator, "team.manage") or not grantable(creator, row.role):
            raise HTTPException(403, "Invitation issuer no longer has permission.")
        if db.query(Membership).filter_by(organization_id=row.organization_id, user_id=auth.user_id).first():
            raise HTTPException(409, "Already a member.")
        if db.query(func.count(Membership.id)).filter_by(organization_id=row.organization_id).scalar() >= limits(sub)["seats"]:
            raise HTTPException(409, "No organization seats are available.")
        db.add(Membership(organization_id=row.organization_id, user_id=auth.user_id, role=row.trade_role,
                          workspace_role=row.role, is_primary=False))
        row.accepted_at = datetime.now(UTC)
        record_audit_log(db, action="workspace.invitation_accepted", resource_type="workspace", resource_id=str(row.id),
                         actor_user_id=auth.user_id, actor_org_id=row.organization_id, request=request)
        access, refresh = _issue_session_tokens(db, user_id=auth.user_id, org_id=row.organization_id, role=row.trade_role)
        db.commit()
        return {"access_token": access, "refresh_token": refresh}


def owned_resource(db, org_id, user_id, kind, resource_id):
    if kind == "shortlist":
        return db.query(SavedLead).filter_by(id=resource_id, organization_id=org_id, user_id=user_id).first()
    if kind == "research":
        return db.query(ResearchJob).filter_by(id=resource_id, organization_id=org_id,
            requested_by_user_id=user_id).filter(ResearchJob.status.in_(["completed", "partial"])).first()
    if kind == "document":
        from app.models.document_intelligence import IntelligenceDocument

        private = db.query(IntelligenceDocument.id).filter_by(
            organization_id=org_id, ask_document_id=resource_id
        ).first()
        if private:
            return None
        return db.query(AskDocument).filter_by(id=resource_id, organization_id=org_id, uploaded_by_user_id=user_id).first()
    if kind == "trade_document":
        return db.query(StoredFile).filter_by(id=resource_id, organization_id=org_id, uploaded_by_user_id=user_id,
            purpose="trade_document", quarantine_status="clean", is_private=True).first()
    if kind == "rfq":
        return db.query(RFQ).filter_by(id=resource_id, buyer_org_id=org_id, buyer_user_id=user_id).first()
    return None


def share_permission(kind):
    return {"shortlist": "shares.read", "research": "research.read", "document": "documents.read",
            "trade_document": "documents.read", "rfq": "rfq.read"}[kind]


@router.post("/shares", status_code=201)
def share(payload: ShareBody, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "shares.write")
    check(auth, share_permission(payload.resource_type))
    if not payload.confirmed:
        raise HTTPException(422, "Confirm sharing with your organization.")
    scope(db, auth)
    config = db.get(WorkspaceSettings, auth.org_id)
    if payload.resource_type == "document" and config and config.ai_settings.get("shared_knowledge_enabled") is False:
        raise HTTPException(403, "Shared knowledge is disabled for this workspace.")
    if not owned_resource(db, auth.org_id, auth.user_id, payload.resource_type, payload.resource_id):
        raise HTTPException(404, "Owned resource not found.")
    if db.query(WorkspaceShare).filter_by(organization_id=auth.org_id, resource_type=payload.resource_type,
                                        resource_id=payload.resource_id).first():
        raise HTTPException(409, "Resource is already shared.")
    row = WorkspaceShare(organization_id=auth.org_id, owner_id=auth.user_id, resource_type=payload.resource_type,
                         resource_id=payload.resource_id, title=payload.title,
                         collection=payload.collection if payload.resource_type == "document" else None)
    db.add(row)
    db.flush()
    audit(db, auth, request, "resource_shared", row.id)
    db.commit()
    return {"id": row.id}


@router.get("/shares")
def shares(offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
           auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "shares.read")
    scope(db, auth)
    kinds = [kind for kind in ("shortlist", "research", "document", "trade_document", "rfq") if permits(auth.membership, share_permission(kind))]
    config = db.get(WorkspaceSettings, auth.org_id)
    if config and config.ai_settings.get("shared_knowledge_enabled") is False:
        kinds = [kind for kind in kinds if kind != "document"]
    query = db.query(WorkspaceShare).filter(WorkspaceShare.organization_id == auth.org_id, WorkspaceShare.resource_type.in_(kinds))
    return {"total": query.count(), "items": [{"id": r.id, "owner_id": r.owner_id, "resource_type": r.resource_type,
            "resource_id": r.resource_id, "title": r.title, "collection": r.collection, "access": "organization"}
            for r in query.order_by(WorkspaceShare.created_at.desc()).offset(offset).limit(limit)]}


@router.get("/shares/{share_id}")
def shared_detail(share_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "shares.read")
    scope(db, auth)
    row = db.query(WorkspaceShare).filter_by(id=share_id, organization_id=auth.org_id).first()
    if not row:
        raise HTTPException(404, "Shared resource not found.")
    check(auth, share_permission(row.resource_type))
    config = db.get(WorkspaceSettings, auth.org_id)
    if row.resource_type == "document" and config and config.ai_settings.get("shared_knowledge_enabled") is False:
        raise HTTPException(404, "Shared resource not found.")
    resource = owned_resource(db, auth.org_id, row.owner_id, row.resource_type, row.resource_id)
    if not resource:
        raise HTTPException(404, "Shared resource is no longer available.")
    if row.resource_type == "shortlist":
        data = {"target_type": resource.target_type, "target_id": resource.target_id, "status": resource.status}
    elif row.resource_type == "research":
        data = {"result": resource.result_summary, "completed_at": resource.completed_at}
    elif row.resource_type == "document":
        data = {"filename": resource.original_filename, "download_path": f"/api/ask/documents/{resource.id}/download"}
    elif row.resource_type == "trade_document":
        data = {"filename": resource.original_filename, "download_path": f"/api/v1/workspace/shares/{row.id}/download"}
    else:
        data = {"title": resource.title, "status": resource.status, "destination": resource.destination_country}
    return {"id": row.id, "owner_id": row.owner_id, "resource_type": row.resource_type, "data": data}


@router.get("/shares/{share_id}/download")
async def download_shared_trade_document(share_id: uuid.UUID, request: Request,
                                         auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "shares.read")
    check(auth, "documents.read")
    scope(db, auth)
    share = db.query(WorkspaceShare).filter_by(id=share_id, organization_id=auth.org_id, resource_type="trade_document").first()
    file = owned_resource(db, auth.org_id, share.owner_id, "trade_document", share.resource_id) if share else None
    if not file:
        raise HTTPException(404, "Shared trade document not found.")
    data = await read_private_bytes_async(get_storage(), file.storage_key)
    audit(db, auth, request, "shared_document_downloaded", share.id)
    db.commit()
    return Response(data, media_type=file.content_type, headers={"Cache-Control": "private, no-store",
        "Content-Disposition": "attachment; filename*=UTF-8''" + urlquote(file.original_filename, safe="")})


@router.delete("/shares/{share_id}", status_code=204)
def unshare(share_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "shares.write")
    scope(db, auth)
    row = db.query(WorkspaceShare).filter_by(id=share_id, organization_id=auth.org_id).with_for_update().first()
    if not row or (row.owner_id != auth.user_id and not permits(auth.membership, "workspace.manage")):
        raise HTTPException(404, "Shared resource not found.")
    audit(db, auth, request, "resource_unshared", row.id)
    db.delete(row)
    db.commit()


@router.get("/settings")
def settings(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "workspace.manage")
    scope(db, auth)
    row = db.get(WorkspaceSettings, auth.org_id)
    return {"approval_rules": row.approval_rules if row else {}, "ai_settings": row.ai_settings if row else {},
            "sso_enabled": False, "external_tool_approval": "existing_per_call_review_required"}


@router.put("/settings/approval-rules")
def update_rules(payload: RulesBody, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "workspace.manage")
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    row = db.get(WorkspaceSettings, auth.org_id)
    if not row:
        row = WorkspaceSettings(organization_id=auth.org_id, ai_settings={})
        db.add(row)
    row.approval_rules = payload.model_dump()
    audit(db, auth, request, "approval_rules_changed")
    db.commit()
    return {"approval_rules": row.approval_rules}


class AISettingsBody(Body):
    shared_knowledge_enabled: bool


@router.put("/settings/ai")
def update_ai(payload: AISettingsBody, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "workspace.manage")
    scope(db, auth)
    lock_subscription(db, auth.org_id)
    row = db.get(WorkspaceSettings, auth.org_id)
    if not row:
        row = WorkspaceSettings(organization_id=auth.org_id, approval_rules={})
        db.add(row)
    row.ai_settings = payload.model_dump()
    audit(db, auth, request, "ai_settings_changed")
    db.commit()
    return row.ai_settings


ACTION_PERMISSION = {"rfq_publish": "rfq.write", "quote_accept": "quote.accept", "billing_plan": "billing.manage",
                     "billing_trial": "billing.manage", "billing_cancel": "billing.manage"}


def review_out(row):
    return {"id": row.id, "action": row.action, "target": row.target, "digest": row.digest, "summary": row.summary,
            "status": row.status, "requested_by": row.requested_by, "decided_by": row.decided_by,
            "created_at": row.created_at, "decided_at": row.decided_at}


@router.post("/approvals", status_code=201)
def request_approval(payload: ReviewBody, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "billing.manage" if payload.action.startswith("billing_") else "approvals.request")
    check(auth, ACTION_PERMISSION[payload.action])
    scope(db, auth)
    row = request_review(db, auth.org_id, auth.user_id, payload.action, payload.target)
    audit(db, auth, request, "approval_requested", row.id)
    db.commit()
    return review_out(row)


@router.get("/approvals")
def approvals(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "approvals.decide")
    scope(db, auth)
    return [review_out(row) for row in db.query(WorkspaceApproval).filter_by(organization_id=auth.org_id)
            .order_by(WorkspaceApproval.created_at.desc()).limit(100)]


@router.post("/approvals/{approval_id}/decision")
def decide_approval(approval_id: uuid.UUID, payload: DecisionBody, request: Request,
                    auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "approvals.decide")
    scope(db, auth)
    row = db.query(WorkspaceApproval).filter_by(id=approval_id, organization_id=auth.org_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Approval not found.")
    if not payload.confirmed or row.requested_by == auth.user_id or row.status != "pending":
        raise HTTPException(409, "A different authorized reviewer must confirm a pending request.")
    data, _ = proposal(db, auth.org_id, row.action, row.target)
    if payload.digest != row.digest or content_hash(data) != row.digest:
        raise HTTPException(409, "The action changed. Request a fresh review.")
    row.status, row.decided_by, row.decided_at = payload.decision, auth.user_id, datetime.now(UTC)
    audit(db, auth, request, "approval_" + payload.decision, row.id)
    db.commit()
    return review_out(row)


@router.get("/audit")
def audit_history(offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100), action: str = Query("", max_length=100),
                  auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "audit.read")
    scope(db, auth)
    query = db.query(AuditLog).filter(AuditLog.actor_org_id == auth.org_id)
    if action:
        query = query.filter(AuditLog.action.contains(action, autoescape=True))
    return {"total": query.count(), "items": [{"actor_id": r.actor_user_id, "action": r.action,
            "target": r.resource_id, "at": r.created_at} for r in query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)]}


@router.get("/integrations")
def integrations(auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "integrations.manage")
    scope(db, auth)
    rows = db.query(IntegrationInstance).filter_by(organization_id=auth.org_id).limit(100).all()
    return [{"id": r.id, "name": r.display_name, "enabled": r.is_enabled, "status": r.status,
             "last_checked_at": r.last_health_at} for r in rows]


@router.get("/integrations/{instance_id}/tools")
def integration_tools(instance_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "integrations.manage")
    scope(db, auth)
    if not db.query(IntegrationInstance).filter_by(id=instance_id, organization_id=auth.org_id).first():
        raise HTTPException(404, "Integration not found.")
    grants = db.query(IntegrationGrant).filter_by(instance_id=instance_id, organization_id=auth.org_id).filter(
        IntegrationGrant.revoked_at.is_(None)).all()
    allowed = {name for grant in grants for name in grant.allowed_tools_json or []}
    rows = db.query(IntegrationToolRegistry).filter_by(instance_id=instance_id, organization_id=auth.org_id).all()
    return [{"name": row.namespaced_tool_name, "policy": row.execution_policy, "read_only": row.is_read_only,
             "enabled": row.is_enabled, "granted": row.namespaced_tool_name.split(".", 2)[-1] in allowed}
            for row in rows]


@router.post("/integrations/{instance_id}/tools/revoke")
def revoke_tool(instance_id: uuid.UUID, payload: ToolRevokeBody, request: Request,
                auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "integrations.manage")
    if not payload.confirmed:
        raise HTTPException(422, "Confirm the tool revocation.")
    scope(db, auth)
    instance = db.query(IntegrationInstance).filter_by(id=instance_id, organization_id=auth.org_id).with_for_update().first()
    if not instance:
        raise HTTPException(404, "Integration not found.")
    tool = db.query(IntegrationToolRegistry).filter_by(instance_id=instance_id, organization_id=auth.org_id,
                                                       namespaced_tool_name=payload.tool_name).with_for_update().first()
    if not tool or not tool.namespaced_tool_name.startswith("mcp."):
        raise HTTPException(404, "MCP tool not found.")
    raw_name = tool.namespaced_tool_name.split(".", 2)[-1]
    grants = db.query(IntegrationGrant).filter_by(instance_id=instance_id, organization_id=auth.org_id).filter(
        IntegrationGrant.revoked_at.is_(None)).with_for_update().all()
    for grant in grants:
        grant.allowed_tools_json = [name for name in grant.allowed_tools_json or [] if name != raw_name]
    tool.is_enabled, tool.execution_policy = False, "blocked"
    audit(db, auth, request, "integration_tool_revoked", tool.id)
    db.commit()
    return {"status": "blocked"}


@router.post("/integrations/{instance_id}/revoke")
def revoke_integration(instance_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "integrations.manage")
    scope(db, auth)
    row = db.query(IntegrationInstance).filter_by(id=instance_id, organization_id=auth.org_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Integration not found.")
    row.is_enabled, row.status = False, "disabled"
    db.query(IntegrationGrant).filter_by(instance_id=row.id, organization_id=auth.org_id).filter(
        IntegrationGrant.revoked_at.is_(None)).update({"revoked_at": datetime.now(UTC)})
    db.query(IntegrationCredential).filter_by(instance_id=row.id, organization_id=auth.org_id).delete()
    db.query(IntegrationToolRegistry).filter_by(instance_id=row.id, organization_id=auth.org_id).update(
        {"is_enabled": False, "execution_policy": "blocked"})
    audit(db, auth, request, "integration_revoked", row.id)
    db.commit()
    return {"status": "disabled"}


@router.get("/report")
def report(start: datetime, end: datetime, format: Literal["json", "csv"] = "json",
           auth: AuthContext = Depends(get_current_auth), db=Depends(get_rls_db)):
    check(auth, "audit.read")
    if start.tzinfo is None or end.tzinfo is None or not timedelta(0) < end - start <= timedelta(days=366):
        raise HTTPException(422, "Provide a timezone-aware range of up to 366 days.")
    scope(db, auth)
    rfqs = db.query(func.count(RFQ.id)).filter(RFQ.buyer_org_id == auth.org_id, RFQ.created_at >= start, RFQ.created_at < end).scalar()
    accepted = db.query(func.count(RFQ.id)).filter(RFQ.buyer_org_id == auth.org_id, RFQ.created_at >= start,
        RFQ.created_at < end, RFQ.status == "awarded").scalar()
    jobs = db.query(func.count(ResearchJob.id)).filter(ResearchJob.organization_id == auth.org_id,
        ResearchJob.created_at >= start, ResearchJob.created_at < end).scalar()
    runs = db.query(func.coalesce(func.sum(BillingUsage.quantity), 0)).filter(BillingUsage.organization_id == auth.org_id,
        BillingUsage.metric == "research", BillingUsage.created_at >= start, BillingUsage.created_at < end).scalar()
    shares_count = db.query(func.count(WorkspaceShare.id)).filter(WorkspaceShare.organization_id == auth.org_id,
        WorkspaceShare.created_at >= start, WorkspaceShare.created_at < end).scalar()
    lead_count = db.query(func.count(SavedLead.id)).filter(SavedLead.organization_id == auth.org_id,
        SavedLead.created_at >= start, SavedLead.created_at < end).scalar()
    response_hours = db.query(func.avg(func.extract("epoch", Quote.created_at - RFQ.created_at)) / 3600).join(
        RFQ, RFQ.id == Quote.rfq_id).filter(RFQ.buyer_org_id == auth.org_id, Quote.created_at >= start,
        Quote.created_at < end).scalar()
    activities = db.query(func.count(AuditLog.id)).filter(AuditLog.actor_org_id == auth.org_id,
        AuditLog.created_at >= start, AuditLog.created_at < end).scalar()
    active_members = db.query(func.count(func.distinct(AuditLog.actor_user_id))).filter(
        AuditLog.actor_org_id == auth.org_id, AuditLog.created_at >= start, AuditLog.created_at < end).scalar()
    quotes = db.query(func.count(Quote.id)).join(RFQ, RFQ.id == Quote.rfq_id).filter(
        RFQ.buyer_org_id == auth.org_id, Quote.created_at >= start, Quote.created_at < end).scalar()
    conversion = round(100 * accepted / rfqs, 2) if rfqs else None
    metrics = {"rfqs_created": rfqs, "rfqs_currently_awarded": accepted, "research_jobs": jobs,
               "research_runs_reserved": int(runs), "resources_shared": shares_count, "saved_leads": lead_count,
               "quotations_received": quotes, "members_with_audit_activity": active_members, "conversion_percent": conversion,
               "average_quote_response_hours": round(float(response_hours), 2) if response_hours is not None else None,
               "audit_events": activities}
    if format == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["metric", "value", "start_inclusive", "end_exclusive"])
        writer.writerows((k, v, start.isoformat(), end.isoformat()) for k, v in metrics.items())
        return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=workspace-report.csv", "Cache-Control": "private, no-store"})
    return {"start": start, "end": end, "metrics": metrics, "conversion_percent": conversion}
