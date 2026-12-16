"""Shared tenant-scoped MCP execution and Vault cloud-credential helpers for ASK."""

from __future__ import annotations

import time
import uuid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models import (
    IntegrationCatalog,
    IntegrationCredential,
    IntegrationGrant,
    IntegrationInstance,
    IntegrationToolRegistry,
    IntegrationUsage,
)
from app.security.ask_guards import PluginSecurityError
from app.services.sellbird_mcp import REVIEWED_TOOLS, SellbirdMCPAdapter
from app.services.vault import decrypt_vault_secret_value
from app.trade_ai.ask.integrations import integrations_feature_enabled
from app.trade_ai.ask.mcp_client import ASKMCPClient, mcp_client_enabled


def _latest_vault_secret_for_instance(
    db: Session,
    *,
    org_id: uuid.UUID,
    instance_id: uuid.UUID,
    credential_ref: str | None = None,
) -> str | None:
    query = db.query(IntegrationCredential).filter(
        IntegrationCredential.organization_id == org_id,
        IntegrationCredential.instance_id == instance_id,
    )
    if credential_ref:
        query = query.filter(IntegrationCredential.credential_ref_name == str(credential_ref))
    cred = query.order_by(desc(IntegrationCredential.created_at)).first()
    if cred is None:
        return None
    try:
        return decrypt_vault_secret_value(cred)
    except Exception:
        return None


def resolve_tenant_cloud_credentials(db: Session, org_id: uuid.UUID) -> dict[str, dict[str, str]]:
    """Load decrypted Vault secrets for enabled cloud-model integrations (server-only)."""
    if not integrations_feature_enabled():
        return {}
    rows = (
        db.query(IntegrationInstance, IntegrationCatalog)
        .join(IntegrationCatalog, IntegrationInstance.catalog_id == IntegrationCatalog.id)
        .filter(
            IntegrationInstance.organization_id == org_id,
            IntegrationInstance.is_enabled.is_(True),
            IntegrationCatalog.integration_type == "cloud_model",
        )
        .all()
    )
    creds: dict[str, dict[str, str]] = {}
    for inst, cat in rows:
        if cat.slug not in {"anthropic-claude", "nvidia-nim", "openai-api"}:
            continue
        cfg = dict(inst.config_json or {})
        api_key = _latest_vault_secret_for_instance(
            db,
            org_id=org_id,
            instance_id=inst.id,
            credential_ref=cfg.get("credential_ref_name"),
        )
        if not api_key:
            continue
        entry: dict[str, str] = {"api_key": api_key}
        if cfg.get("base_url"):
            entry["base_url"] = str(cfg["base_url"])
        if cfg.get("model"):
            entry["model"] = str(cfg["model"])
        creds[cat.slug] = entry
    return creds


def _instance_matches_server(inst: IntegrationInstance, server: str) -> bool:
    needle = server.strip().lower()
    cfg = dict(inst.config_json or {})
    haystack = " ".join(
        [
            str(inst.display_name or ""),
            str(cfg.get("server_key") or ""),
            str(cfg.get("mcp_url") or ""),
        ]
    ).lower()
    return needle in haystack


def _select_mcp_tool(
    tools: list[IntegrationToolRegistry],
    *,
    server: str,
    action: str,
    allowed_tools: set[str],
) -> IntegrationToolRegistry | None:
    is_read = action == "read"
    candidates = [
        t
        for t in tools
        if t.is_enabled
        and t.execution_policy != "blocked"
        and t.namespaced_tool_name in allowed_tools
        and (t.is_read_only if is_read else not t.is_read_only)
    ]
    if not candidates and not is_read:
        candidates = [
            t
            for t in tools
            if t.is_enabled
            and t.execution_policy != "blocked"
            and t.namespaced_tool_name in allowed_tools
        ]
    if not candidates:
        return None
    for t in candidates:
        if server in t.namespaced_tool_name.lower():
            return t
    return candidates[0]


def _raw_tool_name(namespaced: str) -> str:
    parts = namespaced.split(".", 2)
    return parts[2] if len(parts) == 3 and parts[0] == "mcp" else namespaced


