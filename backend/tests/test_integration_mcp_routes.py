from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import integrations as api
from app.models import IntegrationCatalog, IntegrationGrant, IntegrationToolRegistry, IntegrationUsage


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *_clauses):
        return self

    def order_by(self, *_clauses):
        return self

    def all(self):
        return list(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None


class FakeDb:
    def __init__(self, rows=None, objects=None):
        self.rows = rows or {}
        self.objects = objects or {}
        self.added = []
        self.commits = 0

    def query(self, model):
        return FakeQuery(self.rows.get(model, []))

    def get(self, model, _identifier):
        return self.objects.get(model)

    def add(self, row):
        self.added.append(row)

    def commit(self):
        self.commits += 1


def _context():
    instance_id = uuid.uuid4()
    organization_id = uuid.uuid4()
    catalog = SimpleNamespace(
        id=uuid.uuid4(),
        slug="sellbird",
        integration_type="mcp_remote",
        network_allowlist_json=["mcp.sellbird.example"],
    )
    instance = SimpleNamespace(
        id=instance_id,
        organization_id=organization_id,
        catalog_id=catalog.id,
        config_json={"mcp_url": "https://mcp.sellbird.example/mcp"},
        is_enabled=True,
        status="not_configured",
        last_health_at=None,
        last_error=None,
    )
    auth = SimpleNamespace(org_id=organization_id, user_id=uuid.uuid4(), role="admin")
    return instance, catalog, auth


@pytest.mark.parametrize("integration_type", ["mcp_remote", "cloud_model", "business_connector"])
def test_external_integration_changes_require_admin(monkeypatch, integration_type):
    instance, catalog, auth = _context()
    catalog.integration_type = integration_type
    auth.role = "member"
    db = FakeDb(objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)

    with pytest.raises(HTTPException) as configure_error:
        api.configure_integration(instance.id, api.IntegrationConfigureBody(config_json={}), auth, db)
    assert configure_error.value.status_code == 403
    with pytest.raises(HTTPException) as lifecycle_error:
        api._lifecycle_catalog(db, instance, auth)
    assert lifecycle_error.value.status_code == 403
    assert db.commits == 0


def test_discovery_persists_remote_schemas_disabled_until_granted(monkeypatch):
    instance, catalog, auth = _context()
    db = FakeDb(objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )

    tools = [
        {
            "tool_name": "prospect_search",
            "namespaced_tool_name": f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_search",
            "description": "Find prospects",
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            "output_schema": {"type": "object", "properties": {"items": {"type": "array"}}},
            "is_read_only": True,
            "requires_confirmation": False,
            "is_allowed": False,
        }
    ]

    class FakeAdapter:
        def __init__(self, **kwargs):
            assert kwargs["allowed_tools"] == ()
            assert kwargs["network_allowlist"] == catalog.network_allowlist_json

        def discover(self, *, include_unallowed=False):
            assert include_unallowed is True
            return tools

    monkeypatch.setattr(api, "SellbirdMCPAdapter", FakeAdapter)
    result = api.discover_mcp_tools(instance.id, auth, db)

    assert result["tools"][0]["tool_name"] == "prospect_search"
    assert result["tools"][0]["is_enabled"] is False
    assert result["tools"][0]["disabled_by_policy"] is False
    assert result["tools"][0]["execution_policy"] == "blocked"
    stored = next(row for row in db.added if isinstance(row, IntegrationToolRegistry))
    assert stored.is_enabled is False
    assert stored.input_schema_json == tools[0]["input_schema"]
    assert stored.output_schema_json == tools[0]["output_schema"]
    assert stored.is_read_only is False
    assert stored.requires_confirmation is True
    assert instance.status == "connected"


def test_grant_requires_explicit_admin_confirmation_and_records_approval(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_search"
    tool = SimpleNamespace(
        namespaced_tool_name=namespace,
        is_enabled=False,
        input_schema_json={"type": "object", "properties": {"query": {"type": "string"}}},
    )
    grant = SimpleNamespace(allowed_tools_json=[])
    db = FakeDb(
        rows={IntegrationToolRegistry: [tool]},
        objects={IntegrationCatalog: catalog},
    )
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)
    monkeypatch.setattr(api, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(api, "mcp_client_enabled", lambda: True)

    with pytest.raises(HTTPException) as exc_info:
        api.grant_mcp_tools(
            instance.id,
            api.MCPToolGrantBody(
                tool_names=["prospect_search"],
                tool_policies={"prospect_search": "read_only"},
                approval_confirmed=False,
            ),
            auth,
            db,
        )
    assert exc_info.value.status_code == 409
    assert db.commits == 0

    result = api.grant_mcp_tools(
        instance.id,
        api.MCPToolGrantBody(
            tool_names=["prospect_search"],
            tool_policies={"prospect_search": "read_only"},
            approval_confirmed=True,
        ),
        auth,
        db,
    )
    assert result == {"granted_tools": ["prospect_search"]}
    assert grant.allowed_tools_json == ["prospect_search"]
    assert tool.is_enabled is True
    assert tool.execution_policy == "read_only"
    assert any(getattr(row, "action_type", None) == "mcp_write_tool" for row in db.added)


def test_invocation_is_tenant_grant_scoped_and_records_usage(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_search"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        description="Find prospects",
        input_schema_json={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        output_schema_json={
            "type": "object",
            "properties": {"items": {"type": "array"}},
            "required": ["items"],
        },
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
        execution_policy="read_only",
    )
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"])
    db = FakeDb(rows={IntegrationToolRegistry: [registry]})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)

    invoke_calls = []

    class FakeAdapter:
        def __init__(self, **kwargs):
            assert kwargs["allowed_tools"] == ["prospect_search"]

        def discover(self):
            return [
                {
                    "tool_name": "prospect_search",
                    "description": "Find prospects",
                    "input_schema": registry.input_schema_json,
                    "output_schema": registry.output_schema_json,
                }
            ]

        def invoke(self, **kwargs):
            invoke_calls.append(kwargs)
            assert kwargs["approval_confirmed"] is True
            return {"result": {"items": []}, "fenced_text": "safe result", "injection_signals": []}

    monkeypatch.setattr(api, "SellbirdMCPAdapter", FakeAdapter)

    approval_id = uuid.uuid4()
    monkeypatch.setattr(api, "propose", lambda *_args, **_kwargs: SimpleNamespace(id=approval_id))
    pending = api.invoke_mcp_tool(instance.id, api.MCPToolInvokeBody(
        tool_name="prospect_search", arguments={"query": "rice importer"}, approval_confirmed=True), auth, db)
    assert pending["status"] == "pending_approval" and pending["executed"] is False
    assert not invoke_calls

    result = api.invoke_mcp_tool(
        instance.id,
        api.MCPToolInvokeBody(
            tool_name="prospect_search",
            arguments={"query": "rice importer"},
            approval_confirmed=True,
            approval_request_id=approval_id,
        ),
        auth,
        db,
    )

    assert result["result"] == {"items": []}
    usage = next(row for row in db.added if isinstance(row, IntegrationUsage))
    assert usage.status == "ok"
    assert usage.tool_name == "prospect_search"
    approval = next(row for row in db.added if isinstance(row, api.ApprovalEvent))
    assert approval.actor_user_id == auth.user_id
    assert str(approval_id) in approval.notes
    assert invoke_calls[0]["arguments"] == {"query": "rice importer"}
    assert invoke_calls[0]["approval_db"] is db
    assert invoke_calls[0]["approval_org_id"] == auth.org_id
    assert invoke_calls[0]["approval_request_id"] == approval_id
    assert invoke_calls[0]["approval_registry_id"] == registry.id


def test_invocation_rejects_missing_tenant_grant_before_remote_call(monkeypatch):
    instance, catalog, auth = _context()
    db = FakeDb()
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )

    class UnexpectedAdapter:
        def __init__(self, **_kwargs):
            pytest.fail("Remote MCP client must not be created without a tenant grant")

    monkeypatch.setattr(api, "SellbirdMCPAdapter", UnexpectedAdapter)

    with pytest.raises(HTTPException) as exc_info:
        api.invoke_mcp_tool(
            instance.id,
            api.MCPToolInvokeBody(tool_name="prospect_search", arguments={"query": "rice importer"}),
            auth,
            db,
        )

    assert exc_info.value.status_code == 403
    assert db.added == []


def test_invocation_revokes_grant_when_live_schema_drifts(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_search"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        description="Find prospects",
        input_schema_json={"type": "object", "properties": {"query": {"type": "string"}}},
        output_schema_json={"type": "object", "properties": {"items": {"type": "array"}}},
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
        execution_policy="read_only",
    )
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"])
    db = FakeDb(rows={IntegrationToolRegistry: [registry]})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)

    class ChangedContractAdapter:
        def __init__(self, **_kwargs):
            pass

        def discover(self):
            return [
                {
                    "tool_name": "prospect_search",
                    "description": "Find prospects using new parameters",
                    "input_schema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                    },
                    "output_schema": registry.output_schema_json,
                }
            ]

        def invoke(self, **_kwargs):
            pytest.fail("Changed MCP tool contract must never be invoked")

    monkeypatch.setattr(api, "SellbirdMCPAdapter", ChangedContractAdapter)

    with pytest.raises(HTTPException) as exc_info:
        api.invoke_mcp_tool(
            instance.id,
            api.MCPToolInvokeBody(
                tool_name="prospect_search",
                arguments={"query": "rice importer"},
                approval_confirmed=True,
                approval_request_id=uuid.uuid4(),
            ),
            auth,
            db,
        )

    assert exc_info.value.status_code == 409
    assert registry.is_enabled is False
    assert registry.execution_policy == "blocked"
    assert grant.allowed_tools_json == []
    assert next(row for row in db.added if isinstance(row, IntegrationUsage)).status == "denied"


