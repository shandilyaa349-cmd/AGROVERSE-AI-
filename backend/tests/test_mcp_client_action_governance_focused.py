from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.security.ask_guards import PluginSecurityError
from app.services.agent_approvals import content_hash
from app.trade_ai.ask import mcp_client as module


@pytest.fixture
def local_transport(monkeypatch):
    monkeypatch.setenv("ASK_MCP_CLIENT_ENABLED", "true")
    monkeypatch.setattr(module, "validate_remote_mcp_url", lambda url, **kw: SimpleNamespace(
        url=url, host="mcp.example", resolved_ips=("93.184.216.34",)))
    post = MagicMock()
    post.return_value.json.return_value = {"result": {"content": []}}
    monkeypatch.setattr(module, "_pinned_post", post)
    return post


def invoke(**overrides):
    args = dict(url="https://mcp.example/mcp", tool_name="prospect_search", arguments={"query": "grain"},
                is_enabled=True, grant_revoked=False, allowed_tools=["prospect_search"],
                is_read_only=True, requires_confirmation=False)
    args.update(overrides)
    return module.ASKMCPClient().invoke_remote_http_tool(**args)


def test_endpoint_allowlist_and_explicit_grant_precede_transport(local_transport):
    for overrides, code in [({"network_allowlist": ["evil.example"]}, "domain_not_allowlisted"),
                            ({"allowed_tools": None}, "tool_scope_denied"),
                            ({"grant_revoked": True}, "grant_revoked")]:
        with pytest.raises(PluginSecurityError) as error:
            invoke(**overrides)
        assert error.value.code == code
    local_transport.assert_not_called()
    with pytest.raises(PluginSecurityError) as error:
        invoke(network_allowlist=["example"])
    assert error.value.code == "confirmation_required"
    local_transport.assert_not_called()


def test_confirmation_flag_alone_cannot_authorize_http_or_stdio(local_transport):
    with pytest.raises(PluginSecurityError, match="matching user approval"):
        invoke(is_read_only=False, approval_confirmed=True)
    import asyncio

    with pytest.raises(PluginSecurityError, match="no supported approval contract"):
        asyncio.run(module.ASKMCPClient().invoke_stdio_tool(
            command=["python", "server.py"], tool_name="write", arguments={}, is_enabled=True,
            grant_revoked=False, allowed_tools=["write"], is_read_only=False,
            requires_confirmation=True, approval_confirmed=True))
    local_transport.assert_not_called()


def test_discovery_hints_do_not_default_to_read_only(local_transport):
    local_transport.return_value.json.return_value = {"result": {"tools": [
        {"name": "missing"}, {"name": "string", "annotations": {"readOnlyHint": "true"}},
        {"name": "read", "annotations": {"readOnlyHint": True}},
    ]}}
    tools = module.ASKMCPClient().discover_remote_http_tools(url="https://mcp.example/mcp", instance_slug="test")
    assert [t["server_read_only_hint"] for t in tools] == [False, False, True]
    assert all(not t["is_read_only"] and t["requires_confirmation"] for t in tools)


def test_content_bound_approval_consumed_once_before_call(local_transport, monkeypatch):
    org, request_id, registry_id, instance_id = (uuid4() for _ in range(4))
    schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    registry = SimpleNamespace(id=registry_id, namespaced_tool_name="mcp.test.prospect_search", is_enabled=True,
                               execution_policy="read_only", input_schema_json=schema, output_schema_json={},
                               description="Search")
    instance = SimpleNamespace(id=instance_id, is_enabled=True, config_json={"mcp_url": "https://mcp.example/mcp"})
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"])
    db = MagicMock()
    db.query.return_value.join.return_value.filter.return_value.first.return_value = (registry, instance)
    db.query.return_value.filter_by.return_value.order_by.return_value.first.return_value = grant
    proposal = {"instance_id": str(instance_id), "tool_name": "prospect_search", "arguments": {"query": "grain"},
                "destination": "https://mcp.example/mcp",
                "capability": "read_only", "contract_sha256": content_hash({"input": schema, "output": {},
                "description": "Search", "endpoint": "https://mcp.example/mcp"})}
    from datetime import datetime, timezone

    row = SimpleNamespace(action_type="mcp_call", target_id=str(registry_id), status="approved",
                          created_at=datetime.now(timezone.utc), content_hash=content_hash(proposal))
    monkeypatch.setattr("app.services.agent_approvals.locked_request", lambda *args: row)
    arguments = {"query": "grain"}

    def discover(*args, **kwargs):
        arguments["query"] = "changed after approval"
        return [{"tool_name": "prospect_search", "input_schema": schema, "output_schema": None,
                 "description": "Search"}]

    monkeypatch.setattr(module.ASKMCPClient, "discover_remote_http_tools", discover)
    local_transport.side_effect = lambda **kw: (db.commit.assert_called_once(), local_transport.return_value)[1]
    context = dict(is_read_only=False, approval_confirmed=True, approval_db=db, approval_org_id=org,
                   approval_request_id=request_id, approval_registry_id=registry_id)
    with pytest.raises(HTTPException):
        invoke(arguments={"query": "changed"}, **context)
    local_transport.assert_not_called()
    assert invoke(arguments=arguments, **context)["ok"]
    assert local_transport.call_args.kwargs["json_body"]["params"]["arguments"] == {"query": "grain"}
    assert row.status == "consumed"
    with pytest.raises(HTTPException):
        invoke(**context)
    assert local_transport.call_count == 1


def test_contract_drift_blocks_call(local_transport, monkeypatch):
    monkeypatch.setattr(module, "_reviewed_http_contract", lambda **kw: {
        "input_schema": {}, "output_schema": {}, "description": "old"})
    monkeypatch.setattr(module.ASKMCPClient, "discover_remote_http_tools", lambda *a, **kw: [
        {"tool_name": "prospect_search", "input_schema": {}, "output_schema": None, "description": "changed"}])
    with pytest.raises(PluginSecurityError) as error:
        invoke(is_read_only=False, approval_confirmed=True, approval_db=MagicMock(), approval_org_id=uuid4(),
               approval_request_id=uuid4(), approval_registry_id=uuid4())
    assert error.value.code == "mcp_contract_changed"
    local_transport.assert_not_called()
