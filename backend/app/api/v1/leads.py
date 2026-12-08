"""Organization-private saved leads shortlist endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import SavedLead
from app.schemas.compliance import SavedLeadCreate, SavedLeadOut

router = APIRouter(prefix="/leads", tags=["saved-leads"])


@router.get("", response_model=list[SavedLeadOut])
def list_saved_leads(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[SavedLeadOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(SavedLead)
        .filter(SavedLead.organization_id == auth.org_id)
        .order_by(desc(SavedLead.created_at))
        .all()
    )
    return [SavedLeadOut.model_validate(r) for r in rows]


@router.post("", response_model=SavedLeadOut, status_code=status.HTTP_201_CREATED)
def save_lead(
    payload: SavedLeadCreate,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> SavedLeadOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    existing = (
        db.query(SavedLead)
        .filter(
            SavedLead.organization_id == auth.org_id,
            SavedLead.user_id == auth.user_id,
            SavedLead.target_type == payload.target_type,
            SavedLead.target_id == payload.target_id,
        )
        .first()
    )
    if existing:
        existing.notes = payload.notes
        existing.tags = payload.tags
        db.commit()
        db.refresh(existing)
        return SavedLeadOut.model_validate(existing)

    lead = SavedLead(
        organization_id=auth.org_id,
        user_id=auth.user_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        notes=payload.notes,
        tags=payload.tags,
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return SavedLeadOut.model_validate(lead)


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_lead(
    lead_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    lead = db.get(SavedLead, lead_id)
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved lead not found.")
    if lead.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant deletion denied.")
    db.delete(lead)
    db.commit()