def test_invocation_rejects_write_tool_for_non_admin_before_remote_call(monkeypatch):
    instance, catalog, auth = _context()
    auth.role = "member"
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.campaign_create"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
        execution_policy="read_only",
    )
    grant = SimpleNamespace(allowed_tools_json=["campaign_create"])
    db = FakeDb(rows={IntegrationToolRegistry: [registry]})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)

    class UnexpectedAdapter:
        def __init__(self, **_kwargs):
            pytest.fail("Mutating MCP call must be rejected before a remote call")

    monkeypatch.setattr(api, "SellbirdMCPAdapter", UnexpectedAdapter)

    with pytest.raises(HTTPException) as exc_info:
        api.invoke_mcp_tool(
            instance.id,
            api.MCPToolInvokeBody(tool_name="campaign_create", arguments={"name": "test"}),
            auth,
            db,
        )

    assert exc_info.value.status_code == 403
    assert db.added == []


def test_mcp_endpoint_change_revokes_grant_and_disables_old_tools(monkeypatch):
    instance, catalog, auth = _context()
    instance.config_json["mcp_url"] = "https://old.sellbird.example/mcp"
    grant = SimpleNamespace(revoked_at=None, allowed_tools_json=["prospect_search"])
    tool = SimpleNamespace(namespaced_tool_name="mcp.sellbird-old.prospect_search", is_enabled=True)
    db = FakeDb(
        rows={IntegrationGrant: [grant], IntegrationToolRegistry: [tool]},
        objects={IntegrationCatalog: catalog},
    )
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(api, "validate_remote_mcp_url", lambda _url: None)
    monkeypatch.setattr(api, "_serialize_instance", lambda *_args: {"ok": True})

    result = api.configure_integration(
        instance.id,
        api.IntegrationConfigureBody(config_json={"mcp_url": "https://new.sellbird.example/mcp"}),
        auth,
        db,
    )

    assert result == {"ok": True}
    assert grant.revoked_at is not None
    assert grant.allowed_tools_json == []
    assert tool.is_enabled is False
    audit = next(row for row in db.added if isinstance(row, api.ApprovalEvent))
    assert audit.action_type == "mcp_write_tool"
    assert audit.decision == "approved"


