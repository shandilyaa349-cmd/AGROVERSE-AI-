"""Focused synthetic tests for scoped memory consent and input validation."""

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.v1.agent_memory import (
    MemoryPreference,
    MemoryWrite,
    delete_agent_memory,
    list_agent_memories,
    put_agent_memory,
    update_memory_preferences,
)
from app.models import AgentMemory, AgentMemoryPreference
from app.services.ask_memory import memory_enabled


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    AgentMemory.__table__.create(engine)
    AgentMemoryPreference.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_consent_is_opt_in_and_scoped(db):
    auth = SimpleNamespace(org_id=uuid.uuid4(), user_id=uuid.uuid4())
    other_user = SimpleNamespace(org_id=auth.org_id, user_id=uuid.uuid4())
    other_org = SimpleNamespace(org_id=uuid.uuid4(), user_id=auth.user_id)
    payload = MemoryWrite(memory_key=" commodity ", content=" rice ", namespace=" ask ")
    assert (payload.namespace, payload.memory_key, payload.content) == ("ask", "commodity", "rice")
    assert not memory_enabled(db, auth.org_id, auth.user_id)
    with pytest.raises(HTTPException) as error:
        put_agent_memory(payload, db, auth)
    assert error.value.status_code == 409

    update_memory_preferences(MemoryPreference(enabled=True), db, auth)
    assert memory_enabled(db, auth.org_id, auth.user_id)
    assert not memory_enabled(db, other_user.org_id, other_user.user_id)
    assert not memory_enabled(db, other_org.org_id, other_org.user_id)
    row = put_agent_memory(payload, db, auth)
    update_memory_preferences(MemoryPreference(enabled=False), db, auth)
    assert not memory_enabled(db, auth.org_id, auth.user_id)
    assert [item.id for item in list_agent_memories(db, auth, " ask ")] == [row.id]
    assert list_agent_memories(db, other_user) == []
    with pytest.raises(HTTPException) as error:
        delete_agent_memory(row.id, db, other_org)
    assert error.value.status_code == 404
    delete_agent_memory(row.id, db, auth)


@pytest.mark.parametrize("field", ["namespace", "memory_key", "content"])
def test_blank_memory_fields_are_rejected(field):
    values = {"namespace": "ask", "memory_key": "key", "content": "value"}
    values[field] = "  \t "
    with pytest.raises(ValidationError):
        MemoryWrite(**values)


def test_blank_namespace_filter_is_rejected(db):
    auth = SimpleNamespace(org_id=uuid.uuid4(), user_id=uuid.uuid4())
    with pytest.raises(HTTPException) as error:
        list_agent_memories(db, auth, "  ")
    assert error.value.status_code == 422
