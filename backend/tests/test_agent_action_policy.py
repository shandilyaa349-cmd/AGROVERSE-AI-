from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.agent_action_policy import (
    approval_expires_at,
    approval_is_current,
    mcp_review_destination,
    require_approval_action,
)
from app.services.agent_approvals import content_hash, decide


def test_approval_expires_at_boundary():
    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    row = SimpleNamespace(created_at=created, action_type="mcp_call")
    assert approval_expires_at(row) == created + timedelta(hours=24)
    assert approval_is_current(row, created + timedelta(hours=23))
    assert not approval_is_current(row, created + timedelta(hours=24))


def test_unknown_actions_and_missing_dates_fail_closed():
    assert not approval_is_current(SimpleNamespace(action_type="unknown", created_at=datetime.now(timezone.utc)))
    assert not approval_is_current(SimpleNamespace(action_type="mcp_call", created_at=None))
    with pytest.raises(HTTPException) as error:
        require_approval_action("send_anything")
    assert error.value.status_code == 403


@pytest.mark.parametrize("url", ["http://example.org/mcp", "https://user:secret@example.org/mcp",
                                  "https://example.org/mcp?token=secret", "https://example.org/mcp#fragment"])
def test_mcp_destinations_are_safe_to_preview(url):
    with pytest.raises(HTTPException) as error:
        mcp_review_destination(url)
    assert error.value.status_code == 422
    assert mcp_review_destination("https://example.org/mcp") == "https://example.org/mcp"


def test_decision_rejects_expired_or_changed_proposal():
    payload = {"destination": "example"}
    row = SimpleNamespace(action_type="mcp_call", status="pending", payload_json=payload,
                          content_hash=content_hash(payload), created_at=datetime.now(timezone.utc) - timedelta(days=2))
    with pytest.raises(HTTPException) as expired:
        decide(MagicMock(), row, user_id=uuid4(), decision="approved")
    assert expired.value.status_code == 409
    row.created_at = datetime.now(timezone.utc)
    row.payload_json = {"destination": "changed"}
    with pytest.raises(HTTPException) as changed:
        decide(MagicMock(), row, user_id=uuid4(), decision="approved")
    assert changed.value.status_code == 409
