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

import httpcore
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


class _PinnedSyncBackend(httpcore.SyncBackend):
    """Connect only to addresses captured by the SSRF validator.

    The request URL keeps the original hostname, so HTTPcore still uses that
    hostname for TLS SNI and certificate verification while TCP connects to a
    previously validated literal address.
    """

    def __init__(self, expected_host: str, pinned_ips: Sequence[str]) -> None:
        self.expected_host = expected_host.lower().rstrip(".")
        self.pinned_ips = tuple(pinned_ips)
        if not self.pinned_ips:
            raise ValueError("At least one SSRF-validated address is required")

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        requested_host = host.decode("ascii") if isinstance(host, bytes) else str(host)
        if requested_host.lower().rstrip(".") != self.expected_host:
            raise OSError("HTTP transport attempted to connect to an unexpected host")
        last_error: Exception | None = None
        for address in self.pinned_ips:
            try:
                return super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise OSError("No validated MCP endpoint address was available")


class _PinnedIPTransport(httpx.BaseTransport):
    def __init__(self, *, host: str, resolved_ips: Sequence[str]) -> None:
        self._pool = httpcore.ConnectionPool(
            network_backend=_PinnedSyncBackend(host, resolved_ips),
            retries=0,
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        core_request = httpcore.Request(
            method=request.method,
            url=str(request.url),
            headers=request.headers.raw,
            content=request.stream,
            extensions=request.extensions,
        )
        response = self._pool.handle_request(core_request)
        try:
            body = response.read()
            return httpx.Response(
                status_code=response.status,
                headers=response.headers,
                content=body,
                request=request,
                extensions=response.extensions,
            )
        finally:
            response.close()

    def close(self) -> None:
        self._pool.close()


def _pinned_post(
    *,
    target,
    json_body: dict[str, Any],
    headers: dict[str, str],
    timeout_seconds: float,
) -> httpx.Response:
    """Send an MCP request without performing a second, uncontrolled DNS lookup."""
    with httpx.Client(
        transport=_PinnedIPTransport(host=target.host, resolved_ips=target.resolved_ips),
        timeout=timeout_seconds,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        return client.post(target.url, json=json_body, headers=headers)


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

        target = validate_remote_mcp_url(url, allow_http_for_tests=allow_http_for_tests)
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"

        try:
            resp = _pinned_post(
                target=target,
                json_body={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                headers=headers,
                timeout_seconds=self.timeout_seconds,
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

        target = validate_remote_mcp_url(url, allow_http_for_tests=allow_http_for_tests)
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
            resp = _pinned_post(
                target=target,
                json_body={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments},
                },
                headers=headers,
                timeout_seconds=self.timeout_seconds,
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