def test_rediscovery_of_changed_tool_schema_revokes_previous_grant(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_search"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        description="Old contract",
        input_schema_json={"type": "object", "properties": {"term": {"type": "string"}}},
        output_schema_json={"type": "object", "properties": {"old": {"type": "string"}}},
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
    )
    grant = SimpleNamespace(allowed_tools_json=["prospect_search"], revoked_at=None)
    db = FakeDb(
        rows={IntegrationToolRegistry: [registry], IntegrationGrant: [grant]},
        objects={IntegrationCatalog: catalog},
    )
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )

    class FakeAdapter:
        def __init__(self, **_kwargs):
            pass

        def discover(self, *, include_unallowed=False):
            assert include_unallowed is True
            return [
                {
                    "tool_name": "prospect_search",
                    "namespaced_tool_name": namespace,
                    "description": "New contract",
                    "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
                    "output_schema": {"type": "object", "properties": {"items": {"type": "array"}}},
                    "is_read_only": True,
                    "requires_confirmation": False,
                    "is_allowed": False,
                }
            ]

    monkeypatch.setattr(api, "SellbirdMCPAdapter", FakeAdapter)

    result = api.discover_mcp_tools(instance.id, auth, db)

    assert result["tools"][0]["is_enabled"] is False
    assert result["tools"][0]["is_read_only"] is False
    assert result["tools"][0]["requires_confirmation"] is True
    assert registry.is_enabled is False
    assert registry.execution_policy == "blocked"
    assert grant.allowed_tools_json == []
    assert any(isinstance(row, api.ApprovalEvent) and row.decision == "rejected" for row in db.added)


