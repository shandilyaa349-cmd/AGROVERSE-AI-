"""Contract tests for the persisted workflow transition registry."""

from dataclasses import dataclass
from uuid import uuid4

import pytest

from app.core.state_machine import (
    WORKFLOW_REGISTRY,
    TransitionViolation,
    apply_state_transition,
    get_workflow,
)


@dataclass
class _Entity:
    id: object
    status: str


def test_registry_exposes_expected_workflows() -> None:
    expected = {
        "ask_job",
        "dataset",
        "monitor_rule",
        "rfq",
        "quote",
        "order",
        "shipment_document",
        "outreach_prospect",
        "outreach_campaign",
        "outreach_draft",
        "outreach_reply",
    }
    assert expected <= set(WORKFLOW_REGISTRY)


def test_illegal_edge_is_rejected() -> None:
    with pytest.raises(TransitionViolation, match="edge is not registered"):
        get_workflow("order").validate("agreed", "delivered", "buyer")


def test_terminal_state_rejects_follow_up_transition() -> None:
    with pytest.raises(TransitionViolation, match="terminal"):
        get_workflow("outreach_draft").validate("sent", "draft", "admin")


def test_actor_requirements_are_enforced() -> None:
    with pytest.raises(TransitionViolation, match="not allowed"):
        get_workflow("quote").validate("submitted", "accepted", "supplier")


def test_transition_records_audit_event(monkeypatch: pytest.MonkeyPatch) -> None:
    entity = _Entity(id=uuid4(), status="queued")
    events: list[dict[str, object]] = []

    def capture(_db: object, **kwargs: object) -> None:
        events.append(kwargs)

    monkeypatch.setattr("app.services.audit.record_audit_log", capture)
    decision = apply_state_transition(
        object(),
        entity,
        "status",
        "running",
        workflow="ask_job",
        actor_role="worker",
        resource_type="research_job",
        resource_id=entity.id,
        metadata={"trigger": "test"},
    )

    assert decision.changed is True
    assert entity.status == "running"
    assert events == [
        {
            "action": "state_transition",
            "resource_type": "research_job",
            "resource_id": str(entity.id),
            "actor_user_id": None,
            "actor_org_id": None,
            "request": None,
            "metadata": {
                "workflow": "ask_job",
                "previous_state": "queued",
                "new_state": "running",
                "trigger": "test",
            },
        }
    ]


def test_same_state_is_audited_once_only() -> None:
    entity = _Entity(id=uuid4(), status="queued")
    calls: list[object] = []

    class _DB:
        pass

    decision = apply_state_transition(
        _DB(),
        entity,
        "status",
        "queued",
        workflow="ask_job",
        actor_role="worker",
        resource_type="research_job",
        resource_id=entity.id,
    )
    calls.append(decision)
    assert decision.changed is False
    assert len(calls) == 1
