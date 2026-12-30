"""Shared tenant-scoped MCP execution and Vault cloud-credential helpers for ASK."""

from __future__ import annotations

import logging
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
from app.services.sellbird_mcp import REVIEWED_TOOLS
from app.services.vault import decrypt_vault_secret_value
from app.trade_ai.ask.integrations import integrations_feature_enabled
from app.trade_ai.ask.mcp_client import ASKMCPClient, mcp_client_enabled

logger = logging.getLogger("agroverse.ask.mcp_bridge")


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
    """Execute only locally reviewed, tenant-granted read-only MCP queries."""
    # A confirmation flag cannot authorize writes through the automatic bridge.
    if action != "read":
        return {"ok": False, "executed": False, "status": "blocked",
                "message": "Remote writes require the MCP approval workspace."}
    if not integrations_feature_enabled() or not mcp_client_enabled():
        return {"ok": False, "executed": False, "status": "disabled",
                "message": "Remote MCP integrations are disabled."}

    server_key = server.strip().lower()
    if not server_key:
        return {"ok": False, "executed": False, "status": "denied",
                "message": "An integration catalog slug is required."}
    rows = (
        db.query(IntegrationInstance, IntegrationCatalog)
        .join(IntegrationCatalog, IntegrationInstance.catalog_id == IntegrationCatalog.id)
        .filter(
            IntegrationInstance.organization_id == org_id,
            IntegrationInstance.is_enabled.is_(True),
            IntegrationCatalog.integration_type == "mcp_remote",
            IntegrationCatalog.slug == server_key,
        )
        .all()
    )
    # Never choose an arbitrary instance when a catalog has multiple tenant installs.
    if len(rows) != 1:
        return {"ok": False, "executed": False, "status": "not_configured",
                "message": "A single enabled tenant MCP integration is required."}
    inst, cat = rows[0]
    cfg = dict(inst.config_json or {})
    endpoint = str(cfg.get("mcp_url") or "").strip()
    try:
        host = (urlparse(endpoint).hostname or "").lower()
    except ValueError:
        host = ""
    allowlist = list(cat.network_allowlist_json or [])
    if not host or host not in {domain.strip().lower() for domain in allowlist if isinstance(domain, str)}:
        return {"ok": False, "executed": False, "status": "denied",
                "message": "The MCP endpoint is outside the reviewed destination allowlist."}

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
        return {"ok": False, "executed": False, "status": "denied",
                "message": "An active tenant MCP grant is required."}

    # Grant management stores raw names. Bind the registry entry to this exact
    # instance namespace and the locally reviewed capability.
    raw_name = "prospect_search"
    namespace = f"{cat.slug}-{str(inst.id)[:8]}"
    namespaced = f"mcp.{namespace}.{raw_name}"
    if raw_name not in (grant.allowed_tools_json or []) or REVIEWED_TOOLS.get(raw_name) != "read_only":
        return {"ok": False, "executed": False, "status": "not_granted",
                "message": "No locally reviewed search tool is granted."}
    tools = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == org_id,
            IntegrationToolRegistry.namespaced_tool_name == namespaced,
            IntegrationToolRegistry.is_enabled.is_(True),
        )
        .all()
    )
    if (len(tools) != 1 or tools[0].execution_policy != "read_only"
            or tools[0].is_read_only is not True or tools[0].requires_confirmation is not False):
        return {"ok": False, "executed": False, "status": "review_required",
                "message": "The tenant tool requires local review."}
    selected = tools[0]
    if not isinstance(query, str) or not query.strip() or len(query) > 2000 or file_id or payload:
        return {"ok": False, "executed": False, "status": "denied",
                "message": "Only a bounded search query is supported."}

    bearer_token = _latest_vault_secret_for_instance(
        db, org_id=org_id, instance_id=inst.id, credential_ref=cfg.get("mcp_credential_ref"),
    )
    if cfg.get("mcp_credential_ref") and not bearer_token:
        return {"ok": False, "executed": False, "status": "denied",
                "message": "The configured tenant credential is unavailable."}

    started = time.monotonic()
    try:
        # Remote hints are untrusted. The client verifies the local registry,
        # active grant and live contract using this server-side context.
        res = (mcp_client or ASKMCPClient()).invoke_remote_http_tool(
            url=endpoint,
            tool_name=raw_name,
            arguments={"query": query},
            is_enabled=inst.is_enabled,
            grant_revoked=False,
            allowed_tools=[raw_name],
            is_read_only=True,
            requires_confirmation=False,
            approval_confirmed=False,
            approval_db=db,
            approval_org_id=org_id,
            approval_registry_id=selected.id,
            network_allowlist=allowlist,
            bearer_token=bearer_token,
            require_enabled_flag=True,
        )
        db.add(IntegrationUsage(
            instance_id=inst.id, organization_id=org_id, tool_name=namespaced,
            status="ok", duration_ms=int((time.monotonic() - started) * 1000), tokens_or_units=1,
        ))
        return {"ok": True, "executed": True, "status": "completed", "tool_name": raw_name,
                "namespaced_tool_name": namespaced, "instance_id": str(inst.id),
                "fenced_text": res.get("fenced_text", ""), "result": res.get("result")}
    except PluginSecurityError:
        logger.warning("MCP tool invocation blocked for org=%s tool=%s", org_id, namespaced, exc_info=True)
        db.add(IntegrationUsage(
            instance_id=inst.id, organization_id=org_id, tool_name=namespaced,
            status="error", duration_ms=int((time.monotonic() - started) * 1000), tokens_or_units=1,
        ))
        return {"ok": False, "executed": False, "status": "error",
                "tool_name": raw_name, "message": "The remote MCP tool request could not be completed."}
