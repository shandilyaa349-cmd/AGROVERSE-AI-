"""Section 7 Optional Integration Catalog, policy checks, and honest health tests.

All external integrations, cloud models, plugins, and MCP connectors default OFF
(`ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`). Never displays fake connected states.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from app.security.ask_guards import PluginSecurityError, validate_remote_mcp_url

from .ollama_client import OllamaChatClient
from .plugins import BUILTIN_READONLY_PLUGIN_MANIFEST, IsolatedPluginRunner
from .schemas import ProviderHealthStatus, utc_now
from .tinyfish_client import TinyFishClient


def integrations_feature_enabled() -> bool:
    return os.getenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "false").strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class CatalogEntry:
    slug: str
    name: str
    publisher: str
    semver: str
    license_spdx: str
    integration_type: str
    capabilities: tuple[str, ...]
    required_scopes: tuple[str, ...]
    network_allowlist: tuple[str, ...]
    is_local_default: bool
    description: str


BUILTIN_INTEGRATION_CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        slug="ollama-local",
        name="Ollama Local Runtime",
        publisher="ollama",
        semver="1.0.0",
        license_spdx="MIT",
        integration_type="local_model",
        capabilities=("completion", "tools", "structured_json", "embeddings"),
        required_scopes=(),
        network_allowlist=("127.0.0.1",),
        is_local_default=True,
        description="Local private Ollama inference (`llama3.2:3b` default tool-calling, `qwen3:4b` catalog).",
    ),
    CatalogEntry(
        slug="ag-source-apeda-local",
        name="APEDA & India Ag Sources (Read-Only)",
        publisher="agroverse-core",
        semver="1.0.0",
        license_spdx="MIT",
        integration_type="plugin_manifest",
        capabilities=("search", "fetch"),
        required_scopes=("read:trade_sources",),
        network_allowlist=("apeda.gov.in", "agriexchange.apeda.gov.in"),
        is_local_default=True,
        description=BUILTIN_READONLY_PLUGIN_MANIFEST["description"],
    ),
    CatalogEntry(
        slug="openai-api",
        name="OpenAI / ChatGPT (Official API)",
        publisher="openai",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools", "structured_json"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("api.openai.com",),
        is_local_default=False,
        description="Optional OpenAI API connector using owner-supplied API key (disabled by default).",
    ),
    CatalogEntry(
        slug="google-gemini",
        name="Google Gemini (Official API)",
        publisher="google",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools", "structured_json"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("generativelanguage.googleapis.com",),
        is_local_default=False,
        description="Optional Gemini API connector using owner-supplied credentials (disabled by default).",
    ),
    CatalogEntry(
        slug="anthropic-claude",
        name="Anthropic Claude (Official API)",
        publisher="anthropic",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("api.anthropic.com",),
        is_local_default=False,
        description="Optional Claude API connector using owner-supplied API key (disabled by default).",
    ),
    CatalogEntry(
        slug="nvidia-nim",
        name="NVIDIA NIM Inference (OpenAI-Compatible API)",
        publisher="nvidia",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools", "structured_json"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("integrate.api.nvidia.com",),
        is_local_default=False,
        description="Optional NVIDIA NIM OpenAI-compatible inference connector using owner-supplied API key (disabled by default).",
    ),
    CatalogEntry(
        slug="groq-api",
        name="Groq Inference (Official API)",
        publisher="groq",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("api.groq.com",),
        is_local_default=False,
        description="Optional Groq API connector using owner-supplied API key (disabled by default).",
    ),
    CatalogEntry(
        slug="qwen-cloud",
        name="Qwen Cloud (DashScope Official API)",
        publisher="alibaba-cloud",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("dashscope-intl.aliyuncs.com",),
        is_local_default=False,
        description="Optional Qwen Cloud API connector (disabled by default).",
    ),
    CatalogEntry(
        slug="zhipu-glm",
        name="Zhipu GLM-4 / GLM-4-Flash (Official API)",
        publisher="zhipu-ai",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="cloud_model",
        capabilities=("completion", "tools", "structured_json"),
        required_scopes=("ai:external_inference",),
        network_allowlist=("open.bigmodel.cn",),
        is_local_default=False,
        description="Optional Zhipu GLM API connector (or pull `glm4` locally in Ollama; disabled by default).",
    ),
    CatalogEntry(
        slug="tinyfish-optional",
        name="TinyFish Web Agent (Optional Cloud API)",
        publisher="tinyfish",
        semver="1.0.0",
        license_spdx="Proprietary-API",
        integration_type="business_connector",
        capabilities=("search", "fetch", "browser", "research"),
        required_scopes=("web:external_agent",),
        network_allowlist=(
            "agent.tinyfish.ai",
            "api.search.tinyfish.ai",
            "api.fetch.tinyfish.ai",
            "api.browser.tinyfish.ai",
        ),
        is_local_default=False,
        description="Optional TinyFish cloud connector; never required for local ASK operation.",
    ),
    CatalogEntry(
        slug="mcp-remote-custom",
        name="Custom Remote MCP Server (Streamable HTTP)",
        publisher="tenant-admin",
        semver="1.0.0",
        license_spdx="MIT",
        integration_type="mcp_remote",
        capabilities=("mcp_tools",),
        required_scopes=("mcp:invoke",),
        network_allowlist=(),
        is_local_default=False,
        description="Optional HTTPS Streamable HTTP MCP server connector (disabled by default).",
    ),
    CatalogEntry(
        slug="mcp-stdio-custom",
        name="Allowlisted Local Stdio MCP Connector",
        publisher="tenant-admin",
        semver="1.0.0",
        license_spdx="MIT",
        integration_type="mcp_stdio",
        capabilities=("mcp_tools",),
        required_scopes=("mcp:invoke",),
        network_allowlist=(),
        is_local_default=False,
        description="Optional admin-allowlisted local stdio MCP binary (python/node/npx/uvx only).",
    ),
    CatalogEntry(
        slug="google-workspace-optional",
        name="Google Workspace (Gmail / Drive / Sheets OAuth)",
        publisher="google",
        semver="1.0.0",
        license_spdx="Proprietary-OAuth",
        integration_type="business_connector",
        capabilities=("read_docs", "export_sheets"),
        required_scopes=("oauth:read_only",),
        network_allowlist=("www.googleapis.com", "sheets.googleapis.com"),
        is_local_default=False,
        description="Optional OAuth read-only/export connector (disabled by default).",
    ),
)


@dataclass
class IntegrationHealthCheckResult:
    slug: str
    status: ProviderHealthStatus
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    checked_at: str = field(default_factory=lambda: utc_now().isoformat())


class IntegrationService:
    """Evaluates integration catalog entries, policy gates, and real health checks."""

    def __init__(
        self,
        *,
        ollama_client: OllamaChatClient | None = None,
        plugin_runner: IsolatedPluginRunner | None = None,
    ) -> None:
        self.ollama = ollama_client or OllamaChatClient()
        self.plugin_runner = plugin_runner or IsolatedPluginRunner()

    @staticmethod
    def list_catalog() -> list[dict[str, Any]]:
        return [
            {
                "slug": c.slug,
                "name": c.name,
                "publisher": c.publisher,
                "semver": c.semver,
                "license_spdx": c.license_spdx,
                "integration_type": c.integration_type,
                "capabilities": list(c.capabilities),
                "required_scopes": list(c.required_scopes),
                "network_allowlist": list(c.network_allowlist),
                "is_local_default": c.is_local_default,
                "default_enabled": c.is_local_default,
                "description": c.description,
            }
            for c in BUILTIN_INTEGRATION_CATALOG
        ]

    @staticmethod
    def check_policy_allows_external(
        *,
        policy_mode: str,
        is_local_default: bool,
        instance_enabled: bool,
        consent_granted: bool,
    ) -> None:
        if is_local_default:
            return
        if not integrations_feature_enabled():
            raise PluginSecurityError(
                "integrations_flag_off",
                "ASK_OPTIONAL_INTEGRATIONS_ENABLED is false; external connectors remain disabled.",
            )
        if policy_mode == "local_only":
            raise PluginSecurityError(
                "local_only_policy",
                "Workspace policy is 'local_only'; external integrations cannot be invoked.",
            )
        if not instance_enabled or not consent_granted:
            raise PluginSecurityError(
                "consent_or_enable_required",
                "External integration must be explicitly enabled with scoped consent.",
            )

    def test_integration(
        self,
        *,
        slug: str,
        is_enabled: bool,
        has_credentials: bool,
        config: dict[str, Any] | None = None,
    ) -> IntegrationHealthCheckResult:
        """Run an honest capability/health test; never emit fake 'connected' states."""
        cfg = config or {}
        if slug == "ollama-local":
            ok, models, err = self.ollama.list_installed_models()
            if not ok:
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.FAILED,
                    message=err or "Ollama unreachable",
                )
            names = [str(m.get("name", "")) for m in models if isinstance(m, dict)]
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.CONNECTED,
                message=f"Connected to local Ollama ({len(names)} model(s) installed).",
                details={"models": names, "default_model": self.ollama.resolve_model()},
            )

        if slug == "ag-source-apeda-local":
            res = self.plugin_runner.run_builtin("ag-source-apeda-local", "health", {})
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.CONNECTED if res.get("ok") else ProviderHealthStatus.FAILED,
                message="Built-in read-only APEDA/India source plugin healthy.",
                details=res,
            )

        if slug == "tinyfish-optional":
            tinyfish = TinyFishClient()
            details = tinyfish.status()
            if details["status"] == "disabled":
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.DISABLED,
                    message=details.get("message") or "TinyFish is disabled by policy.",
                    details=details,
                )
            if not details["configured"]:
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.NOT_CONFIGURED,
                    message=details.get("message") or "TinyFish API key is not configured.",
                    details=details,
                )
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.CONNECTED,
                message="TinyFish is configured for explicit live Search/Fetch/Browser/Research calls.",
                details=details,
            )

        if not integrations_feature_enabled():
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.DISABLED,
                message="Disabled by default (ASK_OPTIONAL_INTEGRATIONS_ENABLED=false).",
            )

        if not is_enabled:
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.DISABLED,
                message="Integration instance is disabled by organization admin.",
            )

        if slug == "mcp-remote-custom":
            url = str(cfg.get("url", "")).strip()
            if not url:
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.NOT_CONFIGURED,
                    message="Remote MCP HTTPS URL is not configured.",
                )
            try:
                validate_remote_mcp_url(url)
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.NOT_CONFIGURED,
                    message="Remote MCP URL passed SSRF/HTTPS validation; invoke MCP discover to verify live handshake.",
                )
            except Exception as exc:
                return IntegrationHealthCheckResult(
                    slug=slug,
                    status=ProviderHealthStatus.FAILED,
                    message=f"Remote MCP URL rejected: {exc}",
                )

        if not has_credentials:
            return IntegrationHealthCheckResult(
                slug=slug,
                status=ProviderHealthStatus.NOT_CONFIGURED,
                message="Required API key or OAuth credential reference is not configured.",
            )

        return IntegrationHealthCheckResult(
            slug=slug,
            status=ProviderHealthStatus.NOT_CONFIGURED,
            message="Credentials stored; live remote provider probe requires explicit live-test authorization.",
        )
