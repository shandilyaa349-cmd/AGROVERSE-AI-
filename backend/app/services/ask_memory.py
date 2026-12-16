"""Read ASK memory consent in the current user and organization scope."""
import uuid

from sqlalchemy.orm import Session

from app.models import AgentMemoryPreference


def memory_enabled(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    row = db.get(AgentMemoryPreference, (org_id, user_id))
    # Legacy memories were explicitly saved by the user.
    return row.enabled if row else True
