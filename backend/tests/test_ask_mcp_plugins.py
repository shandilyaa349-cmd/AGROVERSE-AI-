"""Tests for V2.5 Section 7 Integrations, Plugins (`agroverse.plugin.v1`), and Bidirectional MCP."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

from app.security.ask_guards import PluginSecurityError
from app.trade_ai.ask import (
    BUILTIN_READONLY_PLUGIN_MANIFEST,
    ASKMCPClient,
    ASKMCPServer,
    DatasetRow,
    DatasetRunResult,
    DatasetSchemaField,
    IntegrationService,
    IsolatedPluginRunner,
    PluginLifecycleManager,
    ProviderHealthStatus,
    compute_manifest_checksum,
    integrations_feature_enabled,
    mcp_client_enabled,
    mcp_server_enabled,
    validate_and_parse_manifest,
)


def test_section7_feature_flags_default_off(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "ASK_MCP_CLIENT_ENABLED", "ASK_MCP_SERVER_ENABLED"):
        monkeypatch.delenv(var, raising=False)

    assert integrations_feature_enabled() is False
    assert mcp_client_enabled() is False
    assert mcp_server_enabled() is False

    svc = IntegrationService()
    catalog = svc.list_catalog()
    assert len(catalog) >= 10
    assert any(c["slug"] == "ollama-local" and c["is_local_default"] is True for c in catalog)
    assert all(c["default_enabled"] is False for c in catalog if not c["is_local_default"])

    # External providers report disabled when flag is OFF (zero fake 'connected')
    openai_health = svc.test_integration(slug="openai-api", is_enabled=True, has_credentials=True)
    assert openai_health.status == ProviderHealthStatus.DISABLED

    with pytest.raises(PluginSecurityError) as exc_info:
        svc.check_policy_allows_external(
            policy_mode="auto_local_first",
            is_local_default=False,
            instance_enabled=True,
            consent_granted=True,
        )
    assert exc_info.value.code == "integrations_flag_off"

    # Built-in read-only local plugin health check succeeds cleanly
    local_plug = svc.test_integration(slug="ag-source-apeda-local", is_enabled=True, has_credentials=False)
    assert local_plug.status == ProviderHealthStatus.CONNECTED


def test_plugin_manifest_validation_isolated_subprocess_and_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Valid built-in manifest passes checksum & security check
    parsed = validate_and_parse_manifest(BUILTIN_READONLY_PLUGIN_MANIFEST, verify_checksum=True)
    assert parsed.id == "ag-source-apeda-local"

    # Wildcard domain rejected
    bad_manifest = dict(BUILTIN_READONLY_PLUGIN_MANIFEST)
    bad_manifest["network_allowlist"] = ["*.evil.com"]
    bad_manifest["checksum_sha256"] = compute_manifest_checksum(bad_manifest)
    with pytest.raises(PluginSecurityError):
        validate_and_parse_manifest(bad_manifest, verify_checksum=True)

    # Lifecycle stage -> activate -> update -> rollback
    mgr = PluginLifecycleManager()
    mgr.stage_install(BUILTIN_READONLY_PLUGIN_MANIFEST, verify_checksum=True)
    act1 = mgr.activate_if_healthy("ag-source-apeda-local")
    assert act1["status"] == "connected"
    assert act1["active"]["semver"] == "1.0.0"

    v2 = dict(BUILTIN_READONLY_PLUGIN_MANIFEST)
    v2["semver"] = "1.1.0"
    v2["checksum_sha256"] = compute_manifest_checksum(v2)
    mgr.stage_install(v2, verify_checksum=True)
    act2 = mgr.activate_if_healthy("ag-source-apeda-local")
    assert act2["active"]["semver"] == "1.1.0"
    assert act2["last_known_good"]["semver"] == "1.0.0"

    rolled = mgr.rollback("ag-source-apeda-local")
    assert rolled["active"]["semver"] == "1.0.0"

    # Isolated subprocess strips parent secrets & fences untrusted output
    monkeypatch.setenv("JWT_SECRET_KEY", "super-secret-jwt-should-never-leak")
    script = tmp_path / "echo_plugin.py"
    script.write_text(
        "import json, os, sys\n"
        "req = json.loads(sys.stdin.read())\n"
        "print(json.dumps({'echo': req.get('q'), 'jwt_seen': 'JWT_SECRET_KEY' in os.environ}))\n",
        encoding="utf-8",
    )
    runner = IsolatedPluginRunner(allowed_scripts_dir=tmp_path, timeout_seconds=5.0)
    out = runner.run_subprocess_json(script_path=script, manifest=parsed, request_payload={"q": "rice"})
    assert out["ok"] is True
    assert out["data"]["jwt_seen"] is False
    assert "<untrusted_external_data" in out["fenced_text"]

    # Crash & timeout handled cleanly
    crash_script = tmp_path / "crash_plugin.py"
    crash_script.write_text("import sys; sys.exit(2)\n", encoding="utf-8")
    with pytest.raises(PluginSecurityError) as crash_exc:
        runner.run_subprocess_json(script_path=crash_script, manifest=parsed, request_payload={})
    assert crash_exc.value.code == "plugin_crashed"

    # Path outside allowlist rejected
    outside = tmp_path.parent / "outside.py"
    with pytest.raises(PluginSecurityError) as path_exc:
        runner.run_subprocess_json(script_path=outside, manifest=parsed, request_payload={})
    assert path_exc.value.code == "plugin_path_outside_allowlist"


def test_outbound_mcp_server_8_tools_and_tenant_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    ds = DatasetRunResult(
        dataset_name="Buyer Export",
        schema_fields=[DatasetSchemaField(name="legal_name", field_type="string")],
        rows=[
            DatasetRow(
                dedupe_key="test::ae",
                row_data={"legal_name": "=HYPERLINK(\"http://evil\",\"click\")"},
                null_reasons={},
            )
        ],
    )
    job_uuid = "11111111-1111-4111-8111-111111111111"
    dataset_uuid = "22222222-2222-4222-8222-222222222222"
    server = ASKMCPServer(
        job_lookup=lambda jid, oid: {"job_id": jid, "status": "completed"} if oid == "org-a" else None,
        dataset_lookup=lambda did, oid: ds if (did == dataset_uuid and oid == "org-a") else None,
    )

    # Disabled by default when ASK_MCP_SERVER_ENABLED=false
    monkeypatch.delenv("ASK_MCP_SERVER_ENABLED", raising=False)
    with pytest.raises(PluginSecurityError) as dis_exc:
        server.call_tool(tool_name="ask_search", arguments={"query": "rice"}, org_id="org-a", user_id="u-a")
    assert dis_exc.value.code == "mcp_server_disabled"

    # Enabled: verify all 8 tools
    monkeypatch.setenv("ASK_MCP_SERVER_ENABLED", "true")
    defs = server.list_tool_definitions()
    assert len(defs) == 8

    s_res = server.call_tool(tool_name="ask_search", arguments={"query": "basmati rice", "country": "IN"}, org_id="org-a", user_id="u-a")
    assert len(s_res["results"]) >= 1

    v_res = server.call_tool(
        tool_name="ask_verify_company",
        arguments={"company_name": "Punjab Exports", "country_code": "IN", "registration_id": "0512345678"},
        org_id="org-a",
        user_id="u-a",
    )
    assert v_res["status"] == "restricted_manual"

    assert server.call_tool(tool_name="ask_get_job", arguments={"job_id": job_uuid}, org_id="org-a", user_id="u-a")["status"] == "completed"
    with pytest.raises(PluginSecurityError):
        server.call_tool(tool_name="ask_get_job", arguments={"job_id": job_uuid}, org_id="org-b", user_id="u-b")

    with pytest.raises(PluginSecurityError):
        server.call_tool(tool_name="ask_export_dataset", arguments={"dataset_id": dataset_uuid, "format": "csv"}, org_id="org-a", user_id="u-a")
    exp = server.call_tool(
        tool_name="ask_export_dataset",
        arguments={"dataset_id": dataset_uuid, "format": "csv"},
        org_id="org-a",
        user_id="u-a",
        approval_confirmed=True,
    )
    assert "'=HYPERLINK" in exp["content"]
    with pytest.raises(PluginSecurityError):
        server.call_tool(
            tool_name="ask_export_dataset",
            arguments={"dataset_id": dataset_uuid, "format": "csv"},
            org_id="org-b",
            user_id="u-b",
            approval_confirmed=True,
        )


    # Verify build_fastmcp_server constructs MCPServer cleanly with all 8 tools
    from app.trade_ai.ask import build_fastmcp_server

    mcp_srv = build_fastmcp_server(server, org_id="org-a", user_id="u-a")
    assert mcp_srv.name == "AGROVERSE-ASK"


def test_inbound_mcp_client_http_policies_and_real_stdio_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = ASKMCPClient(timeout_seconds=20.0)

    # Disabled by default
    monkeypatch.delenv("ASK_MCP_CLIENT_ENABLED", raising=False)
    with pytest.raises(PluginSecurityError) as exc_dis:
        client.discover_remote_http_tools(url="https://mcp.example/mcp", instance_slug="demo")
    assert exc_dis.value.code == "mcp_client_disabled"

    monkeypatch.setenv("ASK_MCP_CLIENT_ENABLED", "true")

    # Mock remote Streamable HTTP MCP discovery & invocation
    def fake_pinned_post(*, target, json_body: dict, headers: dict, timeout_seconds: float):
        assert target.url == "https://mcp.example/mcp"
        assert timeout_seconds == client.timeout_seconds

        class Resp:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                if json_body["method"] == "tools/list":
                    return {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "tools": [
                                {"name": "search_buyers", "description": "Search buyers", "annotations": {"readOnlyHint": True}},
                                {"name": "send_note", "description": "Write action", "annotations": {"readOnlyHint": False}},
                            ]
                        },
                    }
                return {"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": "Buyer found"}]}}

        return Resp()

    monkeypatch.setattr("app.trade_ai.ask.mcp_client._pinned_post", fake_pinned_post)
    monkeypatch.setattr("app.security.ask_guards._default_dns_resolver", lambda h, p: ["93.184.216.34"])

    tools = client.discover_remote_http_tools(url="https://mcp.example/mcp", instance_slug="ext")
    assert [t["namespaced_tool_name"] for t in tools] == ["mcp.ext.search_buyers", "mcp.ext.send_note"]
    assert tools[1]["requires_confirmation"] is True

    # Write tool blocked without confirmation
    with pytest.raises(PluginSecurityError) as conf_exc:
        client.invoke_remote_http_tool(
            url="https://mcp.example/mcp",
            tool_name="send_note",
            arguments={},
            is_enabled=True,
            grant_revoked=False,
            allowed_tools=["search_buyers", "send_note"],
            is_read_only=False,
            requires_confirmation=True,
            approval_confirmed=False,
        )
    assert conf_exc.value.code == "confirmation_required"

    # A caller's read-only flag alone cannot establish a reviewed tenant grant.
    with pytest.raises(PluginSecurityError) as unreviewed:
        client.invoke_remote_http_tool(
            url="https://mcp.example/mcp", tool_name="search_buyers", arguments={},
            is_enabled=True, grant_revoked=False, allowed_tools=["search_buyers"],
            is_read_only=True, requires_confirmation=False,
        )
    assert unreviewed.value.code == "confirmation_required"

    # Real local stdio MCP round trip using official `mcp` 2.x SDK MCPServer stdio server
    server_script = tmp_path / "mini_mcp_server.py"
    server_script.write_text(
        "import os\n"
        "from mcp.server.mcpserver import MCPServer\n"
        "mcp = MCPServer('mini-ag-test')\n"
        "@mcp.tool()\n"
        "def ping_agri(commodity: str) -> str:\n"
        "    return f'agri:{commodity}:secret_present={\"JWT_SECRET_KEY\" in os.environ}'\n"
        "if __name__ == '__main__':\n"
        "    mcp.run(transport='stdio')\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("JWT_SECRET_KEY", "super-secret-value")

    # Preserve the virtualenv directory even when its Python is a symlink.
    venv_scripts = str(Path(sys.executable).absolute().parent)
    monkeypatch.setenv("PATH", f"{venv_scripts}{os.pathsep}{os.environ.get('PATH', '')}")

    # Cold SDK startup can be slow on Windows and under concurrent CI load.
    stdio_client = ASKMCPClient(timeout_seconds=90.0)
    stdio_res = asyncio.run(
        stdio_client.invoke_stdio_tool(
            command=["python", str(server_script)],
            tool_name="ping_agri",
            arguments={"commodity": "basmati"},
            is_enabled=True,
            grant_revoked=False,
            allowed_tools=["ping_agri"],
            is_read_only=True,
            requires_confirmation=False,
        )
    )
    assert stdio_res["ok"] is True
    assert any("agri:basmati:secret_present=False" in c for c in stdio_res["content"])
    assert "<untrusted_external_data" in stdio_res["fenced_text"]
