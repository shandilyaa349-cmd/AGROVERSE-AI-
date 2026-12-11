"""Tenant-scoped CRUD and dry-run approval routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.core.security import AuthContext, get_current_auth, get_rls_db

from .schemas import (
    ActivityCreate,
    ActivityOut,
    ActivityUpdate,
    CampaignCreate,
    CampaignOut,
    CampaignUpdate,
    DraftApproval,
    DraftCreate,
    DraftOut,
    DraftReject,
    DraftUpdate,
    DryRunSendOut,
    ProspectCreate,
    ProspectOut,
    ProspectUpdate,
)
from .service import ApprovalRequiredError, OutreachConflictError, OutreachCRMService, OutreachNotFoundError

router = APIRouter(prefix="/outreach-crm", tags=["outreach-crm"])
service = OutreachCRMService()


def _call(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except OutreachNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApprovalRequiredError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OutreachConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/prospects", response_model=ProspectOut, status_code=201)
def create_prospect(payload: ProspectCreate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.create_prospect(db, auth.org_id, auth.user_id, payload))


@router.get("/prospects", response_model=list[ProspectOut])
def list_prospects(q: str | None = Query(default=None, max_length=160), stage: str | None = Query(default=None, max_length=20), limit: int = Query(default=50, ge=1, le=100), auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return service.list_prospects(db, auth.org_id, q=q, stage=stage, limit=limit)


@router.get("/prospects/{item_id}", response_model=ProspectOut)
def get_prospect(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.prospect(db, auth.org_id, item_id))


@router.patch("/prospects/{item_id}", response_model=ProspectOut)
def update_prospect(item_id: UUID, payload: ProspectUpdate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.update_prospect(db, auth.org_id, item_id, payload))


@router.delete("/prospects/{item_id}", status_code=204)
def delete_prospect(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Response:
    _call(lambda: service.delete_prospect(db, auth.org_id, item_id))
    return Response(status_code=204)


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
def create_campaign(payload: CampaignCreate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.create_campaign(db, auth.org_id, auth.user_id, payload))


@router.get("/campaigns", response_model=list[CampaignOut])
def list_campaigns(limit: int = Query(default=50, ge=1, le=100), auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return service.list_campaigns(db, auth.org_id, limit)


@router.get("/campaigns/{item_id}", response_model=CampaignOut)
def get_campaign(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.get_campaign(db, auth.org_id, item_id))


@router.patch("/campaigns/{item_id}", response_model=CampaignOut)
def update_campaign(item_id: UUID, payload: CampaignUpdate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.update_campaign(db, auth.org_id, item_id, payload, actor_role=getattr(auth, "role", "buyer")))


@router.delete("/campaigns/{item_id}", status_code=204)
def delete_campaign(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Response:
    _call(lambda: service.delete_campaign(db, auth.org_id, item_id))
    return Response(status_code=204)


@router.post("/activities", response_model=ActivityOut, status_code=201)
def create_activity(payload: ActivityCreate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.create_activity(db, auth.org_id, auth.user_id, payload))


@router.get("/activities", response_model=list[ActivityOut])
def list_activities(prospect_id: UUID | None = None, limit: int = Query(default=100, ge=1, le=100), auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return service.list_activities(db, auth.org_id, prospect_id, limit)


@router.get("/activities/{item_id}", response_model=ActivityOut)
def get_activity(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.get_activity(db, auth.org_id, item_id))


@router.patch("/activities/{item_id}", response_model=ActivityOut)
def update_activity(item_id: UUID, payload: ActivityUpdate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.update_activity(db, auth.org_id, item_id, payload))


@router.delete("/activities/{item_id}", status_code=204)
def delete_activity(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Response:
    _call(lambda: service.delete_activity(db, auth.org_id, item_id))
    return Response(status_code=204)


@router.post("/message-drafts", response_model=DraftOut, status_code=201)
def create_draft(payload: DraftCreate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.create_draft(db, auth.org_id, auth.user_id, payload))


@router.get("/message-drafts", response_model=list[DraftOut])
def list_drafts(campaign_id: UUID | None = None, limit: int = Query(default=50, ge=1, le=100), auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return service.list_drafts(db, auth.org_id, campaign_id, limit)


@router.get("/message-drafts/{item_id}", response_model=DraftOut)
def get_draft(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.get_draft(db, auth.org_id, item_id))


@router.patch("/message-drafts/{item_id}", response_model=DraftOut)
def update_draft(item_id: UUID, payload: DraftUpdate, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.update_draft(db, auth.org_id, item_id, payload, actor_role=getattr(auth, "role", "buyer")))


@router.delete("/message-drafts/{item_id}", status_code=204)
def delete_draft(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Response:
    _call(lambda: service.delete_draft(db, auth.org_id, item_id))
    return Response(status_code=204)


@router.post("/message-drafts/{item_id}/approve", response_model=DraftOut)
def approve_draft(item_id: UUID, payload: DraftApproval, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.approve_draft(db, auth.org_id, item_id, auth.user_id, confirmed=payload.approval_confirmed, note=payload.note, actor_role=getattr(auth, "role", "buyer")))


@router.post("/message-drafts/{item_id}/reject", response_model=DraftOut)
def reject_draft(item_id: UUID, payload: DraftReject, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.reject_draft(db, auth.org_id, item_id, auth.user_id, payload.note, actor_role=getattr(auth, "role", "buyer")))


@router.post("/message-drafts/{item_id}/send", response_model=DryRunSendOut)
def send_draft(item_id: UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> Any:
    return _call(lambda: service.dry_run_send(db, auth.org_id, item_id))
