"""Private documents become visible to teammates only after explicit sharing."""
from sqlalchemy import exists, or_, select

from app.models.ask import AskDocument
from app.models.enterprise import WorkspaceSettings, WorkspaceShare


def document_visibility(org_id, user_id):
    disabled = exists().where(WorkspaceSettings.organization_id == org_id,
                              WorkspaceSettings.ai_settings["shared_knowledge_enabled"].as_boolean().is_(False))
    shared = select(WorkspaceShare.resource_id).where(WorkspaceShare.organization_id == org_id,
                                                       WorkspaceShare.resource_type == "document", ~disabled)
    return or_(AskDocument.uploaded_by_user_id == user_id, AskDocument.id.in_(shared))
