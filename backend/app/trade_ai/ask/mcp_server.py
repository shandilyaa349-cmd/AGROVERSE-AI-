"""Section 7 Outbound MCP Server exposing 8 narrow tenant-authorized ASK tools.

Gated by `ASK_MCP_SERVER_ENABLED=false` by default.
Never exposes raw SQL, Vault secrets, admin bypasses, or unapproved external writes.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Collection
from typing import Any

from app.security.agent_boundary import (
    ROLE_MAX_TOOL_CALLS,
    AgentRole,
    ToolCallBudget,
    authorize_agent_tool_call,
)
from app.security.ask_guards import PluginSecurityError

from ..matching import MatchingEngine
from ..schemas import MatchCandidate
from ..taxonomy import NonAgriculturalGoodsError
from .native_router import (
    NativeRouterError,
    prepare_ask_call,
    route_native_task,
    validate_ask_supplier_result,
)
from .orchestrator import ASKOrchestrator
from .providers import DatasetRunner, FetchProvider, RegistryProvider, SearchProvider
from .schemas import (
    ASKDepth,
    ASKMode,
    ASKRunRequest,
    DatasetRunResult,
    FetchRequest,
    SearchRequest,
)

MCP_EXPOSED_TOOLS: tuple[str, ...] = (
    "ask_search",
    "ask_fetch",
    "ask_research",
    "ask_find_buyers",
    "ask_find_suppliers",
    "ask_verify_company",
    "ask_get_job",
    "ask_export_dataset",
)


def mcp_server_enabled() -> bool:
    return os.getenv("ASK_MCP_SERVER_ENABLED", "false").strip().lower() in {"1", "true", "yes"}


class ASKMCPServer:
    """Tenant-authorized outbound MCP tool server for AGROVERSE ASK."""

    def __init__(
        self,
        *,
        orchestrator: ASKOrchestrator | None = None,
        search_provider: SearchProvider | None = None,
        fetch_provider: FetchProvider | None = None,
        registry_provider: RegistryProvider | None = None,
        job_lookup: Callable[[str, str], dict[str, Any] | None] | None = None,
        dataset_lookup: Callable[[str, str], DatasetRunResult | None] | None = None,
        candidate_provider: Callable[[], list[MatchCandidate]] | None = None,
    ) -> None:
        self.search_provider = search_provider or SearchProvider()
        self.fetch_provider = fetch_provider or FetchProvider()
        self.registry_provider = registry_provider or RegistryProvider()
        self.orchestrator = orchestrator or ASKOrchestrator(
            search_provider=self.search_provider,
            fetch_provider=self.fetch_provider,
            registry_provider=self.registry_provider,
            matching_engine=MatchingEngine(),
            marketplace_candidate_provider=candidate_provider or list,
        )
        self.job_lookup = job_lookup or (lambda _job_id, _org_id: None)
        self.dataset_lookup = dataset_lookup or (lambda _dataset_id, _org_id: None)

    @staticmethod
    def list_tool_definitions() -> list[dict[str, Any]]:
        return [
            {
                "name": "ask_search",
                "description": "Search authorized agricultural trade portals and public web sources.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "country": {"type": "string"},
                        "hs_code": {"type": "string"},
                        "limit": {"type": "integer", "default": 10},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "ask_fetch",
                "description": "Fetch and extract bounded public URLs (max 10) with SSRF and injection guards.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "urls": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
                        "format": {"type": "string", "enum": ["markdown", "text", "json"], "default": "markdown"},
                    },
                    "required": ["urls"],
                },
            },
            {
                "name": "ask_research",
                "description": "Execute agricultural B2B research with evidence provenance and zero fake leads.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "goal": {"type": "string"},
                        "depth": {"type": "string", "enum": ["quick", "standard", "deep"], "default": "quick"},
                        "country": {"type": "string"},
                        "commodity": {"type": "string"},
                    },
                    "required": ["goal"],
                },
            },
            {
                "name": "ask_find_buyers",
                "description": "Discover evidence-backed agricultural buyers for a commodity and target country.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "commodity": {"type": "string"},
                        "target_country": {"type": "string"},
                        "hs_code": {"type": "string"},
                        "max_records": {"type": "integer", "default": 10},
                    },
                    "required": ["commodity", "target_country"],
                },
            },
            {
                "name": "ask_find_suppliers",
                "description": "Discover evidence-backed agricultural suppliers for a commodity and origin country.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "commodity": {"type": "string"},
                        "origin_country": {"type": "string"},
                        "hs_code": {"type": "string"},
                        "max_records": {"type": "integer", "default": 10},
                    },
                    "required": ["commodity", "origin_country"],
                },
            },
            {
                "name": "ask_verify_company",
                "description": "Verify company registration against configured/manual Section 5.7 official registries.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "company_name": {"type": "string"},
                        "country_code": {"type": "string"},
                        "registration_id": {"type": "string"},
                        "registry_type": {"type": "string"},
                    },
                    "required": ["company_name", "country_code"],
                },
            },
            {
                "name": "ask_get_job",
                "description": "Retrieve tenant-owned ASK research job status and usage summary.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {"job_id": {"type": "string"}},
                    "required": ["job_id"],
                },
            },
            {
                "name": "ask_export_dataset",
                "description": "Export a tenant-owned ASK dataset safely (CSV/JSON) with formula escaping.",
                "read_only": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "dataset_id": {"type": "string"},
                        "format": {"type": "string", "enum": ["csv", "json"], "default": "csv"},
                    },
                    "required": ["dataset_id"],
                },
            },
        ]

    def call_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        org_id: str,
        user_id: str,
        require_enabled_flag: bool = True,
        allowed_native_tools: Collection[str] = (),
        allowed_ask_tools: Collection[str] = (),
        agent_role: AgentRole = "ask_research",
        approval_confirmed: bool = False,
        budget: ToolCallBudget | None = None,
        untrusted_signal_codes: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        """Dispatch one of the 8 authorized MCP tools within caller tenant scope."""
        # Native dispatch is an internal opt-in entry point. It always observes
        # the server gate, even when a bound MCP transport skips a second check.
        if (require_enabled_flag or tool_name == "native_route") and not mcp_server_enabled():
            raise PluginSecurityError(
                "mcp_server_disabled",
                "Outbound MCP server is disabled (ASK_MCP_SERVER_ENABLED=false).",
            )
        if not org_id or not user_id:
            raise PluginSecurityError("mcp_auth_required", "Authenticated tenant context required for MCP calls.")
        if tool_name == "native_route":
            # Allowlists must come from the authenticated server-side caller.
            # They are never accepted from the tool's argument payload.
            try:
                if not isinstance(arguments, dict) or set(arguments) != {"goal", "proposal"}:
                    raise NativeRouterError("Invalid native request")
                route = route_native_task(arguments["goal"], allowed_tools=allowed_native_tools)
                call = prepare_ask_call(
                    route, arguments["proposal"], allowed_native_tools=allowed_native_tools,
                    allowed_ask_tools=allowed_ask_tools, ask_definitions=self.list_tool_definitions(),
                )
                # Bind the executable supplier request to the user goal. Accept
                # the canonical form until a broader deterministic parser exists.
                args = call["arguments"]
                expected = f"Find suppliers of {args['commodity']} in {args['origin_country']}"
                def normalize(value: str) -> str:
                    return " ".join(value.split()).casefold().rstrip("?.")
                if normalize(arguments["goal"]) != normalize(expected):
                    raise NativeRouterError("Arguments do not match goal")
            except NativeRouterError as exc:
                raise PluginSecurityError("native_route_denied", "Native tool request denied.") from exc
            return self.call_tool(
                tool_name=call["name"], arguments=call["arguments"], org_id=org_id, user_id=user_id,
            )
        if tool_name not in MCP_EXPOSED_TOOLS:
            raise PluginSecurityError("mcp_tool_not_allowed", f"Tool '{tool_name}' is not exposed by ASK MCP server.")

        effective_budget = budget if budget is not None else ToolCallBudget(ROLE_MAX_TOOL_CALLS.get(agent_role, 8))
        arguments = authorize_agent_tool_call(
            tool_name=tool_name,
            arguments=arguments,
            agent_role=agent_role,
            org_id=org_id,
            user_id=user_id,
            approval_confirmed=approval_confirmed,
            budget=effective_budget,
            signal_codes=untrusted_signal_codes,
        )

        try:
            if tool_name == "ask_search":
                q = f"{arguments['query']} {arguments.get('hs_code', '')}".strip()
                res = self.search_provider.search(
                    SearchRequest(
                        query=q,
                        country=arguments.get("country"),
                        limit=min(int(arguments.get("limit", 10)), 25),
                    )
                )
                return res.model_dump(mode="json")

            if tool_name == "ask_fetch":
                res = self.fetch_provider.fetch_batch(
                    FetchRequest(
                        urls=list(arguments["urls"])[:10],
                        format=str(arguments.get("format", "markdown")),
                    )
                )
                return res.model_dump(mode="json")

            if tool_name == "ask_research":
                run_res = self.orchestrator.run(
                    ASKRunRequest(
                        goal=str(arguments["goal"]),
                        mode=ASKMode.RESEARCH,
                        depth=ASKDepth(str(arguments.get("depth", "quick"))),
                        country=arguments.get("country"),
                        commodity=arguments.get("commodity"),
                        routing_blocked=True,
                    )
                )
                return run_res.model_dump(mode="json")

            if tool_name == "ask_find_buyers":
                commodity = str(arguments["commodity"])
                target_country = str(arguments["target_country"])
                run_res = self.orchestrator.run(
                    ASKRunRequest(
                        goal=f"Find genuine buyers of {commodity} in {target_country}",
                        mode=ASKMode.RESEARCH,
                        depth=ASKDepth.QUICK,
                        country=target_country,
                        commodity=commodity,
                        hs_code=arguments.get("hs_code"),
                        routing_blocked=True,
                    )
                )
                return {
                    "companies": [c.model_dump(mode="json") for c in run_res.discovered_companies[: int(arguments.get("max_records", 10))]],
                    "limitations": run_res.limitations,
                }

            if tool_name == "ask_find_suppliers":
                # This branch is reached only after the existing ASK tool gate
                # and tenant checks. Validate the selected read-only tool using
                # the same native route used by native_route requests.
                try:
                    commodity = arguments["commodity"]
                    origin_country = arguments["origin_country"]
                    if not isinstance(commodity, str) or not isinstance(origin_country, str):
                        raise NativeRouterError("Invalid supplier arguments")
                    goal = f"Find suppliers of {commodity} in {origin_country}"
                    route = route_native_task(goal, allowed_tools=("search_suppliers",))
                    call = prepare_ask_call(
                        route, {"name": "search_suppliers",
                                "arguments": {"commodity": commodity, "country": origin_country}},
                        allowed_native_tools=("search_suppliers",),
                        allowed_ask_tools=(tool_name,), ask_definitions=self.list_tool_definitions(),
                    )
                    commodity = call["arguments"]["commodity"]
                    origin_country = call["arguments"]["origin_country"]
                except (KeyError, TypeError, NativeRouterError) as exc:
                    raise PluginSecurityError("native_route_denied", "Supplier request denied.") from exc
                run_res = self.orchestrator.run(
                    ASKRunRequest(
                        goal=f"Find genuine suppliers of {commodity} from {origin_country}",
                        mode=ASKMode.RESEARCH,
                        depth=ASKDepth.QUICK,
                        origin_country=origin_country,
                        commodity=commodity,
                        hs_code=arguments.get("hs_code"),
                        routing_blocked=True,
                    )
                )
                result = {
                    "companies": [c.model_dump(mode="json") for c in run_res.discovered_companies[: int(arguments.get("max_records", 10))]],
                    "limitations": run_res.limitations,
                }
                try:
                    return validate_ask_supplier_result(result)
                except NativeRouterError as exc:
                    raise PluginSecurityError("native_result_invalid", "Native tool result failed validation.") from exc

            if tool_name == "ask_verify_company":
                cc = str(arguments["country_code"]).upper()
                reg_type = str(arguments.get("registry_type") or ("IEC" if cc == "IN" else "OTHER"))
                check = self.registry_provider.check_registry(
                    registry_type=reg_type,
                    country_code=cc,
                    registration_id=arguments.get("registration_id"),
                    company_name=arguments.get("company_name"),
                )
                return check.model_dump(mode="json")

            if tool_name == "ask_get_job":
                job_id = str(arguments["job_id"])
                job = self.job_lookup(job_id, org_id)
                if job is None:
                    raise PluginSecurityError("not_found_or_denied", "Job not found for tenant organization.")
                return job

            if tool_name == "ask_export_dataset":
                ds_id = str(arguments["dataset_id"])
                fmt = str(arguments.get("format", "csv")).lower()
                if fmt not in {"csv", "json"}:
                    fmt = "csv"
                ds = self.dataset_lookup(ds_id, org_id)
                if ds is None:
                    raise PluginSecurityError("not_found_or_denied", "Dataset not found for tenant organization.")
                raw_bytes, media_type, ext = DatasetRunner.export_dataset(ds, fmt=fmt)
                return {
                    "dataset_id": ds_id,
                    "format": ext,
                    "media_type": media_type,
                    "content": raw_bytes.decode("utf-8"),
                }

        except NonAgriculturalGoodsError as exc:
            raise PluginSecurityError("non_agricultural_scope", str(exc)) from exc

        raise PluginSecurityError("unhandled_tool", f"Unhandled tool '{tool_name}'")


def build_fastmcp_server(ask_mcp: ASKMCPServer, *, org_id: str, user_id: str) -> Any:
    """Construct an official `mcp.server.mcpserver.MCPServer` bound to caller tenant context."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("AGROVERSE-ASK")

    @server.tool()
    def ask_search(query: str, country: str | None = None, hs_code: str | None = None, limit: int = 10) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_search",
            arguments={"query": query, "country": country, "hs_code": hs_code, "limit": limit},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_fetch(urls: list[str], format: str = "markdown") -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_fetch",
            arguments={"urls": urls, "format": format},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_research(goal: str, depth: str = "quick", country: str | None = None, commodity: str | None = None) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_research",
            arguments={"goal": goal, "depth": depth, "country": country, "commodity": commodity},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_find_buyers(commodity: str, target_country: str, hs_code: str | None = None, max_records: int = 10) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_find_buyers",
            arguments={"commodity": commodity, "target_country": target_country, "hs_code": hs_code, "max_records": max_records},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_find_suppliers(commodity: str, origin_country: str, hs_code: str | None = None, max_records: int = 10) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_find_suppliers",
            arguments={"commodity": commodity, "origin_country": origin_country, "hs_code": hs_code, "max_records": max_records},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_verify_company(
        company_name: str,
        country_code: str,
        registration_id: str | None = None,
        registry_type: str | None = None,
    ) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_verify_company",
            arguments={
                "company_name": company_name,
                "country_code": country_code,
                "registration_id": registration_id,
                "registry_type": registry_type,
            },
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_get_job(job_id: str) -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_get_job",
            arguments={"job_id": job_id},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    @server.tool()
    def ask_export_dataset(dataset_id: str, format: str = "csv") -> dict[str, Any]:
        return ask_mcp.call_tool(
            tool_name="ask_export_dataset",
            arguments={"dataset_id": dataset_id, "format": format},
            org_id=org_id,
            user_id=user_id,
            require_enabled_flag=False,
        )

    return server
