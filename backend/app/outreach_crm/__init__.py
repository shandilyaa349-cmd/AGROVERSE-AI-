"""Tenant-scoped outreach CRM and evidence-backed research modules."""

from .research_schemas import (
    ContactResearchRequest,
    ContactResearchResponse,
    ContactResearchState,
    ProspectResearchRequest,
    ProspectResearchResponse,
    ResearchProspect,
    ResearchRole,
)
from .research_service import OutreachResearchService

__all__ = [
    "ContactResearchRequest",
    "ContactResearchResponse",
    "ContactResearchState",
    "OutreachResearchService",
    "ProspectResearchRequest",
    "ProspectResearchResponse",
    "ResearchProspect",
    "ResearchRole",
]
