from __future__ import annotations

import uuid
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.v1.agent_memory import (
    MemoryPreference,
    MemoryWrite,
    list_agent_memories,
    put_agent_memory,
    update_memory_preferences,
)
from app.models import AgentMemory, AgentMemoryPreference


def test_agent_memory_persists_and_is_scoped_to_org_and_user():
    engine = create_engine("sqlite:///:memory:")
    AgentMemory.__table__.create(engine)
    AgentMemoryPreference.__table__.create(engine)
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    auth_a = SimpleNamespace(org_id=org_a, user_id=user_a)
    auth_b = SimpleNamespace(org_id=org_b, user_id=user_b)
    with Session(engine) as db:
        update_memory_preferences(MemoryPreference(enabled=True), db, auth_a)
        created = put_agent_memory(
            MemoryWrite(namespace="ask", memory_key="commodity", content="Prefers basmati rice buyer research"),
            db,
            auth_a,
        )
        updated = put_agent_memory(
            MemoryWrite(namespace="ask", memory_key="commodity", content="Prefers verified basmati rice buyer research"),
            db,
            auth_a,
        )
        tenant_a_rows = list_agent_memories(db, auth_a)
        tenant_b_rows = list_agent_memories(db, auth_b)

    assert created.id == updated.id
    assert len(tenant_a_rows) == 1
    assert tenant_a_rows[0].content == "Prefers verified basmati rice buyer research"
    assert tenant_b_rows == []
    engine.dispose()
