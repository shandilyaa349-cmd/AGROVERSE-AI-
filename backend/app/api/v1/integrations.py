"""Section 7 optional integrations, plugin manifests, and MCP endpoints (/api/v1/integrations/*)."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import (
    ApprovalEvent,
    IntegrationCatalog,
    IntegrationCredential,
    IntegrationGrant,
    IntegrationHealthEvent,
    IntegrationInstance,
    IntegrationToolRegistry,
    IntegrationUsage,
    IntegrationVersion,
)
from app.schemas.ask import IntegrationConfigureBody
from app.security.ask_guards import (
    PluginSecurityError,
    SSRFBlockedError,
    sanitize_config_for_response,
    validate_plugin_manifest_security,
    validate_remote_mcp_url,
    validate_stdio_command,
)
from app.services.agent_action_policy import mcp_review_destination
from app.services.agent_approvals import content_hash, propose
from app.services.audit import record_audit_log
from app.services.sellbird_mcp import REVIEWED_TOOLS, SellbirdMCPAdapter
from app.services.vault import decrypt_vault_secret_value, store_vault_secret
from app.trade_ai.ask.integrations import BUILTIN_INTEGRATION_CATALOG, integrations_feature_enabled
from app.trade_ai.ask.mcp_client import mcp_client_enabled
from app.trade_ai.ask.ollama_client import OllamaChatClient
from app.trade_ai.ask.plugins import (
    BUILTIN_READONLY_PLUGIN_MANIFEST,
    compute_manifest_checksum,
    execute_builtin_apeda_plugin,
    validate_and_parse_manifest,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])

# Remote MCP metadata and tool names are untrusted. Tool names must be discovered
# and explicitly granted for the tenant; operation-bearing inputs are denied
# unless that exact tool/key/value tuple is added to this reviewed allowlist.
# Keep this empty until a live provider contract has been reviewed. It is an
# intentionally positive allowlist, not a word filter over remote descriptions.
_MCP_REVIEWED_OPERATIONS: dict[str, dict[str, frozenset[str]]] = {}
_MCP_OPERATION_ARGUMENT_KEYS = {"action", "operation", "command", "task", "mode"}
_MCP_CAMPAIGN_TOGGLE_KEYS = {
    "active",
    "is_active",
    "enabled",
    "is_enabled",
    "autopilot",
    "is_autopilot",
    "send",
    "send_now",
    "send_email",
    "send_campaign",
    "send_message",
    "send_sequence",
    "activate",
    "activate_campaign",
    "launch",
    "launch_campaign",
    "publish",
    "schedule",
    "schedule_send",
    "deliver",
    "dispatch",
    "dispatch_email",
}
_MCP_STATE_ARGUMENT_KEYS = {"status", "state"}
_MCP_INERT_STATES = {"draft", "paused", "inactive", "disabled", "completed", "archived"}


def _normalize_mcp_action_text(value: str) -> str:
    separated = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    return separated.replace("_", " ").replace("-", " ")


def _normalize_mcp_argument_key(value: str) -> str:
    normalized = _normalize_mcp_action_text(value).lower()
    return re.sub(r"\s+", "_", normalized).strip("_")


def _mcp_schema_control_paths(schema: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Return explicit operation/toggle fields from a JSON-schema properties tree."""
    if not isinstance(schema, dict):
        return []
    found: list[tuple[str, str]] = []
    for key, child in (schema.get("properties") or {}).items():
        normalized = _normalize_mcp_argument_key(str(key))
        path = f"{prefix}/{key}"
        if (
            normalized in _MCP_OPERATION_ARGUMENT_KEYS
            or normalized in _MCP_CAMPAIGN_TOGGLE_KEYS
            or normalized in _MCP_STATE_ARGUMENT_KEYS
            or normalized.endswith(("_status", "_state"))
        ):
            found.append((path, normalized))
        found.extend(_mcp_schema_control_paths(child, path))
    for key, child in (schema.get("$defs") or {}).items():
        found.extend(_mcp_schema_control_paths(child, f"{prefix}/$defs/{key}"))
    return found


def _mcp_contract_has_unreviewed_controls(tool_name: str, schema: Any) -> bool:
    """Reject action controls without an exact, locally reviewed tool allowlist."""
    if tool_name == "prospect_search":
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or not isinstance(fields.get("query"), dict):
            return True
        if fields["query"].get("type") != "string" or set(schema.get("required", [])) - {"query"}:
            return True
    reviewed = _MCP_REVIEWED_OPERATIONS.get(tool_name, {})
    for path, key in _mcp_schema_control_paths(schema):
        allowed = reviewed.get(path) or reviewed.get(key)
        if not allowed:
            return True
    return False


def _mcp_arguments_have_unreviewed_operation(tool_name: str, value: Any, prefix: str = "") -> bool:
    reviewed = _MCP_REVIEWED_OPERATIONS.get(tool_name, {})
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = _normalize_mcp_argument_key(str(key))
            path = f"{prefix}/{key}"
            if normalized in _MCP_OPERATION_ARGUMENT_KEYS:
                allowed = reviewed.get(path) or reviewed.get(normalized)
                if not allowed or not isinstance(child, str) or child.strip().lower() not in allowed:
                    return True
            if normalized in _MCP_CAMPAIGN_TOGGLE_KEYS:
                if (
                    child is True
                    or (isinstance(child, (int, float)) and not isinstance(child, bool) and child == 1)
                    or (isinstance(child, str) and child.strip().lower() in {"true", "yes", "1", "on"})
                ):
                    return True
            if normalized in _MCP_STATE_ARGUMENT_KEYS or normalized.endswith(("_status", "_state")):
                if not isinstance(child, str) or child.strip().lower() not in _MCP_INERT_STATES:
                    return True
            if _mcp_arguments_have_unreviewed_operation(tool_name, child, path):
                return True
        return False
    if isinstance(value, list):
        return any(
            _mcp_arguments_have_unreviewed_operation(tool_name, child, f"{prefix}/{index}")
            for index, child in enumerate(value)
        )
    return False


class MCPToolGrantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_names: list[str] = Field(min_length=1, max_length=50)
    tool_policies: dict[str, Literal["read_only", "draft_only", "crm_write"]]
    approval_confirmed: bool = False


class MCPToolInvokeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    approval_confirmed: bool = False
    approval_request_id: uuid.UUID | None = None


def _mcp_proposal_payload(inst, registry_row, tool_name: str, arguments: dict[str, Any], endpoint: str) -> dict:
    return {
        "instance_id": str(inst.id), "tool_name": tool_name, "arguments": arguments,
        "destination": mcp_review_destination(endpoint),
        "capability": registry_row.execution_policy,
        "contract_sha256": content_hash({"input": registry_row.input_schema_json,
                                          "output": registry_row.output_schema_json,
                                          "description": registry_row.description, "endpoint": endpoint}),
    }


def _mcp_context(db: Session, inst: IntegrationInstance, org_id: uuid.UUID):
    cat = db.get(IntegrationCatalog, inst.catalog_id)
    if not cat or cat.integration_type != "mcp_remote":
        raise HTTPException(status_code=422, detail="This integration is not a remote MCP server")
    if not integrations_feature_enabled() or not mcp_client_enabled():
        raise HTTPException(status_code=403, detail="Remote MCP integrations are disabled by policy")
    config = inst.config_json or {}
    endpoint = str(config.get("mcp_url") or "").strip()
    if not endpoint:
        raise HTTPException(status_code=409, detail="Configure an HTTPS MCP endpoint first")
    try:
        validate_remote_mcp_url(endpoint)
    except (SSRFBlockedError, PluginSecurityError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    allowed_domains = {str(value).strip().lower() for value in cat.network_allowlist_json or [] if value}
    endpoint_host = (urlparse(endpoint).hostname or "").lower()
    if not allowed_domains or not any(
        endpoint_host == domain or endpoint_host.endswith(f".{domain}") for domain in allowed_domains
    ):
        raise HTTPException(
            status_code=422, detail="MCP endpoint is outside this integration's network allowlist"
        )

    bearer_token = None
    credential_ref = config.get("mcp_credential_ref")
    if credential_ref:
        credential = (
            db.query(IntegrationCredential)
            .filter(
                IntegrationCredential.organization_id == org_id,
                IntegrationCredential.instance_id == inst.id,
                IntegrationCredential.credential_ref_name == str(credential_ref),
            )
            .order_by(desc(IntegrationCredential.created_at))
            .first()
        )
        scopes = set(credential.scopes_json or []) if credential else set()
        if not credential or "type:api_key" not in scopes or f"domain:{endpoint_host}" not in scopes:
            raise HTTPException(
                status_code=409,
                detail="MCP credential is unavailable or not scoped to the configured endpoint",
            )
        bearer_token = decrypt_vault_secret_value(credential)
    return cat, endpoint, bearer_token


def _mcp_instance_slug(cat: IntegrationCatalog, inst: IntegrationInstance) -> str:
    return f"{cat.slug}-{str(inst.id)[:8]}"


def _active_mcp_grant(db: Session, inst: IntegrationInstance, org_id: uuid.UUID) -> IntegrationGrant:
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
        raise HTTPException(status_code=403, detail="An active tenant integration grant is required")
    return grant


def _ensure_builtin_catalog(db: Session) -> None:
    existing = {c.slug for c in db.query(IntegrationCatalog).all()}
    added = False
    for item in BUILTIN_INTEGRATION_CATALOG:
        slug = item.slug
        if slug not in existing:
            db.add(
                IntegrationCatalog(
                    slug=slug,
                    name=item.name,
                    publisher=item.publisher,
                    semver=item.semver,
                    license_spdx=item.license_spdx,
                    integration_type=item.integration_type,
                    capabilities_json=list(item.capabilities),
                    config_schema_json={},
                    required_scopes_json=list(item.required_scopes),
                    network_allowlist_json=list(item.network_allowlist),
                    write_permissions_json=[],
                    checksum_sha256=None,
                    is_builtin=item.is_local_default,
                )
            )
            existing.add(slug)
            added = True

    parsed_builtin = validate_and_parse_manifest(BUILTIN_READONLY_PLUGIN_MANIFEST)
    plugin_slug = parsed_builtin.id
    if plugin_slug not in existing:
        db.add(
            IntegrationCatalog(
                slug=plugin_slug,
                name="APEDA Local Read-Only Source Plugin",
                publisher=parsed_builtin.publisher,
                semver=parsed_builtin.semver,
                license_spdx=parsed_builtin.license,
                integration_type=parsed_builtin.integration_type,
                capabilities_json=parsed_builtin.capabilities,
                config_schema_json=parsed_builtin.config_schema,
                required_scopes_json=parsed_builtin.required_auth_scopes,
                network_allowlist_json=parsed_builtin.network_allowlist,
                write_permissions_json=parsed_builtin.write_permissions,
                checksum_sha256=compute_manifest_checksum(BUILTIN_READONLY_PLUGIN_MANIFEST),
                is_builtin=True,
            )
        )
        added = True

    if added:
        db.commit()


def _serialize_instance(inst: IntegrationInstance, cat: IntegrationCatalog | None) -> dict:
    return {
        "id": str(inst.id),
        "catalog_id": str(inst.catalog_id),
        "slug": cat.slug if cat else None,
        "display_name": inst.display_name,
        "integration_type": cat.integration_type if cat else None,
        "status": inst.status,
        "is_enabled": inst.is_enabled,
        "active_version": inst.active_version,
        "config_json": sanitize_config_for_response(inst.config_json or {}),
        "consent_scopes_json": inst.consent_scopes_json or [],
        "last_health_at": inst.last_health_at.isoformat() if inst.last_health_at else None,
        "last_error": inst.last_error,
        "created_at": inst.created_at.isoformat(),
    }


def _get_org_instance(db: Session, instance_id: uuid.UUID, org_id: uuid.UUID) -> IntegrationInstance:
    inst = db.get(IntegrationInstance, instance_id)
    if not inst or inst.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration instance not found.")
    return inst


@router.get("/catalog")
def list_integration_catalog(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    set_rls_context(db, bypass=True)
    _ensure_builtin_catalog(db)
    items = db.query(IntegrationCatalog).order_by(IntegrationCatalog.name).all()
    return [
        {
            "id": str(c.id),
            "slug": c.slug,
            "name": c.name,
            "publisher": c.publisher,
            "semver": c.semver,
            "license_spdx": c.license_spdx,
            "integration_type": c.integration_type,
            "capabilities_json": c.capabilities_json,
            "config_schema_json": c.config_schema_json,
            "required_scopes_json": c.required_scopes_json,
            "network_allowlist_json": c.network_allowlist_json,
            "write_permissions_json": c.write_permissions_json,
            "checksum_sha256": c.checksum_sha256,
            "is_builtin": c.is_builtin,
        }
        for c in items
    ]


@router.post("/catalog/import", status_code=status.HTTP_201_CREATED)
def import_plugin_manifest(
    manifest: dict[str, Any],
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    try:
        parsed = validate_and_parse_manifest(manifest)
        validate_plugin_manifest_security(manifest)
    except (ValueError, PluginSecurityError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    set_rls_context(db, bypass=True)
    existing = db.query(IntegrationCatalog).filter(IntegrationCatalog.slug == parsed.id).first()
    if existing:
        existing.semver = parsed.semver
        existing.capabilities_json = parsed.capabilities
        existing.config_schema_json = parsed.config_schema
        existing.network_allowlist_json = parsed.network_allowlist
        existing.write_permissions_json = parsed.write_permissions
        existing.checksum_sha256 = parsed.checksum_sha256 or compute_manifest_checksum(manifest)
        cat = existing
    else:
        cat = IntegrationCatalog(
            slug=parsed.id,
            name=parsed.description[:120],
            publisher=parsed.publisher,
            semver=parsed.semver,
            license_spdx=parsed.license,
            integration_type=parsed.integration_type,
            capabilities_json=parsed.capabilities,
            config_schema_json=parsed.config_schema,
            required_scopes_json=parsed.required_auth_scopes,
            network_allowlist_json=parsed.network_allowlist,
            write_permissions_json=parsed.write_permissions,
            checksum_sha256=parsed.checksum_sha256 or compute_manifest_checksum(manifest),
            is_builtin=False,
        )
        db.add(cat)
    record_audit_log(
        db,
        action="integration.manifest_imported",
        resource_type="integration_catalog",
        resource_id=parsed.id,
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    return {
        "id": str(cat.id),
        "slug": cat.slug,
        "name": cat.name,
        "publisher": cat.publisher,
        "semver": cat.semver,
        "license_spdx": cat.license_spdx,
        "integration_type": cat.integration_type,
        "capabilities_json": cat.capabilities_json,
        "is_builtin": cat.is_builtin,
    }


@router.get("")
def list_org_integrations(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    instances = (
        db.query(IntegrationInstance)
        .filter(IntegrationInstance.organization_id == auth.org_id)
        .order_by(desc(IntegrationInstance.created_at))
        .all()
    )
    cats = {c.id: c for c in db.query(IntegrationCatalog).all()}
    return [_serialize_instance(i, cats.get(i.catalog_id)) for i in instances]


@router.post("/{slug}/install", status_code=status.HTTP_201_CREATED)
def install_integration(
    slug: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, bypass=True)
    _ensure_builtin_catalog(db)
    cat = db.query(IntegrationCatalog).filter(IntegrationCatalog.slug == slug).first()
    if not cat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Integration catalog item not found."
        )

    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    existing = (
        db.query(IntegrationInstance)
        .filter(
            IntegrationInstance.organization_id == auth.org_id,
            IntegrationInstance.catalog_id == cat.id,
        )
        .first()
    )
    if existing:
        return _serialize_instance(existing, cat)

    inst = IntegrationInstance(
        organization_id=auth.org_id,
        catalog_id=cat.id,
        display_name=cat.name,
        status="disabled" if cat.is_builtin else "not_configured",
        is_enabled=False,
        active_version=cat.semver,
        config_json={},
        consent_scopes_json=cat.required_scopes_json,
    )
    db.add(inst)
    db.flush()

    db.add(
        IntegrationVersion(
            instance_id=inst.id,
            organization_id=auth.org_id,
            semver=cat.semver,
            manifest_json={"slug": cat.slug, "capabilities": cat.capabilities_json},
            config_snapshot_json={},
            is_last_known_good=True,
        )
    )
    for cap in cat.capabilities_json or []:
        db.add(
            IntegrationToolRegistry(
                instance_id=inst.id,
                organization_id=auth.org_id,
                namespaced_tool_name=f"{cat.slug}:{cap}",
                description=f"{cat.name} capability: {cap}",
                input_schema_json={},
                is_read_only=(cap in {"search", "fetch", "read", "chat"}),
                requires_confirmation=(cap not in {"search", "fetch", "read"}),
                is_enabled=cat.is_builtin and cat.integration_type not in {"mcp_remote", "cloud_model", "business_connector"},
                execution_policy="blocked",
            )
        )
    db.commit()
    return _serialize_instance(inst, cat)


@router.post("/{instance_id}/configure")
def configure_integration(
    instance_id: uuid.UUID,
    payload: IntegrationConfigureBody,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = db.get(IntegrationCatalog, inst.catalog_id)

    cfg = dict(payload.config_json or {})
    old_cfg = dict(inst.config_json or {})
    if cat and cat.integration_type in {"mcp_remote", "cloud_model", "business_connector"} and auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=403, detail="Administrator approval is required to configure external integrations.")
    if cat and cat.integration_type == "mcp_remote":
        if auth.role not in {"admin", "moderator"}:
            raise HTTPException(
                status_code=403, detail="Administrator approval is required to configure remote MCP"
            )
        old_endpoint = str(old_cfg.get("mcp_url") or "").strip()
        new_endpoint = str(cfg.get("mcp_url") or "").strip()
        if old_endpoint and old_endpoint != new_endpoint:
            grants = (
                db.query(IntegrationGrant)
                .filter(
                    IntegrationGrant.instance_id == inst.id,
                    IntegrationGrant.organization_id == auth.org_id,
                    IntegrationGrant.revoked_at.is_(None),
                )
                .all()
            )
            for grant in grants:
                grant.revoked_at = datetime.now(timezone.utc)
                grant.allowed_tools_json = []
            registry = (
                db.query(IntegrationToolRegistry)
                .filter(
                    IntegrationToolRegistry.instance_id == inst.id,
                    IntegrationToolRegistry.organization_id == auth.org_id,
                )
                .all()
            )
            for tool in registry:
                if tool.namespaced_tool_name.startswith("mcp."):
                    tool.is_enabled = False
                    tool.execution_policy = "blocked"
            db.add(
                ApprovalEvent(
                    organization_id=auth.org_id,
                    actor_user_id=auth.user_id,
                    action_type="mcp_write_tool",
                    target_type="integration_instance",
                    target_id=str(inst.id),
                    decision="approved",
                    notes="MCP endpoint change revoked all previously granted tools.",
                )
            )
    if "mcp_url" in cfg and cfg["mcp_url"]:
        try:
            validate_remote_mcp_url(str(cfg["mcp_url"]))
        except (SSRFBlockedError, PluginSecurityError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    if "stdio_command" in cfg and cfg["stdio_command"]:
        try:
            validate_stdio_command(list(cfg["stdio_command"]))
        except PluginSecurityError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    inst.config_json = sanitize_config_for_response(cfg)
    if payload.consent_scopes_json:
        inst.consent_scopes_json = payload.consent_scopes_json

    if payload.secret_value:
        secret_name = payload.credential_ref_name or f"{cat.slug if cat else 'integration'}_secret"
        domain_scope = payload.credential_domain_scope
        if cat and cat.integration_type == "mcp_remote":
            endpoint_host = (urlparse(str(cfg.get("mcp_url") or "")).hostname or "").lower()
            if not endpoint_host:
                raise HTTPException(
                    status_code=422, detail="Configure a valid MCP endpoint before its credential"
                )
            if domain_scope and domain_scope.lower().strip() != endpoint_host:
                raise HTTPException(
                    status_code=422, detail="MCP credentials must be scoped to the endpoint host"
                )
            domain_scope = endpoint_host
            cfg["mcp_credential_ref"] = secret_name
            inst.config_json = sanitize_config_for_response(cfg)
        store_vault_secret(
            db,
            organization_id=auth.org_id,
            name=secret_name,
            secret_value=payload.secret_value,
            secret_type=payload.credential_secret_type or "api_key",
            domain_scope=domain_scope,
            instance_id=inst.id,
        )

    if inst.status == "not_configured":
        inst.status = "disabled"
    db.commit()
    return _serialize_instance(inst, cat)


@router.post("/{instance_id}/test")
def test_integration_connection(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = db.get(IntegrationCatalog, inst.catalog_id)
    if auth.role not in {"admin", "moderator"} and not (cat and cat.is_builtin and cat.integration_type != "mcp_remote"):
        raise HTTPException(status_code=403, detail="Administrator review is required to test integrations.")

    t0 = time.perf_counter()
    now = datetime.now(timezone.utc)
    if cat and cat.slug == BUILTIN_READONLY_PLUGIN_MANIFEST["id"]:
        out = execute_builtin_apeda_plugin("search", {"query": "rice"})
        status_res = "connected" if out.get("ok") else "failed"
        msg = (
            f"Built-in read-only plugin verified ({len(out.get('matches', out.get('records', [])))} records)."
        )
    elif cat and cat.integration_type == "local_model":
        from app.core.config import get_settings
        settings = get_settings()
        client = OllamaChatClient(base_url=settings.OLLAMA_BASE_URL, default_model=settings.OLLAMA_MODEL)
        reachable, models, error = client.list_installed_models()
        names = {str(item.get("name")) for item in models if isinstance(item, dict)}
        configured = settings.OLLAMA_MODEL in names or settings.OLLAMA_MODEL + ":latest" in names
        status_res = "connected" if reachable and configured else "degraded" if reachable else "failed"
        msg = "Ollama model list checked." if status_res == "connected" else (error or "Configured model is not installed.")
    elif cat and cat.integration_type == "mcp_remote":
        if not inst.is_enabled or not integrations_feature_enabled() or not mcp_client_enabled():
            status_res, msg = "disabled", "Remote MCP is disabled by policy or instance settings."
        else:
            try:
                _, endpoint, token = _mcp_context(db, inst, auth.org_id)
                adapter = SellbirdMCPAdapter(endpoint=endpoint, instance_slug=_mcp_instance_slug(cat, inst),
                    allowed_tools=(), network_allowlist=cat.network_allowlist_json or (), bearer_token=token)
                tools = adapter.discover(include_unallowed=True)
                status_res, msg = "connected", f"MCP discovery returned {len(tools)} tools. No tools were invoked."
            except (PluginSecurityError, HTTPException, OSError, ValueError) as exc:
                status_res, msg = "failed", f"MCP discovery failed ({type(exc).__name__})."
    else:
        has_cred = (
            db.query(IntegrationCredential).filter(IntegrationCredential.instance_id == inst.id).first()
            is not None
        )
        if not has_cred and not (inst.config_json or {}).get("mcp_url"):
            status_res = "not_configured"
            msg = "No credentials or endpoint configured; external provider remains disconnected."
        else:
            status_res = "degraded" if integrations_feature_enabled() else "disabled"
            msg = (
                "Credential ref present; external integrations flag is OFF (enable ASK_OPTIONAL_INTEGRATIONS_ENABLED=true to connect live)."
                if not integrations_feature_enabled()
                else "Configuration exists; this connector has no live connection probe."
            )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    inst.status = status_res
    inst.last_health_at = now
    inst.last_error = None if status_res == "connected" else msg

    db.add(
        IntegrationHealthEvent(
            instance_id=inst.id,
            organization_id=auth.org_id,
            status=status_res,
            latency_ms=latency_ms,
            message=msg,
            checked_at=now,
        )
    )
    db.commit()
    return {"status": status_res, "message": msg, "latency_ms": latency_ms}


@router.post("/{instance_id}/revoke")
def revoke_integration(instance_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth),
                       db: Session = Depends(get_rls_db)) -> dict:
    if auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=403, detail="Administrator review is required to revoke access.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    inst.is_enabled, inst.status = False, "disabled"
    db.query(IntegrationGrant).filter_by(instance_id=inst.id, organization_id=auth.org_id).filter(
        IntegrationGrant.revoked_at.is_(None)).update({"revoked_at": datetime.now(timezone.utc)})
    db.query(IntegrationCredential).filter_by(instance_id=inst.id, organization_id=auth.org_id).delete()
    db.query(IntegrationToolRegistry).filter_by(instance_id=inst.id, organization_id=auth.org_id).update(
        {"is_enabled": False, "execution_policy": "blocked"})
    db.add(ApprovalEvent(organization_id=auth.org_id, actor_user_id=auth.user_id,
        action_type="integration_enable", target_type="integration_instance", target_id=str(inst.id),
        decision="rejected", notes="Access revoked; stored instance credentials and tool grants removed."))
    db.commit()
    return {"status": "disabled", "credentials_revoked": True}


def _lifecycle_catalog(db: Session, inst: IntegrationInstance, auth: AuthContext) -> IntegrationCatalog:
    cat = db.get(IntegrationCatalog, inst.catalog_id)
    if not cat or (cat.integration_type in {"mcp_remote", "cloud_model", "business_connector"}
                   and auth.role not in {"admin", "moderator"}):
        raise HTTPException(status_code=403, detail="Administrator review required for external integration changes")
    return cat


@router.post("/{instance_id}/enable")
def enable_integration(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = _lifecycle_catalog(db, inst, auth)

    is_external = bool(cat and cat.integration_type in {"cloud_model", "mcp_remote", "business_connector"})
    if is_external and not integrations_feature_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="External optional integrations are disabled by policy (ASK_OPTIONAL_INTEGRATIONS_ENABLED=false).",
        )

    if cat.integration_type == "mcp_remote" and not mcp_client_enabled():
        raise HTTPException(status_code=403, detail="MCP client is disabled")
    inst.is_enabled = True
    if inst.status in {"disabled", "not_configured"}:
        inst.status = "connected" if (cat and cat.is_builtin) else "not_configured"
    db.add(
        IntegrationGrant(
            instance_id=inst.id,
            organization_id=auth.org_id,
            granted_by_user_id=auth.user_id,
            allowed_tools_json=[] if cat.integration_type == "mcp_remote" else cat.capabilities_json,
            allowed_data_destinations_json=[],
            budget_caps_json={},
        )
    )
    db.add(
        ApprovalEvent(
            organization_id=auth.org_id,
            actor_user_id=auth.user_id,
            action_type="integration_enable",
            target_type="integration_instance",
            target_id=str(inst.id),
            decision="approved",
        )
    )
    db.commit()
    return _serialize_instance(inst, cat)


@router.post("/{instance_id}/disable")
def disable_integration(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = _lifecycle_catalog(db, inst, auth)
    inst.is_enabled = False
    inst.status = "disabled"
    db.query(IntegrationGrant).filter(
        IntegrationGrant.instance_id == inst.id,
        IntegrationGrant.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)})
    db.commit()
    return _serialize_instance(inst, cat)


@router.post("/{instance_id}/rollback")
def rollback_integration(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = _lifecycle_catalog(db, inst, auth)
    lkg = (
        db.query(IntegrationVersion)
        .filter(
            IntegrationVersion.instance_id == inst.id,
            IntegrationVersion.is_last_known_good.is_(True),
        )
        .order_by(desc(IntegrationVersion.installed_at))
        .first()
    )
    if lkg:
        if cat.integration_type == "mcp_remote" and lkg.config_snapshot_json != inst.config_json:
            raise HTTPException(status_code=409, detail="Use MCP configuration review to restore a different endpoint")
        inst.active_version = lkg.semver
        inst.config_json = lkg.config_snapshot_json
    db.commit()
    return _serialize_instance(inst, cat)


@router.post("/{instance_id}/uninstall", status_code=status.HTTP_204_NO_CONTENT)
def uninstall_integration(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    _lifecycle_catalog(db, inst, auth)
    db.delete(inst)
    db.commit()


@router.get("/{instance_id}/tools")
def list_integration_tools(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    tools = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == auth.org_id,
        )
        .all()
    )
    return [
        {
            "id": str(t.id),
            "namespaced_tool_name": t.namespaced_tool_name,
            "description": t.description,
            "input_schema": t.input_schema_json,
            "output_schema": t.output_schema_json,
            "is_read_only": t.is_read_only,
            "execution_policy": t.execution_policy,
            "requires_confirmation": t.requires_confirmation,
            "is_enabled": t.is_enabled,
        }
        for t in tools
    ]


@router.post("/{instance_id}/mcp/discover")
def discover_mcp_tools(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, list[dict[str, Any]]]:
    """Discover and persist remote tool schemas as disabled until an admin grants them."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=403, detail="Administrator review is required to discover MCP tools")
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat, endpoint, bearer_token = _mcp_context(db, inst, auth.org_id)
    instance_slug = _mcp_instance_slug(cat, inst)
    adapter = SellbirdMCPAdapter(
        endpoint=endpoint,
        instance_slug=instance_slug,
        allowed_tools=(),
        network_allowlist=cat.network_allowlist_json or (),
        bearer_token=bearer_token,
    )
    try:
        discovered = adapter.discover(include_unallowed=True)
    except PluginSecurityError as exc:
        raise HTTPException(status_code=502, detail={"code": exc.code, "message": str(exc)}) from exc

    existing_rows = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == auth.org_id,
        )
        .all()
    )
    by_name = {row.namespaced_tool_name: row for row in existing_rows}
    active_grants = (
        db.query(IntegrationGrant)
        .filter(
            IntegrationGrant.instance_id == inst.id,
            IntegrationGrant.organization_id == auth.org_id,
            IntegrationGrant.revoked_at.is_(None),
        )
        .all()
    )
    active_names: set[str] = set()
    result: list[dict[str, Any]] = []
    for tool in discovered:
        name = tool["namespaced_tool_name"]
        active_names.add(name)
        row = by_name.get(name)
        new_output_schema = tool["output_schema"] or {}
        if row is None:
            row = IntegrationToolRegistry(
                instance_id=inst.id,
                organization_id=auth.org_id,
                namespaced_tool_name=name,
                is_enabled=False,
                execution_policy="blocked",
            )
            db.add(row)
        elif row.is_enabled and (
            row.input_schema_json != tool["input_schema"]
            or row.output_schema_json != new_output_schema
            or row.description != tool["description"]
        ):
            row.is_enabled = False
            row.execution_policy = "blocked"
            tool_name = tool["tool_name"]
            for grant in active_grants:
                grant.allowed_tools_json = [
                    existing for existing in grant.allowed_tools_json or [] if existing != tool_name
                ]
            db.add(
                ApprovalEvent(
                    organization_id=auth.org_id,
                    actor_user_id=auth.user_id,
                    action_type="mcp_write_tool",
                    target_type="integration_tool",
                    target_id=str(row.id),
                    decision="rejected",
                    notes="Discovered MCP tool contract changed; previous grant was revoked pending review.",
                )
            )
        row.description = tool["description"]
        row.input_schema_json = tool["input_schema"]
        row.output_schema_json = new_output_schema
        # Remote annotations are untrusted. Every remote tool is treated as
        # potentially mutating and requires per-call administrator approval.
        row.is_read_only = False
        row.requires_confirmation = True
        result.append(
            {
                "tool_name": tool["tool_name"],
                "namespaced_tool_name": name,
                "description": tool["description"],
                "input_schema": tool["input_schema"],
                "output_schema": tool["output_schema"],
                "server_read_only_hint": tool["is_read_only"],
                "is_read_only": False,
                "requires_confirmation": True,
                "disabled_by_policy": tool["tool_name"] not in REVIEWED_TOOLS
                or _mcp_contract_has_unreviewed_controls(tool["tool_name"], tool["input_schema"]),
                "execution_policy": row.execution_policy,
                "is_enabled": row.is_enabled,
            }
        )

    prefix = f"mcp.{instance_slug}."
    for row in existing_rows:
        if row.namespaced_tool_name.startswith(prefix) and row.namespaced_tool_name not in active_names:
            row.is_enabled = False
            row.execution_policy = "blocked"
            stale_tool_name = row.namespaced_tool_name.removeprefix(prefix)
            for grant in active_grants:
                grant.allowed_tools_json = [
                    existing for existing in grant.allowed_tools_json or [] if existing != stale_tool_name
                ]
    inst.status = "connected"
    inst.last_health_at = datetime.now(timezone.utc)
    inst.last_error = None
    db.commit()
    return {"tools": result}


@router.post("/{instance_id}/mcp/grant")
def grant_mcp_tools(
    instance_id: uuid.UUID,
    payload: MCPToolGrantBody,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, list[str]]:
    """Enable only explicitly reviewed discovered tools for this tenant instance."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    if auth.role not in {"admin", "moderator"}:
        raise HTTPException(status_code=403, detail="Administrator approval is required to grant MCP tools")
    if not integrations_feature_enabled() or not mcp_client_enabled():
        raise HTTPException(status_code=403, detail="Remote MCP integrations are disabled by policy")
    if not payload.approval_confirmed:
        raise HTTPException(status_code=409, detail="Explicit confirmation is required to grant MCP tools")
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = db.get(IntegrationCatalog, inst.catalog_id)
    if not cat or cat.integration_type != "mcp_remote" or not inst.is_enabled:
        raise HTTPException(status_code=409, detail="Enable and configure this remote MCP integration first")
    grant = _active_mcp_grant(db, inst, auth.org_id)
    tool_names = list(dict.fromkeys(name.strip() for name in payload.tool_names if name.strip()))
    if not tool_names:
        raise HTTPException(status_code=422, detail="At least one discovered tool name is required")
    policies = {name.strip(): policy for name, policy in payload.tool_policies.items()}
    if any(REVIEWED_TOOLS.get(name) != policy for name, policy in policies.items()):
        raise HTTPException(status_code=403, detail="Tool and capability require local review")
    if set(policies) != set(tool_names):
        raise HTTPException(
            status_code=422, detail="Choose an explicit capability policy for every granted tool"
        )
    prefix = f"mcp.{_mcp_instance_slug(cat, inst)}."
    rows = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == auth.org_id,
        )
        .all()
    )
    discovered = {
        row.namespaced_tool_name.removeprefix(prefix): row
        for row in rows
        if row.namespaced_tool_name.startswith(prefix)
    }
    if set(tool_names) - set(discovered):
        raise HTTPException(status_code=422, detail="Every granted tool must have a discovered schema")
    for name, row in discovered.items():
        if name in tool_names and _mcp_contract_has_unreviewed_controls(
            name, getattr(row, "input_schema_json", {})
        ):
            raise HTTPException(
                status_code=403,
                detail=f"Tool {name!r} exposes a prohibited outbound or campaign action",
            )
        row.is_enabled = name in tool_names
        row.execution_policy = policies[name] if name in tool_names else "blocked"
        # Only the locally reviewed capability can grant read-only execution.
        row.is_read_only = row.execution_policy == "read_only"
        row.requires_confirmation = not row.is_read_only
    grant.allowed_tools_json = tool_names
    db.add(
        ApprovalEvent(
            organization_id=auth.org_id,
            actor_user_id=auth.user_id,
            action_type="mcp_write_tool",
            target_type="integration_instance",
            target_id=str(inst.id),
            decision="approved",
            notes="Granted locally reviewed MCP capabilities: "
            + ", ".join(f"{name}:{policy}" for name, policy in policies.items()),
        )
    )
    db.commit()
    return {"granted_tools": tool_names}


@router.post("/{instance_id}/mcp/invoke")
def invoke_mcp_tool(
    instance_id: uuid.UUID,
    payload: MCPToolInvokeBody,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, Any]:
    """Invoke a granted tool; write tools still require per-call human confirmation."""
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat, endpoint, bearer_token = _mcp_context(db, inst, auth.org_id)
    if not inst.is_enabled:
        raise HTTPException(status_code=403, detail="Integration instance is disabled")
    grant = _active_mcp_grant(db, inst, auth.org_id)
    prefix = f"mcp.{_mcp_instance_slug(cat, inst)}."
    registry_row = (
        db.query(IntegrationToolRegistry)
        .filter(
            IntegrationToolRegistry.instance_id == inst.id,
            IntegrationToolRegistry.organization_id == auth.org_id,
            IntegrationToolRegistry.namespaced_tool_name == f"{prefix}{payload.tool_name}",
            IntegrationToolRegistry.is_enabled.is_(True),
        )
        .first()
    )
    if registry_row is None or payload.tool_name not in (grant.allowed_tools_json or []):
        raise HTTPException(status_code=403, detail="Tool is not granted to this tenant integration")
    if not registry_row.execution_policy or REVIEWED_TOOLS.get(payload.tool_name) != registry_row.execution_policy:
        raise HTTPException(status_code=403, detail="Tool has no locally reviewed execution capability")
    if _mcp_contract_has_unreviewed_controls(
        payload.tool_name, getattr(registry_row, "input_schema_json", {})
    ) or _mcp_arguments_have_unreviewed_operation(payload.tool_name, payload.arguments):
        raise HTTPException(
            status_code=403,
            detail="MCP operation controls require an exact reviewed tool/action allowlist",
        )
    if auth.role not in {
        "admin",
        "moderator",
    }:
        raise HTTPException(
            status_code=403, detail="Administrator review is required for this mutating MCP tool"
        )
    if not payload.approval_confirmed:
        raise HTTPException(
            status_code=409, detail="Explicit per-call confirmation is required for this MCP tool"
        )

    serialized_arguments = json.dumps(payload.arguments, sort_keys=True, separators=(",", ":"))
    if len(serialized_arguments.encode("utf-8")) > 16_384:
        raise HTTPException(status_code=413, detail="MCP tool arguments exceed the 16 KiB limit")
    # The only currently reviewed remote contract is a bounded, read-only search.
    if (payload.tool_name != "prospect_search" or set(payload.arguments) != {"query"}
            or not isinstance(payload.arguments.get("query"), str)
            or not 1 <= len(payload.arguments["query"].strip()) <= 2000):
        raise HTTPException(status_code=422, detail="Arguments must contain only a bounded search query.")
    proposal = _mcp_proposal_payload(inst, registry_row, payload.tool_name, payload.arguments, endpoint)
    if payload.approval_request_id is None:
        approval = propose(db, org_id=auth.org_id, user_id=auth.user_id, action="mcp_call",
                           target=str(registry_row.id), payload=proposal)
        db.commit()
        return {"status": "pending_approval", "approval_request_id": str(approval.id), "executed": False}

    adapter = SellbirdMCPAdapter(
        endpoint=endpoint,
        instance_slug=_mcp_instance_slug(cat, inst),
        allowed_tools=grant.allowed_tools_json or [],
        network_allowlist=cat.network_allowlist_json or (),
        bearer_token=bearer_token,
    )
    started_at = time.perf_counter()
    try:
        discovered = adapter.discover()
        live_tool = next((tool for tool in discovered if tool["tool_name"] == payload.tool_name), None)
        schema_changed = live_tool is None or (
            live_tool["input_schema"] != registry_row.input_schema_json
            or (live_tool["output_schema"] or {}) != registry_row.output_schema_json
            or live_tool["description"] != registry_row.description
        )
        if schema_changed:
            registry_row.is_enabled = False
            registry_row.execution_policy = "blocked"
            grant.allowed_tools_json = [
                name for name in grant.allowed_tools_json or [] if name != payload.tool_name
            ]
            db.add(
                ApprovalEvent(
                    organization_id=auth.org_id,
                    actor_user_id=auth.user_id,
                    action_type="mcp_write_tool",
                    target_type="integration_tool",
                    target_id=str(registry_row.id),
                    decision="rejected",
                    notes="Live MCP tool contract drifted from the reviewed schema; grant revoked.",
                )
            )
            db.add(
                IntegrationUsage(
                    instance_id=inst.id,
                    organization_id=auth.org_id,
                    tool_name=payload.tool_name,
                    status="denied",
                    duration_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
                    tokens_or_units=0,
                )
            )
            db.commit()
            raise HTTPException(
                status_code=409, detail="MCP tool contract changed; rediscover and review it before use"
            )
        # The guarded client validates and consumes the exact approval before
        # the remote call. Passing its context avoids consuming it twice.
        result = adapter.invoke(
            tool_name=payload.tool_name,
            arguments=payload.arguments,
            approval_confirmed=payload.approval_confirmed,
            approval_db=db,
            approval_org_id=auth.org_id,
            approval_request_id=payload.approval_request_id,
            approval_registry_id=registry_row.id,
        )
    except PluginSecurityError as exc:
        usage_status = (
            "denied"
            if exc.code
            in {"confirmation_required", "tool_scope_denied", "integration_disabled", "grant_revoked"}
            else "error"
        )
        db.add(
            IntegrationUsage(
                instance_id=inst.id,
                organization_id=auth.org_id,
                tool_name=payload.tool_name,
                status=usage_status,
                duration_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
                tokens_or_units=0,
            )
        )
        db.commit()
        status_code = 409 if exc.code == "confirmation_required" else 403 if usage_status == "denied" else 502
        raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": str(exc)}) from exc

    db.add(ApprovalEvent(organization_id=auth.org_id, actor_user_id=auth.user_id,
                         action_type="mcp_write_tool", target_type="integration_tool",
                         target_id=str(registry_row.id), decision="approved",
                         notes=f"Used approval {payload.approval_request_id} for {payload.tool_name}"))
    db.add(
        IntegrationUsage(
            instance_id=inst.id,
            organization_id=auth.org_id,
            tool_name=payload.tool_name,
            status="ok",
            duration_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
            tokens_or_units=0,
        )
    )
    db.commit()
    return {
        "tool_name": payload.tool_name,
        "result": result["result"],
        "fenced_text": result["fenced_text"],
        "injection_signals": result["injection_signals"],
    }


@router.get("/{instance_id}/usage")
def list_integration_usage(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[dict]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    usage = (
        db.query(IntegrationUsage)
        .filter(IntegrationUsage.instance_id == inst.id)
        .order_by(desc(IntegrationUsage.created_at))
        .limit(50)
        .all()
    )
    return [
        {
            "id": str(u.id),
            "tool_name": u.tool_name,
            "status": u.status,
            "duration_ms": u.duration_ms,
            "tokens_or_units": u.tokens_or_units,
            "created_at": u.created_at.isoformat(),
        }
        for u in usage
    ]
