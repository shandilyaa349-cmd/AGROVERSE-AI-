"""Authenticated, research-only agricultural outreach routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import DiscoveredCompany

from .research_schemas import (
    ContactResearchRequest,
    ContactResearchResponse,
    ProspectResearchRequest,
    ProspectResearchResponse,
    ResearchSourceOut,
)
from .research_service import OutreachResearchService

router = APIRouter(prefix="/outreach-research", tags=["outreach-research"])


def get_outreach_research_service() -> OutreachResearchService:
    return OutreachResearchService()


@router.get("/sources", response_model=list[ResearchSourceOut])
def list_research_sources(
    _auth: AuthContext = Depends(get_current_auth),
    service: OutreachResearchService = Depends(get_outreach_research_service),
) -> list[ResearchSourceOut]:
    return [ResearchSourceOut.model_validate(source) for source in service.source_catalog()]


@router.post("/prospects/discover", response_model=ProspectResearchResponse)
def discover_prospects(
    payload: ProspectResearchRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
    service: OutreachResearchService = Depends(get_outreach_research_service),
) -> ProspectResearchResponse:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    response = service.discover(payload)
    service.persist_discovery(db, organization_id=auth.org_id, response=response)
    db.commit()
    return response


@router.post("/contacts/verify", response_model=ContactResearchResponse)
def verify_contacts(
    payload: ContactResearchRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
    service: OutreachResearchService = Depends(get_outreach_research_service),
) -> ContactResearchResponse:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    target = payload
    if payload.company_id:
        company = (
            db.query(DiscoveredCompany)
            .filter(
                DiscoveredCompany.id == payload.company_id,
                DiscoveredCompany.organization_id == auth.org_id,
            )
            .first()
        )
        if company is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outreach prospect not found.")
        if not payload.website_url and company.website:
            target = payload.model_copy(update={"website_url": company.website})
        if not target.website_url and not target.urls:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The prospect has no known website; provide a public contact URL.",
            )

    response = service.verify_contacts(target)
    service.persist_contact_research(db, organization_id=auth.org_id, response=response)
    db.commit()
    return response
