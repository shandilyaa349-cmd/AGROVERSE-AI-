"""Read ASK memory consent in the current user and organization scope."""
import uuid

from sqlalchemy.orm import Session

from app.models import AgentMemoryPreference


def memory_enabled(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    row = db.get(AgentMemoryPreference, (org_id, user_id))
    # Using saved context requires an explicit preference in this scope.
    return bool(row and row.enabled)
