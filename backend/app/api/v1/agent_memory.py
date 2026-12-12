"""Authenticated CRUD for durable, tenant- and user-scoped agent memories."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import AgentMemory

router = APIRouter(prefix="/agent-memory", tags=["agent-memory"])


class MemoryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    namespace: str = Field(default="ask", min_length=1, max_length=80)
    memory_key: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)


class MemoryOut(BaseModel):
    id: uuid.UUID
    namespace: str
    memory_key: str
    content: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


@router.get("", response_model=list[MemoryOut])
def list_agent_memories(
    db: Session = Depends(get_rls_db), auth: AuthContext = Depends(get_current_auth)
) -> list[AgentMemory]:
    return (
        db.query(AgentMemory)
        .filter(AgentMemory.organization_id == auth.org_id, AgentMemory.user_id == auth.user_id)
        .order_by(AgentMemory.updated_at.desc())
        .limit(100)
        .all()
    )


@router.put("", response_model=MemoryOut)
def put_agent_memory(
    payload: MemoryWrite,
    db: Session = Depends(get_rls_db),
    auth: AuthContext = Depends(get_current_auth),
) -> AgentMemory:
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
    row = db.query(AgentMemory).filter(
        AgentMemory.id == memory_id,
        AgentMemory.organization_id == auth.org_id,
        AgentMemory.user_id == auth.user_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent memory not found")
    db.delete(row)
    db.commit()
