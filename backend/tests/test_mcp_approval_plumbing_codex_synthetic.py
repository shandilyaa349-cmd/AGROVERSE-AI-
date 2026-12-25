"""Offline synthetic MCP approval plumbing checks. No services or databases."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1 import integrations as api
from app.models import (
    AgentApprovalRequest,
    IntegrationCatalog,
    IntegrationGrant,
    IntegrationInstance,
    IntegrationToolRegistry,
)
from app.security.ask_guards import PluginSecurityError
from app.services import agent_approvals
from app.services import ask_mcp_bridge as bridge
from app.services.sellbird_mcp import SellbirdMCPAdapter
from app.trade_ai.ask import mcp_client


@pytest.fixture
def synthetic(monkeypatch):
    org, other_org, request_id = uuid4(), uuid4(), uuid4()
    endpoint = "https://mcp.example/mcp"
    inst = SimpleNamespace(id=uuid4(), organization_id=org, is_enabled=True,
                           config_json={"mcp_url": endpoint})
    schema = {"type": "object", "properties": {"query": {"type": "string"}},
              "required": ["query"], "additionalProperties": False}
    tool = SimpleNamespace(id=uuid4(), instance_id=inst.id, organization_id=org,
                           namespaced_tool_name=f"mcp.synthetic-{str(inst.id)[:8]}.prospect_search", is_enabled=True,
                           execution_policy="read_only", is_read_only=True, requires_confirmation=False,
                           input_schema_json=schema, output_schema_json={}, description="Search")
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"])
    args = {"query": "synthetic grain"}
    payload = api._mcp_proposal_payload(inst, tool, "prospect_search", args, endpoint)
    approval = SimpleNamespace(id=request_id, organization_id=org, action_type="mcp_call",
                               target_id=str(tool.id), content_hash=agent_approvals.content_hash(payload),
                               status="approved", created_at=datetime.now(timezone.utc))
    db = MagicMock()

    def query(*entities):
        q = MagicMock()
        if entities == (IntegrationToolRegistry, IntegrationInstance):
            def registry_filter(*conditions):
                values = {(c.left.table.name, c.left.key): c.right.value for c in conditions}
                valid = (values.get(("integration_tool_registry", "id")) == tool.id
                         and values.get(("integration_tool_registry", "organization_id")) == org
                         and values.get(("integration_instances", "organization_id")) == org)
                result = MagicMock()
                result.first.return_value = (tool, inst) if valid else None
                return result
            q.join.return_value.filter.side_effect = registry_filter
        elif entities == (IntegrationGrant,):
            q.filter_by.return_value.order_by.return_value.first.return_value = grant
        elif entities == (AgentApprovalRequest,):
            def scoped(**kwargs):
                locked = MagicMock()
                locked.with_for_update.return_value.first.return_value = (
                    approval if kwargs == {"organization_id": org, "id": request_id} else None
                )
                return locked
            q.filter_by.side_effect = scoped
        else:
            pytest.fail(f"Unexpected query: {entities}")
        return q

    db.query.side_effect = query
    monkeypatch.setenv("ASK_MCP_CLIENT_ENABLED", "true")
    monkeypatch.setattr(mcp_client, "validate_remote_mcp_url", lambda url, **kw: SimpleNamespace(
        url=url, host="mcp.example", resolved_ips=("192.0.2.1",)))
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **kw: pytest.fail("Unexpected DNS"))
    calls = []

    def post(*, json_body, **kw):
        calls.append(json_body)
        result = ({"tools": [{"name": "prospect_search", "description": "Search", "inputSchema": schema}]}
                  if json_body["method"] == "tools/list" else {"content": []})
        response = MagicMock()
        response.json.return_value = {"result": result}
        return response

    monkeypatch.setattr(mcp_client, "_pinned_post", post)
    adapter = SellbirdMCPAdapter(endpoint=endpoint, instance_slug="synthetic", allowed_tools=["prospect_search"],
                                 network_allowlist=["mcp.example"])
    adapter.discover()

    def invoke(**overrides):
        kw = dict(tool_name="prospect_search", arguments=args, approval_confirmed=True,
                  approval_db=db, approval_org_id=org, approval_request_id=request_id,
                  approval_registry_id=tool.id)
        kw.update(overrides)
        return adapter.invoke(**kw)

    return SimpleNamespace(**locals())


def test_api_payload_consumed_once_through_adapter_and_client(synthetic):
    s = synthetic
    assert s.invoke()["ok"] is True
    assert s.approval.status == "consumed"
    s.db.commit.assert_called_once()
    with pytest.raises(HTTPException) as exc:
        s.invoke()
    assert exc.value.status_code == 409
    assert [c["method"] for c in s.calls].count("tools/call") == 1


def test_cross_tenant_approval_denied(synthetic):
    s = synthetic
    with pytest.raises(HTTPException) as exc:
        s.invoke(approval_request_id=uuid4())
    assert exc.value.status_code == 404
    with pytest.raises(PluginSecurityError) as exc:
        s.invoke(approval_org_id=s.other_org)
    assert exc.value.code == "approval_context_invalid"
    assert s.approval.status == "approved"
    assert not any(c["method"] == "tools/call" for c in s.calls)


def test_api_proposal_and_execution_use_same_payload(synthetic, monkeypatch):
    s = synthetic
    cat = SimpleNamespace(slug="synthetic", network_allowlist_json=["mcp.example"])
    auth = SimpleNamespace(org_id=s.org, user_id=uuid4(), role="admin")
    monkeypatch.setattr(api, "set_rls_context", lambda *a, **kw: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *a: s.inst)
    monkeypatch.setattr(api, "_mcp_context", lambda *a: (cat, s.endpoint, None))
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *a: s.grant)
    original_query = s.db.query.side_effect

    def query(*entities):
        if entities == (IntegrationToolRegistry,):
            q = MagicMock()
            q.filter.return_value.first.return_value = s.tool
            return q
        return original_query(*entities)

    s.db.query.side_effect = query
    propose = MagicMock(return_value=SimpleNamespace(id=s.request_id))
    monkeypatch.setattr(api, "propose", propose)
    body = api.MCPToolInvokeBody(tool_name="prospect_search", arguments=s.args, approval_confirmed=True)
    response = api.invoke_mcp_tool(s.inst.id, body, auth, s.db)
    assert response["status"] == "pending_approval"
    assert propose.call_args.kwargs["payload"] == s.payload
    assert propose.call_args.kwargs["target"] == str(s.tool.id)
    assert not any(c["method"] == "tools/call" for c in s.calls)
    body.approval_request_id = s.request_id
    result = api.invoke_mcp_tool(s.inst.id, body, auth, s.db)
    assert result["tool_name"] == "prospect_search"
    assert s.approval.status == "consumed"
    assert [c["method"] for c in s.calls].count("tools/call") == 1


def test_changed_arguments_and_missing_context_denied(synthetic):
    s = synthetic
    with pytest.raises(HTTPException) as exc:
        s.invoke(arguments={"query": "different synthetic query"})
    assert exc.value.status_code == 409
    with pytest.raises(PluginSecurityError):
        s.invoke(approval_request_id=None)
    assert s.approval.status == "approved"
    assert not any(c["method"] == "tools/call" for c in s.calls)


def test_bridge_uses_reviewed_read_grant_without_per_call_approval(synthetic, monkeypatch):
    """Document the separate automatic read path for review."""
    s = synthetic
    cat = SimpleNamespace(slug="synthetic", network_allowlist_json=["mcp.example"])
    monkeypatch.setattr(bridge, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(bridge, "_latest_vault_secret_for_instance", lambda *a, **kw: None)
    original_query = s.db.query.side_effect

    def query(*entities):
        q = MagicMock()
        if entities == (IntegrationInstance, IntegrationCatalog):
            q.join.return_value.filter.return_value.all.return_value = [(s.inst, cat)]
        elif entities == (IntegrationToolRegistry,):
            q.filter.return_value.all.return_value = [s.tool]
        elif entities == (IntegrationGrant,):
            q.filter.return_value.order_by.return_value.first.return_value = s.grant
            q.filter_by.return_value.order_by.return_value.first.return_value = s.grant
        else:
            return original_query(*entities)
        return q

    s.db.query.side_effect = query
    result = bridge.execute_tenant_mcp_step(s.db, org_id=s.org, server="synthetic", action="read",
                                            query="synthetic grain", mcp_client=mcp_client.ASKMCPClient())
    assert result["executed"] is True
    assert s.approval.status == "approved"
    s.db.commit.assert_not_called()
    assert [c["method"] for c in s.calls].count("tools/call") == 1
