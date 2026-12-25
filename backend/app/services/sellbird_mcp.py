"""Tenant-configured Sellbird MCP adapter using the existing guarded MCP client.

The adapter deliberately discovers tool names/schemas from the live endpoint;
it does not invent a vendor-specific tool catalogue when Sellbird is unavailable.
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from typing import Any

from jsonschema import Draft202012Validator, SchemaError, ValidationError
from referencing import Registry
from referencing.exceptions import Unresolvable

from app.security.ask_guards import PluginSecurityError
from app.trade_ai.ask.mcp_client import ASKMCPClient

# Only the locally tested search contract is eligible for tenant approval.
REVIEWED_TOOLS = {"prospect_search": "read_only"}


def _validate_schema(schema: Any, *, label: str) -> dict[str, Any]:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise PluginSecurityError("sellbird_invalid_schema", f"Sellbird {label} schema must be a JSON object schema")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise PluginSecurityError("sellbird_invalid_schema", f"Sellbird {label} schema is invalid") from exc
    return schema


class SellbirdMCPAdapter:
    """MCP discovery and invocation with per-instance tool allowlisting.

    Callers must pass the organization-specific endpoint and token obtained from
    the encrypted integration vault. Mutating tools require explicit approval.
    """

    def __init__(
        self,
        *,
        endpoint: str,
        instance_slug: str,
        allowed_tools: Sequence[str],
        network_allowlist: Sequence[str] = (),
        bearer_token: str | None = None,
        client: ASKMCPClient | None = None,
    ) -> None:
        if not endpoint or not instance_slug:
            raise ValueError("Sellbird endpoint and instance slug are required")
        self.endpoint = endpoint
        self.instance_slug = instance_slug
        self.allowed_tools = frozenset(allowed_tools)
        self.network_allowlist = tuple(network_allowlist)
        self.bearer_token = bearer_token
        self.client = client or ASKMCPClient()
        self._tools: dict[str, dict[str, Any]] = {}

    def discover(self, *, include_unallowed: bool = False) -> list[dict[str, Any]]:
        # Failed or changed discovery must not leave stale tools usable.
        self._tools.clear()
        tools = self.client.discover_remote_http_tools(
            url=self.endpoint,
            instance_slug=self.instance_slug,
            bearer_token=self.bearer_token,
        )
        accepted: list[dict[str, Any]] = []
        discovered: dict[str, dict[str, Any]] = {}
        seen: set[str] = set()
        for tool in tools:
            if not isinstance(tool, dict):
                raise PluginSecurityError("sellbird_invalid_tool", "Sellbird returned an invalid tool")
            tool = deepcopy(tool)
            name = tool.get("tool_name")
            if not isinstance(name, str) or not name or name in seen:
                raise PluginSecurityError("sellbird_invalid_tool", "Sellbird returned an empty or duplicate tool name")
            seen.add(name)
            schema = _validate_schema(tool.get("input_schema"), label=f"{name} input")
            output_schema = tool.get("output_schema")
            if output_schema is not None:
                _validate_schema(output_schema, label=f"{name} output")
            normalized = {**tool, "input_schema": schema, "output_schema": output_schema}
            discovered[name] = normalized
            if name in self.allowed_tools:
                accepted.append({**deepcopy(normalized), "is_allowed": True})
            elif include_unallowed:
                accepted.append({**deepcopy(normalized), "is_allowed": False})
        self._tools = discovered
        return accepted

    def invoke(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        approval_confirmed: bool = False,
        approval_db: Any = None,
        approval_org_id: Any = None,
        approval_request_id: Any = None,
        approval_registry_id: Any = None,
    ) -> dict[str, Any]:
        tool = self._tools.get(tool_name)
        if tool is None or tool_name not in self.allowed_tools or tool_name not in REVIEWED_TOOLS:
            raise PluginSecurityError("sellbird_tool_not_allowed", "Sellbird tool has not been discovered and allowlisted")
        if not isinstance(arguments, dict):
            raise PluginSecurityError("sellbird_invalid_arguments", "Sellbird tool arguments must be an object")
        if set(arguments) != {"query"} or not isinstance(arguments.get("query"), str) or not arguments["query"].strip():
            raise PluginSecurityError("sellbird_invalid_arguments", "Expected only a nonempty search query")
        schema = tool["input_schema"]
        try:
            Draft202012Validator(schema, registry=Registry()).validate(arguments)
        except ValidationError as exc:
            raise PluginSecurityError("sellbird_invalid_arguments", "Sellbird tool arguments do not match the discovered schema") from exc
        except Unresolvable as exc:
            raise PluginSecurityError("sellbird_invalid_schema", "Sellbird input schema reference cannot be resolved locally") from exc
        if approval_confirmed is not True:
            raise PluginSecurityError(
                "confirmation_required",
                "Explicit administrator confirmation is required for remote MCP tool calls",
            )
        if any(value is None for value in (approval_db, approval_org_id, approval_request_id, approval_registry_id)):
            raise PluginSecurityError("confirmation_required", "Sellbird calls require approval context")
        result = self.client.invoke_remote_http_tool(
            url=self.endpoint,
            tool_name=tool_name,
            arguments=arguments,
            is_enabled=True,
            grant_revoked=False,
            allowed_tools=tuple(self.allowed_tools),
            # The remote tool's annotations are descriptive and cannot grant
            # it read-only privileges. Callers must use a local approval gate.
            is_read_only=False,
            requires_confirmation=True,
            approval_confirmed=approval_confirmed,
            approval_db=approval_db,
            approval_org_id=approval_org_id,
            approval_request_id=approval_request_id,
            approval_registry_id=approval_registry_id,
            network_allowlist=self.network_allowlist,
            bearer_token=self.bearer_token,
        )
        output_schema = tool.get("output_schema")
        if output_schema is not None:
            value = result.get("result")
            try:
                Draft202012Validator(output_schema, registry=Registry()).validate(value)
            except ValidationError as exc:
                raise PluginSecurityError("sellbird_invalid_output", "Sellbird tool output does not match the discovered schema") from exc
            except Unresolvable as exc:
                raise PluginSecurityError("sellbird_invalid_schema", "Sellbird output schema reference cannot be resolved locally") from exc
        return result
