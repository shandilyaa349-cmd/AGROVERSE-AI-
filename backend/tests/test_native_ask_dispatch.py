"""Offline integration tests for the native entry point in ASK's real dispatcher."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.security.ask_guards import PluginSecurityError
from app.trade_ai.ask.mcp_server import ASKMCPServer
from app.trade_ai.ask.schemas import ASKMode, DiscoveredCompanyProfile, FieldEvidence


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("ASK_MCP_SERVER_ENABLED", "true")
    company = DiscoveredCompanyProfile(
        legal_name="Synthetic Rice Co", company_type="supplier",
        evidences=[FieldEvidence(field_name="legal_name", field_value="Synthetic Rice Co",
                                 source_url="https://example.org/synthetic", source_type="fixture",
                                 provider_name="fixture")],
    )
    orchestrator = Mock()
    orchestrator.run.return_value = SimpleNamespace(discovered_companies=[company], limitations=["Fixture"])
    return ASKMCPServer(orchestrator=orchestrator)


def native_request(**overrides):
    request = {
        "tool_name": "native_route",
        "arguments": {
            "goal": "Find suppliers of rice in India",
            "proposal": {"name": "search_suppliers", "arguments": {"commodity": "rice", "country": "India"}},
        },
        "org_id": "synthetic-org", "user_id": "synthetic-user",
        "allowed_native_tools": ["search_suppliers"], "allowed_ask_tools": ["ask_find_suppliers"],
    }
    request.update(overrides)
    return request


def test_native_dispatch_reaches_existing_ask_tool(server):
    result = server.call_tool(**native_request())
    assert result["companies"][0]["legal_name"] == "Synthetic Rice Co"
    assert result["limitations"] == ["Fixture"]
    server.orchestrator.run.assert_called_once()
    request = server.orchestrator.run.call_args.args[0]
    assert request.mode == ASKMode.RESEARCH
    assert request.commodity == "rice" and request.origin_country == "India"
    assert request.routing_blocked and not request.cloud_consent and not request.web_consent
    assert request.cloud_budget_usd == 0


def test_existing_supplier_dispatch_uses_router_after_gate(server, monkeypatch):
    from app.trade_ai.ask import mcp_server

    router = Mock(wraps=mcp_server.route_native_task)
    monkeypatch.setattr(mcp_server, "route_native_task", router)
    result = server.call_tool(tool_name="ask_find_suppliers", arguments={"commodity": "rice", "origin_country": "India"},
                              org_id="synthetic-org", user_id="synthetic-user")
    assert result["companies"][0]["legal_name"] == "Synthetic Rice Co"
    router.assert_called_once_with("Find suppliers of rice in India", allowed_tools=("search_suppliers",))
    server.orchestrator.run.assert_called_once()


def test_existing_supplier_dispatch_rejects_invalid_input_and_output(server):
    request = dict(tool_name="ask_find_suppliers", org_id="synthetic-org", user_id="synthetic-user")
    with pytest.raises(PluginSecurityError) as exc:
        server.call_tool(**request, arguments={"commodity": 12, "origin_country": "India"})
    assert exc.value.code in {"native_route_denied", "invalid_tool_arguments"}
    server.orchestrator.run.assert_not_called()
    server.orchestrator.run.return_value = SimpleNamespace(discovered_companies=[], limitations=None)
    with pytest.raises(PluginSecurityError) as exc:
        server.call_tool(**request, arguments={"commodity": "rice", "origin_country": "India"})
    assert exc.value.code == "native_result_invalid"


@pytest.mark.parametrize("override", [
    {"allowed_native_tools": []},
    {"allowed_ask_tools": []},
    {"arguments": {"goal": "Send suppliers an email", "proposal": {
        "name": "search_suppliers", "arguments": {"commodity": "rice", "country": "India"}}}},
    {"arguments": {"goal": "Find suppliers of rice in India", "proposal": {
        "name": "search_suppliers", "arguments": {"commodity": "wheat", "country": "India"}}}},
    {"arguments": {"goal": "Find suppliers of rice in India", "proposal": {
        "name": "get_quote", "arguments": {"quote_id": "Q1"}}}},
    {"arguments": {"goal": "Find suppliers of rice in India", "proposal": {
        "name": "search_suppliers", "arguments": {"commodity": "rice"}}}},
    {"arguments": {"goal": "Find suppliers of rice in India", "proposal": {},
                   "allowed_ask_tools": ["ask_find_suppliers"]}},
])
def test_denied_requests_never_execute(server, override):
    with pytest.raises(PluginSecurityError) as exc:
        server.call_tool(**native_request(**override))
    assert exc.value.code in {"native_route_denied", "invalid_tool_arguments"}
    server.orchestrator.run.assert_not_called()


def test_native_entry_cannot_skip_gate_or_auth(server, monkeypatch):
    monkeypatch.setenv("ASK_MCP_SERVER_ENABLED", "false")
    with pytest.raises(PluginSecurityError) as exc:
        server.call_tool(**native_request(require_enabled_flag=False))
    assert exc.value.code == "mcp_server_disabled"
    monkeypatch.setenv("ASK_MCP_SERVER_ENABLED", "true")
    for override in ({"org_id": ""}, {"user_id": ""}):
        with pytest.raises(PluginSecurityError) as exc:
            server.call_tool(**native_request(**override))
        assert exc.value.code == "mcp_auth_required"
    server.orchestrator.run.assert_not_called()


def test_invalid_ask_response_is_denied_without_fallback(server):
    server.orchestrator.run.return_value = SimpleNamespace(discovered_companies=[], limitations=None)
    with pytest.raises(PluginSecurityError) as exc:
        server.call_tool(**native_request())
    assert exc.value.code == "native_result_invalid"
    server.orchestrator.run.assert_called_once()
