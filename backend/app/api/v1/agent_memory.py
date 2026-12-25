"""Authenticated CRUD for durable, tenant- and user-scoped agent memories."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import AgentMemory, AgentMemoryPreference
from app.services.ask_memory import memory_enabled

router = APIRouter(prefix="/agent-memory", tags=["agent-memory"])


class MemoryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    namespace: str = Field(default="ask", min_length=1, max_length=80)
    memory_key: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("namespace", "memory_key", "content", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class MemoryOut(BaseModel):
    id: uuid.UUID
    namespace: str
    memory_key: str
    content: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MemoryPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/preferences", response_model=MemoryPreference)
def get_memory_preferences(db: Session = Depends(get_rls_db), auth: AuthContext = Depends(get_current_auth)):
    _apply_rls_if_postgres(db, auth)
    return MemoryPreference(enabled=memory_enabled(db, auth.org_id, auth.user_id))


@router.put("/preferences", response_model=MemoryPreference)
def update_memory_preferences(payload: MemoryPreference, db: Session = Depends(get_rls_db),
                              auth: AuthContext = Depends(get_current_auth)):
    from sqlalchemy.dialects.postgresql import insert

    _apply_rls_if_postgres(db, auth)
    statement = insert(AgentMemoryPreference).values(
        organization_id=auth.org_id, user_id=auth.user_id, enabled=payload.enabled,
        updated_at=datetime.now(timezone.utc),
    ).on_conflict_do_update(index_elements=["organization_id", "user_id"],
                            set_={"enabled": payload.enabled, "updated_at": datetime.now(timezone.utc)})
    db.execute(statement)
    db.commit()
    return payload


def _apply_rls_if_postgres(db: Session, auth: AuthContext) -> None:
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        set_rls_context(
            db,
            user_id=auth.user_id,
            org_id=auth.org_id,
            role=getattr(auth, "role", "member"),
            bypass=False,
        )


@router.get("", response_model=list[MemoryOut])
def list_agent_memories(
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
    namespace: Optional[str] = Query(default=None, min_length=1, max_length=80),
) -> list[AgentMemory]:
    _apply_rls_if_postgres(db, auth)
    query = db.query(AgentMemory).filter(
        AgentMemory.organization_id == auth.org_id,
        AgentMemory.user_id == auth.user_id,
    )
    if isinstance(namespace, str):
        if not namespace.strip():
            raise HTTPException(status_code=422, detail="Namespace must not be blank")
        query = query.filter(AgentMemory.namespace == namespace.strip())
    return query.order_by(AgentMemory.updated_at.desc()).limit(100).all()


@router.put("", response_model=MemoryOut)
def put_agent_memory(
    payload: MemoryWrite,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> AgentMemory:
    _apply_rls_if_postgres(db, auth)
    if not memory_enabled(db, auth.org_id, auth.user_id):
        raise HTTPException(status_code=409, detail="Memory is disabled. Enable it before saving preferences.")
    row = (
        db.query(AgentMemory)
        .filter(
            AgentMemory.organization_id == auth.org_id,
            AgentMemory.user_id == auth.user_id,
            AgentMemory.namespace == payload.namespace,
            AgentMemory.memory_key == payload.memory_key,
        )
        .first()
    )
    if row is None:
        row = AgentMemory(
            organization_id=auth.org_id,
            user_id=auth.user_id,
            namespace=payload.namespace,
            memory_key=payload.memory_key,
            content=payload.content.strip(),
        )
        db.add(row)
    else:
        row.content = payload.content.strip()
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent_memory(
    memory_id: uuid.UUID,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> None:
    _apply_rls_if_postgres(db, auth)
    row = db.query(AgentMemory).filter(
        AgentMemory.id == memory_id,
        AgentMemory.organization_id == auth.org_id,
        AgentMemory.user_id == auth.user_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent memory not found")
    db.delete(row)
    db.commit()
