"""Synthetic, database-free checks for workspace review and terminal steps."""
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services import ai_workspace as workspace


def make_run():
    config = workspace.Config(steps=["commodity", "rfq_draft", "review", "report"],
                              allowed_tools=["research", "draft", "review", "report"])
    return SimpleNamespace(
        id=uuid.uuid4(), organization_id=uuid.uuid4(), user_id=uuid.uuid4(), name="Synthetic",
        snapshot={"definition": {"config": config.model_dump()}, "inputs": {"commodity": "rice"}},
        steps=[{"kind": "commodity", "status": "completed", "output": {"draft": "old"}},
               {"kind": "rfq_draft", "status": "completed", "output": {"draft": "current"}},
               {"kind": "review", "status": "waiting"}, {"kind": "report", "status": "queued"}],
    )


@pytest.fixture
def review_policy(monkeypatch):
    monkeypatch.setattr(workspace, "check_config_permissions", lambda *args: None)
    monkeypatch.setattr(workspace, "check_inputs", lambda *args: None)


def approval_row(status, current):
    return SimpleNamespace(id=uuid.uuid4(), status=status, action_type="workspace_action",
                           created_at=datetime.now(timezone.utc) - timedelta(hours=1 if current else 25))


def test_expired_approval_is_reproposed_without_advancing(monkeypatch, review_policy):
    run = make_run()
    old = approval_row("approved", False)
    new = approval_row("pending", True)
    proposals = []

    def propose(db, **kwargs):
        proposals.append(kwargs)
        return old if len(proposals) == 1 else new

    monkeypatch.setattr(workspace, "propose", propose)
    workspace.advance(None, run, None)
    assert len(proposals) == 2
    assert proposals[0]["payload"]["draft"] == {"draft": "current"}
    assert proposals[0] == proposals[1]
    assert run.status == "waiting"
    assert run.steps[2] == {"kind": "review", "status": "waiting", "approval_id": str(new.id)}
    assert run.steps[3]["status"] == "queued"


@pytest.mark.parametrize("status,current", [("approved", True), ("rejected", True)])
def test_review_decision_preserves_completed_steps(monkeypatch, review_policy, status, current):
    run = make_run()
    approval = approval_row(status, current)
    monkeypatch.setattr(workspace, "propose", lambda *args, **kwargs: approval)
    workspace.advance(None, run, None)
    assert run.steps[0]["output"] == {"draft": "old"}
    if status == "approved":
        assert run.steps[2]["status"] == "completed"
        assert run.steps[3]["status"] == "queued"
    else:
        assert run.status == "failed"
        assert run.steps[2]["status"] == "failed"
        assert run.steps[3]["status"] == "cancelled"


def test_cancel_reconciles_only_unfinished_steps_idempotently():
    run = make_run()
    run.steps[1].update(status="running", job_id=str(uuid.uuid4()))
    workspace._cancel_unfinished_steps(run)
    assert [step["status"] for step in run.steps] == ["completed", "cancelled", "cancelled", "cancelled"]
    assert "job_id" in run.steps[1]
    first = run.steps
    workspace._cancel_unfinished_steps(run)
    assert run.steps == first