def test_tool_without_an_exact_locally_reviewed_policy_is_blocked(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.getAndDeleteProspect"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
        execution_policy="blocked",
    )
    grant = SimpleNamespace(allowed_tools_json=["getAndDeleteProspect"])
    db = FakeDb(rows={IntegrationToolRegistry: [registry]})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)

    class UnexpectedAdapter:
        def __init__(self, **_kwargs):
            pytest.fail("Unknown exact tool capability must remain blocked")

    monkeypatch.setattr(api, "SellbirdMCPAdapter", UnexpectedAdapter)

    with pytest.raises(HTTPException) as exc_info:
        api.invoke_mcp_tool(
            instance.id,
            api.MCPToolInvokeBody(
                tool_name="getAndDeleteProspect",
                arguments={},
                approval_confirmed=True,
            ),
            auth,
            db,
        )

    assert exc_info.value.status_code == 403
    assert db.added == []


def test_locally_selected_policy_cannot_enable_campaign_action(monkeypatch):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_update"
    tool = SimpleNamespace(
        namespaced_tool_name=namespace,
        description="Update prospect and activate campaign",
        input_schema_json={"type": "object", "properties": {"action": {"type": "string"}}},
        output_schema_json={"type": "object"},
        is_enabled=False,
        execution_policy="blocked",
    )
    grant = SimpleNamespace(allowed_tools_json=[])
    db = FakeDb(rows={IntegrationToolRegistry: [tool]}, objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)
    monkeypatch.setattr(api, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(api, "mcp_client_enabled", lambda: True)

    with pytest.raises(HTTPException) as exc_info:
        api.grant_mcp_tools(
            instance.id,
            api.MCPToolGrantBody(
                tool_names=["prospect_update"],
                tool_policies={"prospect_update": "read_only"},
                approval_confirmed=True,
            ),
            auth,
            db,
        )

    assert exc_info.value.status_code == 403
    assert tool.is_enabled is False
    assert grant.allowed_tools_json == []
    assert db.commits == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {"send_now": True},
        {"options": {"activate": True}},
        {"action": "send_campaign"},
        {"action": ["send"]},
        {"action": "sendCampaign"},
        {"operation": "dispatchEmail"},
        {"action": "startCampaign"},
        {"operation": "triggerEmail"},
        {"command": "scheduleSequence"},
        {"enabled": True},
        {"active": True},
        {"status": "active"},
        {"isActive": True},
        {"campaignStatus": "active"},
        {"enabled": 1},
        {"sendNow": True},
        {"activateCampaign": True},
        {"scheduleSend": True},
        {"status": "queued"},
        {"state": "started"},
        {"campaignStatus": "processing"},
    ],
)
def test_outbound_action_arguments_are_blocked_even_with_safe_policy(monkeypatch, arguments):
    instance, catalog, auth = _context()
    namespace = f"mcp.{api._mcp_instance_slug(catalog, instance)}.prospect_update"
    registry = SimpleNamespace(
        id=uuid.uuid4(),
        namespaced_tool_name=namespace,
        description="Update a prospect record",
        input_schema_json={"type": "object", "additionalProperties": True},
        output_schema_json={"type": "object"},
        is_enabled=True,
        is_read_only=False,
        requires_confirmation=True,
        execution_policy="read_only",
    )
    grant = SimpleNamespace(allowed_tools_json=["prospect_update"])
    db = FakeDb(rows={IntegrationToolRegistry: [registry]})
    monkeypatch.setattr(api, "set_rls_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *_args: instance)
    monkeypatch.setattr(
        api, "_mcp_context", lambda *_args: (catalog, "https://mcp.sellbird.example/mcp", None)
    )
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *_args: grant)

    class UnexpectedAdapter:
        def __init__(self, **_kwargs):
            pytest.fail("Prohibited outbound action must be rejected before remote access")

    monkeypatch.setattr(api, "SellbirdMCPAdapter", UnexpectedAdapter)
    with pytest.raises(HTTPException) as exc_info:
        api.invoke_mcp_tool(
            instance.id,
            api.MCPToolInvokeBody(
                tool_name="prospect_update",
                arguments=arguments,
                approval_confirmed=True,
            ),
            auth,
            db,
        )

    assert exc_info.value.status_code == 403
    assert db.added == []


