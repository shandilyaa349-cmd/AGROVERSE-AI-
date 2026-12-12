"""Section 7 Inbound MCP Client supporting Streamable HTTP and allowlisted local stdio.

Gated by `ASK_MCP_CLIENT_ENABLED=false` by default.
Enforces SSRF/HTTPS for remote HTTP, binary allowlist & stripped env for stdio,
per-tool grant policies, explicit confirmation for write tools, and untrusted output wrapping.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from typing import Any

import httpx

from app.security.ask_guards import (
    PluginSecurityError,
    check_mcp_tool_policy,
    validate_remote_mcp_url,
    validate_stdio_command,
    wrap_untrusted_content,
)


def mcp_client_enabled() -> bool:
    return os.getenv("ASK_MCP_CLIENT_ENABLED", "false").strip().lower() in {"1", "true", "yes"}


class ASKMCPClient:
    """Policy-enforced MCP client for authorized remote Streamable HTTP or local stdio servers."""

    def __init__(self, *, timeout_seconds: float = 12.0, max_output_chars: int = 12_000) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_output_chars = max_output_chars

    @staticmethod
    def namespace_tool_name(instance_slug: str, tool_name: str) -> str:
        return f"mcp.{instance_slug}.{tool_name}"

    def discover_remote_http_tools(
        self,
        *,
        url: str,
        instance_slug: str,
        bearer_token: str | None = None,
        allow_http_for_tests: bool = False,
        require_enabled_flag: bool = True,
    ) -> list[dict[str, Any]]:
        """Discover tools from a remote Streamable HTTP MCP server via JSON-RPC `tools/list`."""
        if require_enabled_flag and not mcp_client_enabled():
            raise PluginSecurityError("mcp_client_disabled", "MCP client is disabled (ASK_MCP_CLIENT_ENABLED=false).")

        validate_remote_mcp_url(url, allow_http_for_tests=allow_http_for_tests)
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"

        try:
            resp = httpx.post(
                url,
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                headers=headers,
                timeout=self.timeout_seconds,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (httpx.HTTPError, ValueError, OSError) as exc:
            raise PluginSecurityError("mcp_remote_unreachable", f"Remote MCP error: {type(exc).__name__}") from exc

        tools = payload.get("result", {}).get("tools", []) if isinstance(payload, dict) else []
        normalized: list[dict[str, Any]] = []
        for t in tools:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            raw_name = str(t["name"])
            annotations = t.get("annotations") or {}
            read_only = bool(annotations.get("readOnlyHint", True))
            normalized.append(
                {
                    "tool_name": raw_name,
                    "namespaced_tool_name": self.namespace_tool_name(instance_slug, raw_name),
                    "description": str(t.get("description", ""))[:500],
                    "input_schema": t.get("inputSchema") or {"type": "object"},
                    "output_schema": t.get("outputSchema"),
                    "is_read_only": read_only,
                    "requires_confirmation": not read_only,
                }
            )
        return normalized

    def invoke_remote_http_tool(
        self,
        *,
        url: str,
        tool_name: str,
        arguments: dict[str, Any],
        is_enabled: bool,
        grant_revoked: bool,
        allowed_tools: Sequence[str] | None,
        is_read_only: bool,
        requires_confirmation: bool,
        approval_confirmed: bool = False,
        network_allowlist: Sequence[str] = (),
        bearer_token: str | None = None,
        allow_http_for_tests: bool = False,
        require_enabled_flag: bool = True,
    ) -> dict[str, Any]:
        """Invoke a remote HTTP MCP tool after policy, grant, confirmation, and SSRF checks."""
        if require_enabled_flag and not mcp_client_enabled():
            raise PluginSecurityError("mcp_client_disabled", "MCP client is disabled (ASK_MCP_CLIENT_ENABLED=false).")

        validate_remote_mcp_url(url, allow_http_for_tests=allow_http_for_tests)
        check_mcp_tool_policy(
            tool_name=tool_name,
            is_enabled=is_enabled,
            grant_revoked=grant_revoked,
            allowed_tools=allowed_tools,
            is_read_only=is_read_only,
            requires_confirmation=requires_confirmation,
            approval_confirmed=approval_confirmed,
            target_url=arguments.get("url") if isinstance(arguments.get("url"), str) else None,
            network_allowlist=network_allowlist,
        )

        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"

        try:
            resp = httpx.post(
                url,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments},
                },
                headers=headers,
                timeout=self.timeout_seconds,
            )
            resp.raise_for_status()
            payload = resp.json()
        except (httpx.HTTPError, ValueError, OSError) as exc:
            raise PluginSecurityError("mcp_call_failed", f"MCP tool call failed: {type(exc).__name__}") from exc

        if not isinstance(payload, dict) or "result" not in payload:
            raise PluginSecurityError("mcp_malformed_response", "Remote MCP response missing 'result'.")

        fenced = wrap_untrusted_content(
            json.dumps(payload["result"]),
            source_label=f"mcp:{tool_name}",
            max_chars=self.max_output_chars,
        )
        return {
            "ok": True,
            "tool_name": tool_name,
            "result": payload["result"],
            "fenced_text": fenced["wrapped_text"],
            "injection_signals": fenced["injection_signals"],
        }

    async def invoke_stdio_tool(
        self,
        *,
        command: str | Sequence[str],
        tool_name: str,
        arguments: dict[str, Any],
        is_enabled: bool,
        grant_revoked: bool,
        allowed_tools: Sequence[str] | None,
        is_read_only: bool,
        requires_confirmation: bool,
        approval_confirmed: bool = False,
        require_enabled_flag: bool = True,
    ) -> dict[str, Any]:
        """Connect to an allowlisted local stdio MCP server with stripped env & invoke tool."""
        if require_enabled_flag and not mcp_client_enabled():
            raise PluginSecurityError("mcp_client_disabled", "MCP client is disabled (ASK_MCP_CLIENT_ENABLED=false).")

        argv = validate_stdio_command(command)
        check_mcp_tool_policy(
            tool_name=tool_name,
            is_enabled=is_enabled,
            grant_revoked=grant_revoked,
            allowed_tools=allowed_tools,
            is_read_only=is_read_only,
            requires_confirmation=requires_confirmation,
            approval_confirmed=approval_confirmed,
        )

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        # Strip secret env vars so local stdio MCP subprocess cannot read DB/JWT/Vault keys.
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "PYTHONIOENCODING": "utf-8",
        }
        server_params = StdioServerParameters(command=argv[0], args=argv[1:], env=safe_env)

        async def _run() -> Any:
            async with stdio_client(server_params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools_resp = await session.list_tools()
                    discovered_names = {t.name for t in tools_resp.tools}
                    if tool_name not in discovered_names:
                        raise PluginSecurityError("mcp_tool_missing", f"Tool '{tool_name}' not offered by stdio MCP server.")
                    return await session.call_tool(tool_name, arguments)

        try:
            call_result = await asyncio.wait_for(_run(), timeout=self.timeout_seconds)
        except TimeoutError as exc:
            raise PluginSecurityError("mcp_stdio_timeout", "Stdio MCP tool call timed out.") from exc

        serialized = [getattr(c, "text", str(c)) for c in getattr(call_result, "content", [])]
        fenced = wrap_untrusted_content(
            json.dumps(serialized),
            source_label=f"mcp_stdio:{tool_name}",
            max_chars=self.max_output_chars,
        )
        return {
            "ok": not getattr(call_result, "isError", False),
            "tool_name": tool_name,
            "content": serialized,
            "fenced_text": fenced["wrapped_text"],
            "injection_signals": fenced["injection_signals"],
        }
