"""Section 7 Plugin Manifest (`agroverse.plugin.v1`), built-in local example, and isolated subprocess runner."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.security.ask_guards import (
    PluginSecurityError,
    validate_plugin_manifest_security,
    wrap_untrusted_content,
)

from .providers import SECTION_57_SOURCES
from .schemas import PluginManifestV1

MAX_PLUGIN_STDOUT_BYTES = 262_144  # 256 KiB


def compute_manifest_checksum(manifest_dict: dict[str, Any]) -> str:
    """Deterministic SHA-256 checksum over canonical manifest fields (excluding checksum_sha256)."""
    payload = {k: v for k, v in manifest_dict.items() if k != "checksum_sha256"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _build_builtin_apeda_manifest() -> dict[str, Any]:
    raw: dict[str, Any] = {
        "schema_version": "agroverse.plugin.v1",
        "id": "ag-source-apeda-local",
        "publisher": "agroverse-core",
        "semver": "1.0.0",
        "description": "Read-only local APEDA & India agriculture source metadata adapter.",
        "license": "MIT",
        "integration_type": "plugin_manifest",
        "capabilities": ["search", "fetch"],
        "config_schema": {
            "type": "object",
            "properties": {"cache_ttl_seconds": {"type": "integer", "default": 3600}},
        },
        "required_auth_scopes": ["read:trade_sources"],
        "network_allowlist": ["apeda.gov.in", "agriexchange.apeda.gov.in"],
        "write_permissions": [],
        "min_agroverse_version": "1.0.0",
    }
    raw["checksum_sha256"] = compute_manifest_checksum(raw)
    return raw


BUILTIN_READONLY_PLUGIN_MANIFEST: dict[str, Any] = _build_builtin_apeda_manifest()


def validate_and_parse_manifest(manifest: dict[str, Any], *, verify_checksum: bool = False) -> PluginManifestV1:
    """Validate `agroverse.plugin.v1` security policy and schema."""
    validate_plugin_manifest_security(manifest)
    parsed = PluginManifestV1.model_validate(manifest)
    if verify_checksum:
        expected = compute_manifest_checksum(manifest)
        if parsed.checksum_sha256 != expected:
            raise PluginSecurityError("checksum_mismatch", "Plugin manifest checksum_sha256 mismatch.")
    return parsed


def execute_builtin_apeda_plugin(action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute the built-in read-only local APEDA/India source plugin with untrusted data tagging."""
    if action not in {"search", "health"}:
        raise PluginSecurityError("unsupported_plugin_action", f"Read-only plugin does not allow '{action}'.")
    if action == "health":
        return {"ok": True, "plugin_id": "ag-source-apeda-local", "mode": "read_only_local"}

    query = str(params.get("query", "")).lower().strip()
    matches = []
    for src in SECTION_57_SOURCES:
        if src.jurisdiction != "IN":
            continue
        if not query or query in src.name.lower() or query in src.notes.lower() or "apeda" in src.source_key:
            matches.append(
                {
                    "source_key": src.source_key,
                    "name": src.name,
                    "url": src.base_url,
                    "access_mode": src.access_mode,
                    "license_terms": src.license_terms,
                }
            )
    fenced = wrap_untrusted_content(json.dumps(matches), source_label="plugin:ag-source-apeda-local")
    return {
        "ok": True,
        "plugin_id": "ag-source-apeda-local",
        "results": matches[:10],
        "fenced_summary": fenced["wrapped_text"],
    }