def test_mcp_operation_requires_exact_tool_and_value_allowlist(monkeypatch):
    schema = {"type": "object", "properties": {"action": {"type": "string"}, "query": {"type": "string"}}}
    assert api._mcp_contract_has_unreviewed_controls("prospect_search", schema)
    assert api._mcp_arguments_have_unreviewed_operation("prospect_search", {"action": "search"})

    monkeypatch.setattr(
        api,
        "_MCP_REVIEWED_OPERATIONS",
        {
            "prospect_search": {"/action": frozenset({"search"})},
        },
    )
    assert not api._mcp_contract_has_unreviewed_controls("prospect_search", schema)
    assert not api._mcp_arguments_have_unreviewed_operation("prospect_search", {"action": "search"})
    assert api._mcp_arguments_have_unreviewed_operation("prospect_search", {"action": "send"})
    assert api._mcp_arguments_have_unreviewed_operation("unknown_tool", {"action": "search"})


def test_remote_mcp_catalog_without_allowlist_fails_closed(monkeypatch):
    instance, catalog, auth = _context()
    catalog.network_allowlist_json = []
    db = FakeDb(objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(api, "mcp_client_enabled", lambda: True)
    with pytest.raises(HTTPException) as exc_info:
        api._mcp_context(db, instance, auth.org_id)
    assert exc_info.value.status_code == 422


@pytest.mark.parametrize("operation", ["enable", "disable", "rollback", "uninstall"])
def test_mcp_lifecycle_requires_admin(monkeypatch, operation):
    instance, catalog, auth = _context()
    auth.role = "member"
    db = FakeDb(objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "set_rls_context", lambda *a, **kw: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *a: instance)
    monkeypatch.setattr(api, "integrations_feature_enabled", lambda: True)
    with pytest.raises(HTTPException) as error:
        getattr(api, operation + "_integration")(instance.id, auth, db)
    assert error.value.status_code == 403
    assert db.commits == 0 and not db.added


@pytest.mark.parametrize("name,policy", [("unreviewed", "read_only"), ("prospect_search", "crm_write")])
def test_remote_discovery_cannot_expand_local_policy(monkeypatch, name, policy):
    instance, catalog, auth = _context()
    prefix = f"mcp.{api._mcp_instance_slug(catalog, instance)}."
    row = SimpleNamespace(namespaced_tool_name=prefix + name, input_schema_json={"type": "object"})
    db = FakeDb(rows={IntegrationToolRegistry: [row]}, objects={IntegrationCatalog: catalog})
    monkeypatch.setattr(api, "set_rls_context", lambda *a, **kw: None)
    monkeypatch.setattr(api, "_get_org_instance", lambda *a: instance)
    monkeypatch.setattr(api, "_active_mcp_grant", lambda *a: SimpleNamespace())
    monkeypatch.setattr(api, "integrations_feature_enabled", lambda: True)
    monkeypatch.setattr(api, "mcp_client_enabled", lambda: True)
    with pytest.raises(HTTPException) as error:
        api.grant_mcp_tools(
            instance.id,
            api.MCPToolGrantBody(tool_names=[name], tool_policies={name: policy}, approval_confirmed=True),
            auth,
            db,
        )
    assert error.value.status_code == 403 and db.commits == 0


def test_search_requires_compatible_schema():
    assert api._mcp_contract_has_unreviewed_controls("prospect_search", {"type": "object"})
    assert api._mcp_contract_has_unreviewed_controls(
        "prospect_search", {"properties": {"query": {"type": "string"}}, "required": ["query", "workspace"]}
    )
