"""Synthetic bridge tests. No database or network connections are used."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services import ask_mcp_bridge as bridge


@pytest.fixture
def tenant(monkeypatch):
    org = uuid4()
    inst = SimpleNamespace(
        id=uuid4(), is_enabled=True, config_json={"mcp_url": "https://mcp.example/mcp"}
    )
    cat = SimpleNamespace(slug="sellbird", network_allowlist_json=["mcp.example"])
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"])
    schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    tool = SimpleNamespace(
        id=uuid4(), namespaced_tool_name=f"mcp.sellbird-{str(inst.id)[:8]}.prospect_search",
        execution_policy="read_only", is_read_only=True, requires_confirmation=False,
        is_enabled=True, input_schema_json=schema, output_schema_json={}, description="Search",
    )
    db = MagicMock()
    instances = db.query.return_value.join.return_value.filter.return_value.all
    instances.return_value = [(inst, cat)]
    grants = db.query.return_value.filter.return_value.order_by.return_value.first
    grants.return_value = grant
    tools = db.query.return_value.filter.return_value.all
    tools.return_value = [tool]
    monkeypatch.setattr(bridge, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(bridge, "mcp_client_enabled", lambda: True)
    monkeypatch.setattr(bridge, "_latest_vault_secret_for_instance", lambda *a, **kw: None)
    client = MagicMock()
    client.invoke_remote_http_tool.return_value = {"fenced_text": "synthetic", "result": []}
    return SimpleNamespace(**locals())


def run(t, **overrides):
    args = dict(org_id=t.org, server="sellbird", action="read", query="grain", mcp_client=t.client)
    args.update(overrides)
    return bridge.execute_tenant_mcp_step(t.db, **args)


def test_reviewed_read_passes_tenant_context(tenant):
    t = tenant
    assert run(t)["status"] == "completed"
    call = t.client.invoke_remote_http_tool.call_args.kwargs
    assert call["approval_db"] is t.db
    assert call["approval_org_id"] == t.org
    assert call["approval_registry_id"] == t.tool.id
    assert call["allowed_tools"] == ["prospect_search"]
    assert call["arguments"] == {"query": "grain"}
    assert call["is_read_only"] is True
    assert call["requires_confirmation"] is False
    assert call["approval_confirmed"] is False
    assert call["require_enabled_flag"] is True
    filters = tenant.db.query.return_value.filter.call_args_list
    grant_filter = " ".join(str(expression) for expression in filters[0].args)
    tool_filter = " ".join(str(expression) for expression in filters[1].args)
    assert "integration_grants.organization_id" in grant_filter
    assert "integration_grants.instance_id" in grant_filter
    assert "integration_grants.revoked_at IS NULL" in grant_filter
    assert "integration_tool_registry.organization_id" in tool_filter
    assert "integration_tool_registry.instance_id" in tool_filter


@pytest.mark.parametrize("action", ["write", "write_or_draft", "READ", ""])
def test_writes_never_use_confirmation_flag(tenant, action):
    assert run(tenant, action=action, approval_confirmed=True)["status"] == "blocked"
    tenant.client.invoke_remote_http_tool.assert_not_called()
    tenant.db.query.assert_not_called()


@pytest.mark.parametrize("case", [
    "missing_grant", "wrong_grant", "wrong_policy", "duplicate_tool", "missing_instance",
    "ambiguous_instance", "bad_destination", "blank_query", "long_query", "payload", "file",
    "confirmation_required", "not_read_only",
])
def test_unreviewed_or_unscoped_requests_do_not_invoke(tenant, case):
    t = tenant
    overrides = {}
    if case == "missing_grant":
        t.grants.return_value = None
    elif case == "wrong_grant":
        t.grant.allowed_tools_json = ["mcp.other.prospect_search"]
    elif case == "wrong_policy":
        t.tool.execution_policy = "blocked"
    elif case == "confirmation_required":
        t.tool.requires_confirmation = True
    elif case == "not_read_only":
        t.tool.is_read_only = False
    elif case == "duplicate_tool":
        t.tools.return_value = [t.tool, t.tool]
    elif case == "missing_instance":
        t.instances.return_value = []
    elif case == "ambiguous_instance":
        t.instances.return_value = [(t.inst, t.cat), (t.inst, t.cat)]
    elif case == "bad_destination":
        t.cat.network_allowlist_json = ["other.example"]
    elif case == "blank_query":
        overrides["query"] = "  "
    elif case == "long_query":
        overrides["query"] = "a" * 2001
    elif case == "payload":
        overrides["payload"] = {"action": "send"}
    elif case == "file":
        overrides["file_id"] = "synthetic"
    assert not run(t, **overrides)["executed"]
    t.client.invoke_remote_http_tool.assert_not_called()


@pytest.mark.parametrize("drift", [False, True])
def test_real_client_with_synthetic_transport(tenant, monkeypatch, drift):
    from app.trade_ai.ask import mcp_client

    t = tenant
    monkeypatch.setenv("ASK_MCP_CLIENT_ENABLED", "true")
    monkeypatch.setattr(mcp_client, "validate_remote_mcp_url", lambda url, **kw: SimpleNamespace(
        url=url, host="mcp.example", resolved_ips=("93.184.216.34",),
    ))
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **kw: pytest.fail("Unexpected DNS lookup"))
    calls = []

    def post(*, json_body, **kwargs):
        calls.append(json_body["method"])
        if json_body["method"] == "tools/list":
            result = {"tools": [{
                "name": "prospect_search", "description": "Changed" if drift else "Search",
                "inputSchema": t.schema,
            }]}
        else:
            result = {"content": []}
        response = MagicMock()
        response.json.return_value = {"result": result}
        return response

    monkeypatch.setattr(mcp_client, "_pinned_post", post)

    def query(*entities):
        q = MagicMock()
        if entities == (bridge.IntegrationInstance, bridge.IntegrationCatalog):
            q.join.return_value.filter.return_value.all.return_value = [(t.inst, t.cat)]
        elif entities == (bridge.IntegrationToolRegistry, bridge.IntegrationInstance):
            q.join.return_value.filter.return_value.first.return_value = (t.tool, t.inst)
        elif entities == (bridge.IntegrationGrant,):
            q.filter.return_value.order_by.return_value.first.return_value = t.grant
            q.filter_by.return_value.order_by.return_value.first.return_value = t.grant
        elif entities == (bridge.IntegrationToolRegistry,):
            q.filter.return_value.all.return_value = [t.tool]
        else:
            pytest.fail("Unexpected database query")
        return q

    t.db.query.side_effect = query
    result = run(t, mcp_client=mcp_client.ASKMCPClient())
    assert result["executed"] is not drift
    assert calls == (["tools/list"] if drift else ["tools/list", "tools/call"])
