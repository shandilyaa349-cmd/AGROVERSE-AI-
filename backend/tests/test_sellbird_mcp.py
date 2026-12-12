from __future__ import annotations

from app.security.ask_guards import PluginSecurityError
from app.services.sellbird_mcp import SellbirdMCPAdapter


class FakeMCPClient:
    def __init__(self):
        self.calls = []

    def discover_remote_http_tools(self, **_kwargs):
        return [{
            "tool_name": "prospect_search",
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {"items": {"type": "array"}},
                "required": ["items"],
            },
            "is_read_only": True,
            "requires_confirmation": False,
        }]

    def invoke_remote_http_tool(self, **kwargs):
        self.calls.append(kwargs)
        return {"ok": True, "result": {"items": []}}


def test_sellbird_contract_discovery_and_safe_read_only_call():
    client = FakeMCPClient()
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )

    tools = adapter.discover()
    result = adapter.invoke(tool_name="prospect_search", arguments={"query": "rice importer"})

    assert [tool["tool_name"] for tool in tools] == ["prospect_search"]
    assert result["result"] == {"items": []}
    assert client.calls[0]["allowed_tools"] == ("prospect_search",)
    assert client.calls[0]["is_read_only"] is True


def test_sellbird_adapter_rejects_missing_required_input_before_call():
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=FakeMCPClient(),
    )
    adapter.discover()
    try:
        adapter.invoke(tool_name="prospect_search", arguments={})
    except PluginSecurityError as exc:
        assert exc.code == "sellbird_invalid_arguments"
    else:
        raise AssertionError("Missing required tool argument was accepted")


def test_sellbird_adapter_rejects_missing_required_output():
    client = FakeMCPClient()
    client.invoke_remote_http_tool = lambda **_kwargs: {"ok": True, "result": {"contacts": []}}
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )
    adapter.discover()
    try:
        adapter.invoke(tool_name="prospect_search", arguments={"query": "rice"})
    except PluginSecurityError as exc:
        assert exc.code == "sellbird_invalid_output"
    else:
        raise AssertionError("Invalid tool output was accepted")