def execute_tenant_mcp_step(
    db: Session,
    *,
    org_id: uuid.UUID,
    server: str,
    action: str,
    query: str | None = None,
    file_id: str | None = None,
    payload: dict[str, Any] | None = None,
    approval_confirmed: bool = False,
    mcp_client: ASKMCPClient | None = None,
) -> dict[str, Any]:
    # No write contract is locally reviewed for this automatic bridge. Human
    # confirmation alone cannot grant a remote tool a new capability.
    if action != "read":
        return {"ok": False, "executed": False, "status": "blocked",
                "message": "Remote writes are disabled until a reviewed, content-bound action is supported."}
    """Execute or queue an org-scoped MCP tool call enforcing grants, Vault keys, and write confirmation."""
    if not integrations_feature_enabled() or not mcp_client_enabled():
        return {
            "ok": False,
            "executed": False,
            "status": "disabled",
            "message": f"{server} MCP skipped (ASK_OPTIONAL_INTEGRATIONS_ENABLED / ASK_MCP_CLIENT_ENABLED disabled).",
        }

    rows = (
        db.query(IntegrationInstance, IntegrationCatalog)
        .join(IntegrationCatalog, IntegrationInstance.catalog_id == IntegrationCatalog.id)
        .filter(
            IntegrationInstance.organization_id == org_id,
            IntegrationInstance.is_enabled.is_(True),
            IntegrationCatalog.integration_type == "mcp_remote",
        )
        .all()
    )
    match = next(((inst, cat) for inst, cat in rows if _instance_matches_server(inst, server)), None)
    if match is None:
        return {
            "ok": False,
            "executed": False,
            "status": "not_configured",
            "message": f"No enabled '{server}' remote MCP integration configured for this organization.",
        }

    inst, cat = match
    cfg = dict(inst.config_json or {})
    endpoint = str(cfg.get("mcp_url") or "").strip()
    if not endpoint:
        return {
            "ok": False,
            "executed": False,
            "status": "not_configured",
            "message": f"MCP integration '{inst.display_name}' is missing mcp_url.",
        }

    grant = (
        db.query(IntegrationGrant)
        .filter(
            IntegrationGrant.instance_id == inst.id,
            IntegrationGrant.organization_id == org_id,
            IntegrationGrant.revoked_at.is_(None),
        )
        .order_by(desc(IntegrationGrant.created_at))
        .first()
    )
    if grant is None:
        return {
            "ok": False,
            "executed": False,
            "status": "denied",
            "message": f"MCP integration '{inst.display_name}' lacks an active tenant grant.",
        }

    allowed_tools = {str(x) for x in (grant.allowed_tools_json or [])}
    tools = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == org_id,
        )
        .all()
    )
    selected = _select_mcp_tool(tools, server=server, action=action, allowed_tools=allowed_tools)
    if selected is None:
        return {
            "ok": False,
            "executed": False,
            "status": "not_granted",
            "message": f"No granted {action} MCP tool registered for '{server}'.",
        }

    raw_name = _raw_tool_name(selected.namespaced_tool_name)
    if (REVIEWED_TOOLS.get(raw_name) != "read_only" or selected.execution_policy != "read_only"
            or selected.requires_confirmation):
        return {"ok": False, "executed": False, "status": "review_required",
                "message": "This tool requires a reviewed contract and explicit approval in the MCP workspace."}
    is_write = action != "read"
    if is_write and (selected.requires_confirmation or selected.execution_policy == "draft_only") and not approval_confirmed:
        return {
            "ok": True,
            "executed": False,
            "status": "pending_confirmation",
            "tool_name": raw_name,
            "namespaced_tool_name": selected.namespaced_tool_name,
            "instance_id": str(inst.id),
            "message": f"{server} write queued for human confirmation.",
        }

    bearer_token = _latest_vault_secret_for_instance(
        db,
        org_id=org_id,
        instance_id=inst.id,
        credential_ref=cfg.get("mcp_credential_ref"),
    )

    if action == "read":
        arguments = {"file_id": file_id} if (server == "box" and file_id) else {"query": query or ""}
    else:
        arguments = dict(payload or {})

    client = mcp_client or ASKMCPClient()
    started = time.monotonic()
    allowed_raw_names = [_raw_tool_name(name) for name in allowed_tools]
    allowlist = list(cat.network_allowlist_json or [])
    if not allowlist or (urlparse(endpoint).hostname or "").lower() not in allowlist:
        return {"ok": False, "executed": False, "status": "denied",
                "message": "The MCP endpoint is outside the reviewed destination allowlist."}

    try:
        adapter = SellbirdMCPAdapter(endpoint=endpoint, instance_slug=selected.namespaced_tool_name.split(".")[1],
                                     allowed_tools=[raw_name], network_allowlist=allowlist,
                                     bearer_token=bearer_token, client=client)
        live = next((tool for tool in adapter.discover() if tool["tool_name"] == raw_name), None)
        if (not live or live["input_schema"] != selected.input_schema_json
                or (live["output_schema"] or {}) != selected.output_schema_json
                or live["description"] != selected.description):
            return {"ok": False, "executed": False, "status": "schema_changed",
                    "message": "MCP contract changed. Rediscover and review the tool before use."}
        if raw_name != "prospect_search" or set(arguments) != {"query"} or not 1 <= len(arguments["query"]) <= 2000:
            return {"ok": False, "executed": False, "status": "denied", "message": "Unreviewed tool arguments."}
        res = client.invoke_remote_http_tool(
            url=endpoint,
            tool_name=raw_name,
            arguments=arguments,
            is_enabled=inst.is_enabled,
            grant_revoked=False,
            allowed_tools=allowed_raw_names,
            is_read_only=selected.is_read_only,
            requires_confirmation=selected.requires_confirmation,
            approval_confirmed=approval_confirmed or (not selected.requires_confirmation),
            network_allowlist=allowlist,
            bearer_token=bearer_token,
            require_enabled_flag=True,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name=selected.namespaced_tool_name,
                status="ok",
                duration_ms=duration_ms,
                tokens_or_units=1,
            )
        )
        return {
            "ok": True,
            "executed": True,
            "status": "sent" if is_write else "completed",
            "tool_name": raw_name,
            "namespaced_tool_name": selected.namespaced_tool_name,
            "instance_id": str(inst.id),
            "fenced_text": res.get("fenced_text", ""),
            "result": res.get("result"),
        }
    except PluginSecurityError as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=org_id,
                tool_name=selected.namespaced_tool_name,
                status="error",
                duration_ms=duration_ms,
                tokens_or_units=1,
            )
        )
        return {
            "ok": False,
            "executed": False,
            "status": "error",
            "tool_name": raw_name,
            "message": str(exc),
        }
