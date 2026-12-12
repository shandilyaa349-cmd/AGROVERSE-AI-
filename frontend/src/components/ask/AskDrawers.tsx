"use client";

import React, { useState } from "react";
import {
  History,
  Settings,
  Cpu,
  Trash2,
  KeyRound,
  Plug,
  CheckCircle2,
  AlertCircle,
  X,
} from "lucide-react";
import { askApi } from "@/lib/ask-api";
import type {
  AskConversation,
  AskJob,
  BrowserProfileMeta,
  IntegrationCatalogItem,
  IntegrationInstance,
  IntegrationToolItem,
  IntegrationUsageItem,
  MCPDiscoveredTool,
  MCPExecutionPolicy,
  ProviderStatusResponse,
  VaultSecretMeta,
} from "@/lib/ask-types";

export type AskDrawerKind = "history" | "usage" | "settings" | null;

export function AskDrawers({
  openDrawer,
  onClose,
  conversations,
  activeConversationId,
  onSelectConversation,
  onDeleteConversation,
  onNewConversation,
  jobs,
  providerStatus,
  vaultSecrets,
  browserProfiles,
  catalog,
  instances,
  policyMode,
  setPolicyMode,
  onRefreshAll,
  onNotice,
  onError,
}: {
  openDrawer: AskDrawerKind;
  onClose: () => void;
  conversations: AskConversation[];
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  onNewConversation: () => void;
  jobs: AskJob[];
  providerStatus: ProviderStatusResponse | null;
  vaultSecrets: VaultSecretMeta[];
  browserProfiles: BrowserProfileMeta[];
  catalog: IntegrationCatalogItem[];
  instances: IntegrationInstance[];
  policyMode: string;
  setPolicyMode: (v: string) => void;
  onRefreshAll: () => void;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  const [vaultName, setVaultName] = useState("");
  const [vaultScope, setVaultScope] = useState("");
  const [vaultSecret, setVaultSecret] = useState("");

  const [profileName, setProfileName] = useState("");
  const [profileDomain, setProfileDomain] = useState("");
  const [profileConsent, setProfileConsent] = useState(false);

  const [catalogSearch, setCatalogSearch] = useState("");
  const [manifestInput, setManifestInput] = useState("");
  const [configTargetId, setConfigTargetId] = useState<string | null>(null);
  const [configJsonText, setConfigJsonText] = useState("{}");
  const [configCredName, setConfigCredName] = useState("");
  const [configCredValue, setConfigCredValue] = useState("");
  const [configCredType, setConfigCredType] = useState<"api_key" | "oauth_access_token" | "oauth_refresh_token" | "oauth_client_id" | "oauth_client_secret">("api_key");
  const [configCredDomain, setConfigCredDomain] = useState("");
  const [toolsMap, setToolsMap] = useState<Record<string, IntegrationToolItem[]>>({});
  const [usageMap, setUsageMap] = useState<Record<string, IntegrationUsageItem[]>>({});
  const [mcpToolsMap, setMcpToolsMap] = useState<Record<string, MCPDiscoveredTool[]>>({});
  const [mcpSelectedMap, setMcpSelectedMap] = useState<Record<string, string[]>>({});
  const [mcpPolicyMap, setMcpPolicyMap] = useState<Record<string, Record<string, MCPExecutionPolicy>>>({});
  const [mcpArgumentsMap, setMcpArgumentsMap] = useState<Record<string, string>>({});
  const [mcpResultMap, setMcpResultMap] = useState<Record<string, string>>({});

  if (!openDrawer) return null;

  const handleAddVault = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await askApi.createVaultSecret({
        name: vaultName.trim(),
        domain_scope: vaultScope.trim() || undefined,
        secret_value: vaultSecret,
      });
      setVaultName("");
      setVaultScope("");
      setVaultSecret("");
      onNotice("Encrypted credential reference saved in Vault.");
      onRefreshAll();
    } catch (err) {
      onError(err);
    }
  };

  const handleAddProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await askApi.createBrowserProfile({
        name: profileName.trim(),
        domain_scope: profileDomain.trim(),
        consent_confirmed: profileConsent,
      });
      setProfileName("");
      setProfileDomain("");
      setProfileConsent(false);
      onNotice("Browser context profile created.");
      onRefreshAll();
    } catch (err) {
      onError(err);
    }
  };

  const handleImportManifest = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const parsed = JSON.parse(manifestInput) as Record<string, unknown>;
      await askApi.importPluginManifest(parsed);
      setManifestInput("");
      onNotice("Plugin manifest validated and imported.");
      onRefreshAll();
    } catch (err) {
      onError(err);
    }
  };

  const handleConfigureSave = async (instanceId: string) => {
    try {
      const parsedConfig = JSON.parse(configJsonText || "{}") as Record<string, unknown>;
      await askApi.configureIntegration(instanceId, {
        config_json: parsedConfig,
        credential_ref_name: configCredName.trim() || undefined,
        secret_value: configCredValue || undefined,
        credential_secret_type: configCredType,
        credential_domain_scope: configCredDomain.trim() || undefined,
      });
      setConfigTargetId(null);
      setConfigCredValue("");
      onNotice("Integration configuration saved (secret encrypted server-side).");
      onRefreshAll();
    } catch (err) {
      onError(err);
    }
  };

  const handleInspectToolsAndUsage = async (instanceId: string) => {
    try {
      const [tools, usage] = await Promise.all([
        askApi.listIntegrationTools(instanceId).catch(() => []),
        askApi.listIntegrationUsage(instanceId).catch(() => []),
      ]);
      setToolsMap((prev) => ({ ...prev, [instanceId]: tools }));
      setUsageMap((prev) => ({ ...prev, [instanceId]: usage }));
    } catch (err) {
      onError(err);
    }
  };

  const handleDiscoverMcpTools = async (instanceId: string) => {
    try {
      const result = await askApi.discoverMcpTools(instanceId);
      setMcpToolsMap((prev) => ({ ...prev, [instanceId]: result.tools }));
      setMcpSelectedMap((prev) => ({
        ...prev,
        [instanceId]: result.tools.filter((tool) => tool.is_enabled && !tool.disabled_by_policy).map((tool) => tool.tool_name),
      }));
      setMcpPolicyMap((prev) => ({
        ...prev,
        [instanceId]: Object.fromEntries(result.tools.map((tool) => [tool.tool_name, tool.execution_policy])),
      }));
      onNotice(`Discovered ${result.tools.length} remote MCP tool schemas. Review each before granting.`);
      await handleInspectToolsAndUsage(instanceId);
    } catch (err) {
      onError(err);
    }
  };

  const handleGrantMcpTools = async (instanceId: string) => {
    const toolNames = mcpSelectedMap[instanceId] || [];
    if (!toolNames.length) {
      onNotice("Select at least one reviewed MCP tool before granting.");
      return;
    }
    const toolPolicies = Object.fromEntries(
      toolNames.map((name) => [name, mcpPolicyMap[instanceId]?.[name] || "blocked"])
    );
    if (Object.values(toolPolicies).some((policy) => policy === "blocked")) {
      onNotice("Assign a reviewed capability policy to every selected tool first.");
      return;
    }
    if (!window.confirm(`Grant ${toolNames.length} MCP tool(s)? Every invocation will still require administrator confirmation.`)) {
      return;
    }
    try {
      const safePolicies = toolPolicies as Record<string, Exclude<MCPExecutionPolicy, "blocked">>;
      const result = await askApi.grantMcpTools(instanceId, safePolicies, true);
      setMcpToolsMap((prev) => ({
        ...prev,
        [instanceId]: (prev[instanceId] || []).map((tool) => ({
          ...tool,
          execution_policy: safePolicies[tool.tool_name] || "blocked",
          is_enabled: result.granted_tools.includes(tool.tool_name),
        })),
      }));
      onNotice(`Granted ${result.granted_tools.length} reviewed MCP tool(s).`);
      await handleInspectToolsAndUsage(instanceId);
      onRefreshAll();
    } catch (err) {
      onError(err);
    }
  };

  const handleInvokeMcpTool = async (instanceId: string, tool: MCPDiscoveredTool) => {
    if (tool.disabled_by_policy || !tool.is_enabled) return;
    let args: Record<string, unknown>;
    try {
      args = JSON.parse(mcpArgumentsMap[tool.namespaced_tool_name] || "{}") as Record<string, unknown>;
      if (!args || typeof args !== "object" || Array.isArray(args)) throw new Error("Arguments must be a JSON object.");
    } catch (err) {
      onError(err);
      return;
    }
    const serialized = JSON.stringify(args, null, 2);
    if (!window.confirm(`Approve this remote MCP call?\n\nTool: ${tool.tool_name}\nArguments:\n${serialized}\n\nOutbound delivery and campaign activation are blocked by policy.`)) {
      return;
    }
    try {
      const result = await askApi.invokeMcpTool(instanceId, {
        tool_name: tool.tool_name,
        arguments: args,
        approval_confirmed: true,
      });
      setMcpResultMap((prev) => ({
        ...prev,
        [tool.namespaced_tool_name]: JSON.stringify(result.result, null, 2),
      }));
      onNotice(`MCP tool ${tool.tool_name} completed; administrator approval was recorded.`);
      await handleInspectToolsAndUsage(instanceId);
    } catch (err) {
      onError(err);
      await handleInspectToolsAndUsage(instanceId);
    }
  };

  const filteredCatalog = catalog.filter(
    (c) =>
      !catalogSearch.trim() ||
      c.name.toLowerCase().includes(catalogSearch.toLowerCase()) ||
      c.slug.toLowerCase().includes(catalogSearch.toLowerCase()) ||
      c.integration_type.toLowerCase().includes(catalogSearch.toLowerCase())
  );

  return (
    <section
      aria-label={`ASK ${openDrawer} panel`}
      className="panel mb-6 p-4 sm:p-5"
    >
      <div className="mb-4 flex items-center justify-between border-b border-[#dedfd4] pb-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-[#20291f]">
          {openDrawer === "history" && <History className="h-4 w-4 text-[#254b35]" />}
          {openDrawer === "usage" && <Cpu className="h-4 w-4 text-[#254b35]" />}
          {openDrawer === "settings" && <Settings className="h-4 w-4 text-[#254b35]" />}
          <span className="capitalize">ASK {openDrawer}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close drawer"
          className="btn-secondary px-2.5 py-1 text-xs"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {openDrawer === "history" && (
        <div className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-[#4b5548]">
              Tenant-scoped research conversations ({conversations.length})
            </span>
            <button type="button" onClick={onNewConversation} className="btn-primary px-3 py-1.5 text-xs">
              + New Conversation
            </button>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {conversations.map((conv) => (
              <div
                key={conv.id}
                className={`flex items-center justify-between gap-2 rounded-lg border p-3 ${
                  conv.id === activeConversationId
                    ? "border-[#254b35] bg-[#dce9d8]"
                    : "border-[#dedfd4] bg-[#f7f6f1]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectConversation(conv.id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <p className="truncate font-semibold text-[#20291f]">{conv.title}</p>
                  <p className="text-[11px] text-[#4b5548]">
                    {conv.default_mode} · {conv.default_depth}
                  </p>
                </button>
                <button
                  type="button"
                  aria-label="Delete conversation"
                  onClick={() => onDeleteConversation(conv.id)}
                  className="rounded p-1 text-[#4b5548] hover:text-[#a52d35]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {openDrawer === "usage" && (
        <div className="space-y-4 text-xs">
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <p className="font-semibold text-[#20291f]">Local Ollama Runtime</p>
              <p className="mt-1 text-[#4b5548]">
                Status:{" "}
                <strong className={providerStatus?.ollama?.available ? "text-[#254b35]" : "text-[#83561a]"}>
                  {providerStatus?.ollama?.available ? "Connected (explicit runs)" : "AI unavailable — deterministic fallback active"}
                </strong>
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-[#4b5548]">
                Model: {providerStatus?.ollama?.active_model || "None"}
              </p>
            </div>
            <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <p className="font-semibold text-[#20291f]">Search & Fetch Engines</p>
              <p className="mt-1 text-[#4b5548]">
                SearXNG:{" "}
                <strong>
                  {providerStatus?.searxng?.available
                    ? "Connected"
                    : providerStatus?.searxng?.configured
                    ? "Degraded"
                    : "Not configured (Official source adapters active)"}
                </strong>
              </p>
              <p className="mt-0.5 text-[11px] text-[#4b5548]">
                Playwright Chromium:{" "}
                <strong>{providerStatus?.playwright?.available ? "Ready" : "Unavailable"}</strong>
              </p>
            </div>
            <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <p className="font-semibold text-[#20291f]">Extension Feature Flags</p>
              <p className="mt-1 text-[11px] text-[#4b5548]">
                Integrations: {String(Boolean(providerStatus?.flags?.ASK_OPTIONAL_INTEGRATIONS_ENABLED))}
              </p>
              <p className="text-[11px] text-[#4b5548]">
                MCP Client/Server: {String(Boolean(providerStatus?.flags?.ASK_MCP_CLIENT_ENABLED))} /{" "}
                {String(Boolean(providerStatus?.flags?.ASK_MCP_SERVER_ENABLED))}
              </p>
            </div>
          </div>

          <div>
            <p className="mb-2 font-semibold text-[#20291f]">Recent ASK Jobs ({jobs.length})</p>
            <div className="space-y-1.5">
              {jobs.slice(0, 6).map((j) => (
                <div
                  key={j.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#dedfd4] bg-[#f7f6f1] px-3 py-2"
                >
                  <span className="font-mono text-[11px]">
                    {j.mode} · {j.status} · provider: {j.provider_used || "local"}
                  </span>
                  <span className="text-[11px] text-[#4b5548]">
                    {j.created_at ? new Date(j.created_at).toLocaleString() : ""}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {openDrawer === "settings" && (
        <div className="space-y-6 text-xs">
          {/* Routing Policy */}
          <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
            <label htmlFor="ask-policy-mode" className="font-semibold text-[#20291f]">
              Execution Provider Policy
            </label>
            <p className="mt-0.5 text-[11px] text-[#4b5548]">
              Local-first zero-key runtime is default. External connectors remain disabled unless explicitly installed, configured, and enabled.
            </p>
            <select
              id="ask-policy-mode"
              value={policyMode}
              onChange={(e) => setPolicyMode(e.target.value)}
              className="input-dark mt-2 max-w-sm text-xs"
            >
              <option value="local_only">Local Only (Default — Zero External Keys)</option>
              <option value="auto_scoped">Auto (Local Default + Enabled Scoped Connectors)</option>
              <option value="plugin_mcp">Plugin / MCP Enabled Tools</option>
              <option value="direct_optional">Direct / Optional Provider</option>
            </select>
          </div>

          {/* Vault & Browser Profiles */}
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <h3 className="flex items-center gap-1.5 font-semibold text-[#20291f]">
                <KeyRound className="h-3.5 w-3.5 text-[#254b35]" /> Private Vault (Encrypted Refs)
              </h3>
              <p className="mt-0.5 text-[11px] text-[#4b5548]">
                Secrets are encrypted server-side and never returned to the browser or model.
              </p>
              <form onSubmit={handleAddVault} className="mt-2.5 grid gap-2">
                <input
                  required
                  placeholder="Secret label (e.g. APEDA Portal Cred)"
                  value={vaultName}
                  onChange={(e) => setVaultName(e.target.value)}
                  className="input-dark text-xs"
                />
                <input
                  placeholder="Domain scope (e.g. apeda.gov.in)"
                  value={vaultScope}
                  onChange={(e) => setVaultScope(e.target.value)}
                  className="input-dark text-xs"
                />
                <input
                  type="password"
                  required
                  placeholder="Secret value (stored encrypted)"
                  value={vaultSecret}
                  onChange={(e) => setVaultSecret(e.target.value)}
                  className="input-dark text-xs"
                />
                <button type="submit" className="btn-primary px-3 py-1.5 text-xs">
                  Save Encrypted Secret Ref
                </button>
              </form>
              {vaultSecrets.length > 0 && (
                <ul className="mt-2.5 space-y-1">
                  {vaultSecrets.map((vs) => (
                    <li
                      key={vs.id}
                      className="flex items-center justify-between rounded border border-[#dedfd4] bg-[#fffefa] px-2.5 py-1.5"
                    >
                      <span>
                        <strong>{vs.name}</strong> ({vs.domain_scope || "scoped"})
                      </span>
                      <button
                        type="button"
                        onClick={() => void askApi.deleteVaultSecret(vs.id).then(onRefreshAll)}
                        className="text-[#a52d35] hover:underline"
                      >
                        Revoke
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <h3 className="font-semibold text-[#20291f]">Isolated Browser Profiles</h3>
              <form onSubmit={handleAddProfile} className="mt-2.5 grid gap-2">
                <input
                  required
                  placeholder="Profile Name"
                  value={profileName}
                  onChange={(e) => setProfileName(e.target.value)}
                  className="input-dark text-xs"
                />
                <input
                  required
                  placeholder="Authorized Domain Scope"
                  value={profileDomain}
                  onChange={(e) => setProfileDomain(e.target.value)}
                  className="input-dark text-xs"
                />
                <label className="flex items-center gap-2 text-[11px] text-[#4b5548]">
                  <input
                    type="checkbox"
                    checked={profileConsent}
                    onChange={(e) => setProfileConsent(e.target.checked)}
                  />
                  I confirm authorization for this domain context
                </label>
                <button type="submit" className="btn-secondary px-3 py-1.5 text-xs">
                  Create Profile
                </button>
              </form>
              {browserProfiles.length > 0 && (
                <ul className="mt-2.5 space-y-1">
                  {browserProfiles.map((bp) => (
                    <li
                      key={bp.id}
                      className="flex items-center justify-between rounded border border-[#dedfd4] bg-[#fffefa] px-2.5 py-1.5"
                    >
                      <span>
                        <strong>{bp.name}</strong> · {bp.domain_scope}
                      </span>
                      <button
                        type="button"
                        onClick={() => void askApi.deleteBrowserProfile(bp.id).then(onRefreshAll)}
                        className="text-[#a52d35] hover:underline"
                      >
                        Delete
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Section 7 Integrations & Plugins */}
          <div className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-[#20291f]">
                <Plug className="h-4 w-4 text-[#254b35]" /> Integrations, Plugins & MCP Connectors
              </h3>
              <input
                type="search"
                aria-label="Search integration catalog"
                placeholder="Search catalog..."
                value={catalogSearch}
                onChange={(e) => setCatalogSearch(e.target.value)}
                className="input-dark max-w-xs text-xs"
              />
            </div>

            {/* Catalog */}
            <div className="mt-3 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {filteredCatalog.map((item) => {
                const inst = instances.find(
                  (i) => i.catalog_id === item.id || i.slug === item.slug
                );
                const status = inst ? inst.status : "not_installed";
                return (
                  <div
                    key={item.id}
                    className="flex flex-col justify-between rounded-lg border border-[#dedfd4] bg-[#fffefa] p-3"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <strong className="text-[#20291f]">{item.name}</strong>
                        <span className="rounded bg-[#f1f0e8] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#4b5548]">
                          {status.replaceAll("_", " ")}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-[#4b5548]">
                        {item.integration_type} · v{item.semver} · {item.license_spdx}
                      </p>
                      {inst?.last_error && (
                        <p className="mt-1 flex items-center gap-1 text-[11px] text-[#a52d35]">
                          <AlertCircle className="h-3 w-3 shrink-0" /> {inst.last_error}
                        </p>
                      )}
                      {inst?.status === "connected" && (
                        <p className="mt-1 flex items-center gap-1 text-[11px] text-[#254b35]">
                          <CheckCircle2 className="h-3 w-3" /> Verified healthy
                        </p>
                      )}
                    </div>

                    <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[#dedfd4] pt-2">
                      {!inst ? (
                        <button
                          type="button"
                          onClick={() =>
                            void askApi
                              .installIntegration(item.slug)
                              .then(() => {
                                onNotice(`Installed ${item.name} (disabled by default).`);
                                onRefreshAll();
                              })
                              .catch(onError)
                          }
                          className="btn-primary px-2.5 py-1 text-[11px]"
                        >
                          Install
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              setConfigTargetId(inst.id);
                              setConfigJsonText(JSON.stringify(inst.config_json || {}, null, 2));
                            }}
                            className="btn-secondary px-2 py-1 text-[11px]"
                          >
                            Configure
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void askApi
                                .testIntegration(inst.id)
                                .then((r) => {
                                  onNotice(`Test result for ${item.name}: ${r.status}`);
                                  onRefreshAll();
                                })
                                .catch(onError)
                            }
                            className="btn-secondary px-2 py-1 text-[11px]"
                          >
                            Test
                          </button>
                          {inst.is_enabled ? (
                            <button
                              type="button"
                              onClick={() =>
                                void askApi.disableIntegration(inst.id).then(onRefreshAll).catch(onError)
                              }
                              className="btn-secondary px-2 py-1 text-[11px]"
                            >
                              Disable
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                void askApi.enableIntegration(inst.id).then(onRefreshAll).catch(onError)
                              }
                              className="btn-primary px-2 py-1 text-[11px]"
                            >
                              Enable
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void handleInspectToolsAndUsage(inst.id)}
                            className="btn-secondary px-2 py-1 text-[11px]"
                          >
                            Tools/Usage
                          </button>
                          {item.integration_type === "mcp_remote" && (
                            <button
                              type="button"
                              onClick={() => void handleDiscoverMcpTools(inst.id)}
                              className="btn-secondary px-2 py-1 text-[11px]"
                            >
                              Discover MCP tools
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              void askApi.rollbackIntegration(inst.id).then(onRefreshAll).catch(onError)
                            }
                            className="btn-secondary px-2 py-1 text-[11px]"
                          >
                            Rollback
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void askApi.uninstallIntegration(inst.id).then(onRefreshAll).catch(onError)
                            }
                            className="btn-secondary px-2 py-1 text-[11px] text-[#a52d35]"
                          >
                            Uninstall
                          </button>
                        </>
                      )}
                    </div>

                    {inst && configTargetId === inst.id && (
                      <div className="mt-2 space-y-2 border-t border-[#dedfd4] pt-2">
                        <textarea
                          rows={2}
                          value={configJsonText}
                          onChange={(e) => setConfigJsonText(e.target.value)}
                          className="input-dark font-mono text-[11px]"
                        />
                        <input
                          placeholder="Credential ref name"
                          value={configCredName}
                          onChange={(e) => setConfigCredName(e.target.value)}
                          className="input-dark text-[11px]"
                        />
                        <select
                          value={configCredType}
                          onChange={(e) => setConfigCredType(e.target.value as typeof configCredType)}
                          className="input-dark text-[11px]"
                          aria-label="Credential type"
                        >
                          <option value="api_key">API key</option>
                          <option value="oauth_access_token">OAuth access token</option>
                          <option value="oauth_refresh_token">OAuth refresh token</option>
                          <option value="oauth_client_id">OAuth client ID</option>
                          <option value="oauth_client_secret">OAuth client secret</option>
                        </select>
                        <input
                          placeholder="Credential domain scope (e.g. gmail.googleapis.com)"
                          value={configCredDomain}
                          onChange={(e) => setConfigCredDomain(e.target.value)}
                          className="input-dark text-[11px]"
                        />
                        <input
                          type="password"
                          placeholder="Optional API key / token (encrypted server-side)"
                          value={configCredValue}
                          onChange={(e) => setConfigCredValue(e.target.value)}
                          className="input-dark text-[11px]"
                        />
                        <button
                          type="button"
                          onClick={() => void handleConfigureSave(inst.id)}
                          className="btn-primary px-2.5 py-1 text-[11px]"
                        >
                          Save Config
                        </button>
                      </div>
                    )}

                    {inst && (toolsMap[inst.id] || usageMap[inst.id]) && (
                      <div className="mt-2 border-t border-[#dedfd4] pt-2 text-[11px] text-[#4b5548]">
                        <p>
                          Tools: {(toolsMap[inst.id] || []).map((t) => t.namespaced_tool_name).join(", ") || "None"}
                        </p>
                        <p>Usage calls: {(usageMap[inst.id] || []).length}</p>
                      </div>
                    )}

                    {inst && item.integration_type === "mcp_remote" && mcpToolsMap[inst.id] && (
                      <div className="mt-2 space-y-2 border-t border-[#dedfd4] pt-2 text-[11px] text-[#4b5548]">
                        <p className="font-semibold text-[#20291f]">Discovered MCP schemas</p>
                        <p>Remote read-only hints are untrusted. Every new tool starts blocked until an administrator assigns a locally reviewed capability. Each invocation requires separate administrator approval.</p>
                        {mcpToolsMap[inst.id].length === 0 ? (
                          <p>No tools were returned by this endpoint.</p>
                        ) : (
                          <ul className="space-y-2">
                            {mcpToolsMap[inst.id].map((tool) => {
                              const selected = mcpSelectedMap[inst.id] || [];
                              return (
                                <li key={tool.namespaced_tool_name} className="rounded border border-[#dedfd4] bg-[#fffefa] p-2">
                                  <label className="flex items-start gap-2">
                                    <input
                                      type="checkbox"
                                      checked={selected.includes(tool.tool_name) && !tool.disabled_by_policy}
                                      disabled={tool.disabled_by_policy}
                                      onChange={(event) => setMcpSelectedMap((prev) => {
                                        const current = new Set(prev[inst.id] || []);
                                        if (event.target.checked) current.add(tool.tool_name);
                                        else current.delete(tool.tool_name);
                                        return { ...prev, [inst.id]: [...current] };
                                      })}
                                      aria-label={`Grant MCP tool ${tool.tool_name}`}
                                    />
                                    <span>
                                      <strong>{tool.tool_name}</strong>
                                      <span className="ml-2">{tool.disabled_by_policy ? "blocked until a local capability is assigned" : `remote read-only hint: ${tool.server_read_only_hint ? "yes" : "no"}; local capability: ${tool.execution_policy}`}</span>
                                      <span className="block">{tool.description || "No description provided."}</span>
                                      <code className="mt-1 block whitespace-pre-wrap break-all">{JSON.stringify(tool.input_schema)}</code>
                                      <details className="mt-1">
                                        <summary>Output schema</summary>
                                        <code className="block whitespace-pre-wrap break-all">{JSON.stringify(tool.output_schema || {})}</code>
                                      </details>
                                      <select
                                        aria-label={`Capability policy for ${tool.tool_name}`}
                                        value={mcpPolicyMap[inst.id]?.[tool.tool_name] || "blocked"}
                                        disabled={tool.disabled_by_policy}
                                        onChange={(event) => setMcpPolicyMap((prev) => ({
                                          ...prev,
                                          [inst.id]: { ...(prev[inst.id] || {}), [tool.tool_name]: event.target.value as MCPExecutionPolicy },
                                        }))}
                                        className="input-dark mt-1 text-[11px]"
                                      >
                                        <option value="blocked">Blocked (default)</option>
                                        <option value="read_only">Read only</option>
                                        <option value="draft_only">Create or update drafts</option>
                                        <option value="crm_write">Prospect/contact CRM update</option>
                                      </select>
                                    </span>
                                  </label>
                                  {tool.is_enabled && !tool.disabled_by_policy && (
                                    <div className="mt-2 space-y-1">
                                      <label className="block" htmlFor={`mcp-args-${tool.namespaced_tool_name}`}>Arguments JSON</label>
                                      <textarea
                                        id={`mcp-args-${tool.namespaced_tool_name}`}
                                        rows={3}
                                        value={mcpArgumentsMap[tool.namespaced_tool_name] ?? "{}"}
                                        onChange={(event) => setMcpArgumentsMap((prev) => ({ ...prev, [tool.namespaced_tool_name]: event.target.value }))}
                                        className="input-dark font-mono text-[11px]"
                                      />
                                      <button
                                        type="button"
                                        onClick={() => void handleInvokeMcpTool(inst.id, tool)}
                                        className="btn-secondary px-2.5 py-1 text-[11px]"
                                      >
                                        Review and run with approval
                                      </button>
                                      {mcpResultMap[tool.namespaced_tool_name] && (
                                        <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-[#f1f0e8] p-2">{mcpResultMap[tool.namespaced_tool_name]}</pre>
                                      )}
                                    </div>
                                  )}
                                </li>
                              );
                            })}
                          </ul>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleGrantMcpTools(inst.id)}
                          disabled={!mcpSelectedMap[inst.id]?.length}
                          className="btn-primary px-2.5 py-1 text-[11px] disabled:opacity-50"
                        >
                          Grant selected tools
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Import Plugin Manifest */}
            <form onSubmit={handleImportManifest} className="mt-4 space-y-2 border-t border-[#dedfd4] pt-3">
              <label htmlFor="plugin-manifest-json" className="block font-semibold text-[#20291f]">
                Import Reviewed Plugin Manifest (`agroverse.plugin.v1`)
              </label>
              <textarea
                id="plugin-manifest-json"
                rows={2}
                value={manifestInput}
                onChange={(e) => setManifestInput(e.target.value)}
                placeholder='{"schema_version":"agroverse.plugin.v1","id":"custom-ag-plugin","publisher":"owner","semver":"1.0.0","license":"MIT","integration_type":"plugin_manifest","capabilities":["search"]}'
                className="input-dark font-mono text-[11px]"
              />
              <button type="submit" className="btn-secondary px-3 py-1.5 text-xs">
                Validate & Import Manifest
              </button>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
