"""Local unit tests for approval-center access, previews and expiry."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1 import agent_approvals as api


def proposal(action="mcp_call", **overrides):
    values = dict(id=uuid4(), action_type=action, target_id=str(uuid4()),
                  payload_json={"tool_name": "prospect_search", "arguments": {"query": "rice"}},
                  content_hash="a" * 64, status="pending", requested_by=uuid4(), decided_by=None,
                  created_at=datetime.now(timezone.utc) - timedelta(hours=25),
                  decided_at=None, consumed_at=None)
    values.update(overrides)
    if "content_hash" not in overrides:
        values["content_hash"] = api.content_hash(values["payload_json"])
    return SimpleNamespace(**values)


def test_preview_hides_unknown_nested_fields_and_reports_expiry():
    row = proposal(payload_json={"tool_name": "prospect_search", "arguments": {
        "query": "rice", "credentials": {"token": "synthetic-secret"}}, "api_key": "synthetic-secret"})
    result = api._out(row)
    assert result["payload"] == {"tool_name": "prospect_search", "arguments": {"query": "rice"}}
    assert result["preview_incomplete"] is True
    assert result["expired"] is True
    assert result["expires_at"] == row.created_at + timedelta(hours=24)
    with pytest.raises(HTTPException) as error:
        api._check_approval(row, "approved")
    assert error.value.status_code == 409
    api._check_approval(row, "rejected")


def test_current_proposal_with_hidden_fields_cannot_be_approved():
    row = proposal(created_at=datetime.now(timezone.utc),
                   payload_json={"tool_name": "search", "arguments": {"query": "rice", "token": "secret"}})
    with pytest.raises(HTTPException) as error:
        api._check_approval(row, "approved")
    assert error.value.status_code == 409
    api._check_approval(row, "rejected")
    row.payload_json["arguments"].pop("token")
    api._check_approval(row, "approved")


def test_outreach_decision_requires_workspace_permission(monkeypatch):
    row = proposal(action="outreach_draft")
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = row
    auth = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), role="buyer",
                           membership=SimpleNamespace(workspace_role="team_member"))
    monkeypatch.setattr(api, "_scope", lambda *args: None)
    with pytest.raises(HTTPException) as error:
        api.record_decision(row.id, api.DecisionBody(decision="rejected", content_hash=row.content_hash,
                                                    confirmed=True), auth, db)
    assert error.value.status_code == 403


def test_expired_mcp_decision_can_reject_but_cannot_approve(monkeypatch):
    row = proposal()
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = row
    auth = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), role="admin")
    monkeypatch.setattr(api, "_scope", lambda *args: None)
    monkeypatch.setattr(api, "locked_request", lambda *args: row)
    decision = api.DecisionBody(decision="approved", content_hash=row.content_hash, confirmed=True)
    with pytest.raises(HTTPException) as error:
        api.record_decision(row.id, decision, auth, db)
    assert error.value.status_code == 409
    decision.decision = "rejected"
    assert api.record_decision(row.id, decision, auth, db)["status"] == "rejected"
    assert row.status == "rejected"
    db.commit.assert_called_once()


def test_expired_outreach_rejects_original_request(monkeypatch):
    from app.api.v1 import outreach

    draft = SimpleNamespace(id=uuid4(), prospect_id=uuid4(), recipient_email="test@example.com",
                            subject="Rice", body="Synthetic draft", status="pending_approval")
    row = proposal(action="outreach_draft", target_id=str(draft.id), payload_json=api.draft_payload(draft))
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = row
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value = draft
    auth = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), role="buyer",
                           membership=SimpleNamespace(workspace_role="admin"))
    monkeypatch.setattr(api, "_scope", lambda *args: None)
    monkeypatch.setattr(api, "locked_request", lambda *args: row)
    monkeypatch.setattr(outreach, "_transition", lambda db, auth, draft, field, value, **kw: setattr(draft, field, value))
    monkeypatch.setattr(outreach, "_log", lambda *args, **kwargs: None)
    decision = api.DecisionBody(decision="approved", content_hash=row.content_hash, confirmed=True)
    with pytest.raises(HTTPException) as error:
        api.record_decision(row.id, decision, auth, db)
    assert error.value.status_code == 409
    decision.decision = "rejected"
    api.record_decision(row.id, decision, auth, db)
    assert row.status == draft.status == "rejected"
    db.commit.assert_called_once()


def test_workspace_reviewer_must_differ_from_requester(monkeypatch):
    row = proposal(action="workspace_action", created_at=datetime.now(timezone.utc),
                   payload_json={"run_id": str(uuid4()), "step": 2, "action": "review_rfq_draft",
                                 "draft": {"draft_fields": {"commodity": "rice"}, "published": False}})
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = row
    auth = SimpleNamespace(org_id=uuid4(), user_id=row.requested_by, role="buyer",
                           membership=SimpleNamespace(workspace_role="admin"))
    monkeypatch.setattr(api, "_scope", lambda *args: None)
    monkeypatch.setattr(api, "locked_request", lambda *args: row)
    decision = api.DecisionBody(decision="approved", content_hash=row.content_hash, confirmed=True)
    assert api._out(row)["preview_incomplete"] is False
    with pytest.raises(HTTPException) as error:
        api.record_decision(row.id, decision, auth, db)
    assert error.value.status_code == 409
    db.commit.assert_not_called()


def test_current_outreach_approval_checks_recipient(monkeypatch):
    from app.api.v1 import outreach

    draft = SimpleNamespace(id=uuid4(), prospect_id=uuid4(), recipient_email="test@example.com",
                            subject="Rice", body="Synthetic draft", status="pending_approval")
    row = proposal(action="outreach_draft", target_id=str(draft.id), payload_json=api.draft_payload(draft),
                   created_at=datetime.now(timezone.utc))
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = row
    db.query.return_value.filter_by.return_value.with_for_update.return_value.first.return_value = draft
    auth = SimpleNamespace(org_id=uuid4(), user_id=uuid4(), role="buyer",
                           membership=SimpleNamespace(workspace_role="admin"))
    prospect = SimpleNamespace(id=draft.prospect_id, contact_email="other@example.com", contact_status="valid")
    monkeypatch.setattr(api, "_scope", lambda *args: None)
    monkeypatch.setattr(api, "locked_request", lambda *args: row)
    monkeypatch.setattr(outreach, "_get_prospect", lambda *args: prospect)
    monkeypatch.setattr(outreach, "_transition", lambda db, auth, draft, field, value, **kw: setattr(draft, field, value))
    monkeypatch.setattr(outreach, "_log", lambda *args, **kwargs: None)
    decision = api.DecisionBody(decision="approved", content_hash=row.content_hash, confirmed=True)
    with pytest.raises(HTTPException) as error:
        api.record_decision(row.id, decision, auth, db)
    assert error.value.status_code == 409
    prospect.contact_email = draft.recipient_email
    api.record_decision(row.id, decision, auth, db)
    assert row.status == draft.status == "approved"
    assert draft.approved_by_user_id == auth.user_id
    db.commit.assert_called_once()
