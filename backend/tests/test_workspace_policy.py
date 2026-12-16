from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.workspace_policy import endpoint_permission, enforce_endpoint, grantable, permits


def test_scoped_permissions_and_escalation():
    analyst = SimpleNamespace(role="buyer", workspace_role="research_analyst", is_primary=False)
    owner = SimpleNamespace(role="buyer", workspace_role="owner", is_primary=True)
    assert permits(analyst, "research.run")
    assert not grantable(analyst, "admin")
    assert grantable(owner, "procurement_manager")
    enforce_endpoint(analyst, "/api/v1/agent-memory/preferences", "PUT")
    enforce_endpoint(analyst, "/api/v1/market-workspace", "GET")
    with pytest.raises(HTTPException) as exc:
        enforce_endpoint(analyst, "/api/ask/vault", "POST")
    assert exc.value.status_code == 403
    assert endpoint_permission("/api/v1/orders/123/documents/456", "GET") == "documents.read"
