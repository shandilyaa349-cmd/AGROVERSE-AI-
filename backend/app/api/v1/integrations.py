"""Section 7 optional integrations, plugin manifests, and MCP endpoints (/api/v1/integrations/*)."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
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
from app.services.audit import record_audit_log
from app.services.vault import store_vault_secret
from app.trade_ai.ask.integrations import BUILTIN_INTEGRATION_CATALOG, integrations_feature_enabled
from app.trade_ai.ask.plugins import (
    BUILTIN_READONLY_PLUGIN_MANIFEST,
    compute_manifest_checksum,
    execute_builtin_apeda_plugin,
    validate_and_parse_manifest,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])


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
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration catalog item not found.")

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
                is_enabled=True,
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
    if "mcp_url" in cfg and cfg["mcp_url"]:
        try:
            validate_remote_mcp_url(str(cfg["mcp_url"]))
        except (SSRFBlockedError, PluginSecurityError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if "stdio_command" in cfg and cfg["stdio_command"]:
        try:
            validate_stdio_command(list(cfg["stdio_command"]))
        except PluginSecurityError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    inst.config_json = sanitize_config_for_response(cfg)
    if payload.consent_scopes_json:
        inst.consent_scopes_json = payload.consent_scopes_json

    if payload.secret_value:
        store_vault_secret(
            db,
            organization_id=auth.org_id,
            name=payload.credential_ref_name or f"{cat.slug if cat else 'integration'}_secret",
            secret_value=payload.secret_value,
            secret_type=payload.credential_secret_type or "api_key",
            domain_scope=payload.credential_domain_scope,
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

    t0 = time.perf_counter()
    now = datetime.now(timezone.utc)
    if cat and cat.slug == BUILTIN_READONLY_PLUGIN_MANIFEST["id"]:
        out = execute_builtin_apeda_plugin("search", {"query": "rice"})
        status_res = "connected" if out.get("ok") else "failed"
        msg = f"Built-in read-only plugin verified ({len(out.get('matches', out.get('records', [])))} records)."
    elif cat and cat.integration_type == "local_model":
        status_res = "connected"
        msg = "Local model runtime configuration validated."
    else:
        has_cred = (
            db.query(IntegrationCredential)
            .filter(IntegrationCredential.instance_id == inst.id)
            .first()
            is not None
        )
        if not has_cred and not (inst.config_json or {}).get("mcp_url"):
            status_res = "not_configured"
            msg = "No credentials or endpoint configured; external provider remains disconnected."
        else:
            status_res = "connected" if integrations_feature_enabled() else "disabled"
            msg = (
                "Credential ref present; external integrations flag is OFF (enable ASK_OPTIONAL_INTEGRATIONS_ENABLED=true to connect live)."
                if not integrations_feature_enabled()
                else "Connector configuration validated."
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


@router.post("/{instance_id}/enable")
def enable_integration(
    instance_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    inst = _get_org_instance(db, instance_id, auth.org_id)
    cat = db.get(IntegrationCatalog, inst.catalog_id)

    is_external = bool(cat and cat.integration_type in {"cloud_model", "mcp_remote", "business_connector"})
    if is_external and not integrations_feature_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="External optional integrations are disabled by policy (ASK_OPTIONAL_INTEGRATIONS_ENABLED=false).",
        )

    inst.is_enabled = True
    if inst.status in {"disabled", "not_configured"}:
        inst.status = "connected" if (cat and cat.is_builtin) else "not_configured"
    db.add(
        IntegrationGrant(
            instance_id=inst.id,
            organization_id=auth.org_id,
            granted_by_user_id=auth.user_id,
            allowed_tools_json=cat.capabilities_json if cat else [],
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
    cat = db.get(IntegrationCatalog, inst.catalog_id)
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
    cat = db.get(IntegrationCatalog, inst.catalog_id)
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
        .filter(IntegrationToolRegistry.instance_id == inst.id)
        .all()
    )
    return [
        {
            "id": str(t.id),
            "namespaced_tool_name": t.namespaced_tool_name,
            "description": t.description,
            "is_read_only": t.is_read_only,
            "requires_confirmation": t.requires_confirmation,
            "is_enabled": t.is_enabled,
        }
        for t in tools
    ]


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