class IsolatedPluginRunner:
    """Runs approved plugin scripts in an isolated Python subprocess with stripped env & caps."""

    def __init__(
        self,
        *,
        allowed_scripts_dir: Path | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.allowed_scripts_dir = (
            allowed_scripts_dir
            or Path(__file__).resolve().parent
        ).resolve()
        self.timeout_seconds = timeout_seconds

    def run_builtin(self, plugin_id: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if plugin_id != "ag-source-apeda-local":
            raise PluginSecurityError("unknown_builtin_plugin", f"Unknown built-in plugin '{plugin_id}'.")
        return execute_builtin_apeda_plugin(action, params)

    def run_subprocess_json(
        self,
        *,
        script_path: Path,
        manifest: PluginManifestV1,
        request_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute an approved local plugin entrypoint in an isolated, secret-free subprocess."""
        resolved_script = script_path.resolve()
        try:
            resolved_script.relative_to(self.allowed_scripts_dir)
        except ValueError as exc:
            raise PluginSecurityError(
                "plugin_path_outside_allowlist",
                "Plugin script must reside inside the approved plugin directory.",
            ) from exc

        if not resolved_script.exists() or not resolved_script.is_file():
            raise PluginSecurityError("plugin_script_missing", "Approved plugin script does not exist.")

        # Strip ALL parent secrets (DB DSNs, JWT keys, Vault keys, API keys) from child env.
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "PYTHONIOENCODING": "utf-8",
            "AGROVERSE_PLUGIN_ID": manifest.id,
        }
        stdin_bytes = json.dumps(request_payload).encode("utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(resolved_script)],
                input=stdin_bytes,
                capture_output=True,
                env=safe_env,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PluginSecurityError("plugin_timeout", "Plugin subprocess timed out.") from exc

        if proc.returncode != 0:
            raise PluginSecurityError(
                "plugin_crashed",
                f"Plugin subprocess exited with code {proc.returncode}.",
            )
        if len(proc.stdout) > MAX_PLUGIN_STDOUT_BYTES:
            raise PluginSecurityError("plugin_output_oversize", "Plugin subprocess stdout exceeded 256 KiB cap.")

        try:
            parsed = json.loads(proc.stdout.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise PluginSecurityError("plugin_malformed_output", "Plugin emitted invalid JSON.") from exc

        if not isinstance(parsed, dict):
            raise PluginSecurityError("plugin_malformed_output", "Plugin JSON output must be an object.")

        fenced = wrap_untrusted_content(json.dumps(parsed), source_label=f"plugin:{manifest.id}")
        return {
            "ok": True,
            "plugin_id": manifest.id,
            "data": parsed,
            "fenced_text": fenced["wrapped_text"],
            "injection_signals": fenced["injection_signals"],
        }


class PluginLifecycleManager:
    """Manages staged plugin install, health-tested activation, and last-known-good rollback."""

    def __init__(self, runner: IsolatedPluginRunner | None = None) -> None:
        self.runner = runner or IsolatedPluginRunner()
        self._installed: dict[str, dict[str, Any]] = {}

    def stage_install(self, manifest_dict: dict[str, Any], *, verify_checksum: bool = True) -> dict[str, Any]:
        parsed = validate_and_parse_manifest(manifest_dict, verify_checksum=verify_checksum)
        prev = self._installed.get(parsed.id)
        lkg = prev.get("active") if prev else None
        record = {
            "plugin_id": parsed.id,
            "staged": parsed.model_dump(),
            "active": prev.get("active") if prev else None,
            "last_known_good": lkg,
            "status": "installed" if not (prev and prev.get("active")) else "update_available",
        }
        self._installed[parsed.id] = record
        return record

    def activate_if_healthy(self, plugin_id: str) -> dict[str, Any]:
        rec = self._installed.get(plugin_id)
        if not rec or not rec.get("staged"):
            raise KeyError(f"No staged plugin '{plugin_id}'")
        if plugin_id == "ag-source-apeda-local":
            health = self.runner.run_builtin(plugin_id, "health", {})
            if not health.get("ok"):
                raise PluginSecurityError("health_check_failed", "Plugin health check failed prior to activation.")
        if rec.get("active"):
            rec["last_known_good"] = rec["active"]
        rec["active"] = rec["staged"]
        rec["staged"] = None
        rec["status"] = "connected"
        return rec

    def rollback(self, plugin_id: str) -> dict[str, Any]:
        rec = self._installed.get(plugin_id)
        if not rec or not rec.get("last_known_good"):
            raise PluginSecurityError("no_rollback_version", f"No last-known-good version recorded for '{plugin_id}'.")
        rec["active"] = rec["last_known_good"]
        rec["staged"] = None
        rec["status"] = "connected"
        return rec
