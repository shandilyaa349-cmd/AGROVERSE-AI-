import { API_BASE_URL } from "./constants";
import { apiFetch, getStoredTokens } from "./api";
import type {
  AskAgentEvent,
  AskConversation,
  AskDocument,
  AskDepth,
  AskJob,
  AskJobResults,
  AskMessage,
  AskMode,
  BrowserProfileMeta,
  BrowserSession,
  DatasetDefinition,
  IntegrationCatalogItem,
  IntegrationInstance,
  IntegrationToolItem,
  IntegrationUsageItem,
  MCPDiscoveredTool,
  MCPExecutionPolicy,
  MonitorRule,
  MonitorRun,
  ProviderStatusResponse,
  VaultSecretMeta,
} from "./ask-types";

export const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1$/, "");
export const ASK_API_BASE = `${API_ORIGIN}/api/ask`;

export const askApi = {
  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<AskDocument>(`${ASK_API_BASE}/documents`, {
      method: "POST",
      body: form,
    });
  },

  // Conversations
  listConversations: () =>
    apiFetch<AskConversation[]>(`${ASK_API_BASE}/conversations`),

  createConversation: (payload: {
    title?: string;
    default_mode?: AskMode;
    default_depth?: AskDepth;
  }) =>
    apiFetch<AskConversation>(`${ASK_API_BASE}/conversations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteConversation: (conversationId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/conversations/${conversationId}`, {
      method: "DELETE",
    }),

  listMessages: (conversationId: string) =>
    apiFetch<AskMessage[]>(
      `${ASK_API_BASE}/conversations/${conversationId}/messages`
    ),

  sendMessage: (
    conversationId: string,
    payload: {
      content: string;
      mode: AskMode;
      depth: AskDepth;
      filters?: Record<string, unknown>;
      attachments?: Array<{ name: string; url?: string; kind?: string; document_id?: string }>;
      max_records?: number;
      budget?: Record<string, unknown>;
      output_schema?: Record<string, unknown> | null;
      vault_secret_refs?: string[];
      browser_profile_id?: string | null;
      extra_params?: Record<string, unknown>;
    }
  ) => {
    const serialized = JSON.stringify(payload);
    const storageKey = `agroverse:ask-pending:${conversationId}`;
    let idempotencyKey = crypto.randomUUID();
    try {
      const pending = JSON.parse(sessionStorage.getItem(storageKey) || "null");
      if (pending?.payload === serialized && typeof pending.key === "string") {
        idempotencyKey = pending.key;
      }
      sessionStorage.setItem(storageKey, JSON.stringify({ payload: serialized, key: idempotencyKey }));
    } catch {
      // Private browsing may deny session storage; the request still proceeds.
    }
    return apiFetch<{ message: AskMessage; job: AskJob }>(
      `${ASK_API_BASE}/conversations/${conversationId}/messages`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: serialized,
      }
    ).then((result) => {
      try { sessionStorage.removeItem(storageKey); } catch { /* storage unavailable */ }
      return result;
    });
  },

  // Jobs
  listJobs: () => apiFetch<AskJob[]>(`${ASK_API_BASE}/jobs`),

  launchJob: (
    payload: {
      conversation_id?: string | null;
      mode: AskMode;
      goal: string;
      depth?: AskDepth;
      input_params?: Record<string, unknown>;
      budget?: Record<string, unknown>;
    },
    idempotencyKey?: string
  ) =>
    apiFetch<AskJob>(`${ASK_API_BASE}/jobs`, {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),

  getJob: (jobId: string) => apiFetch<AskJob>(`${ASK_API_BASE}/jobs/${jobId}`),

  getJobResults: (jobId: string) =>
    apiFetch<AskJobResults>(`${ASK_API_BASE}/jobs/${jobId}/results`),

  reportUrl: (jobId: string) => `${ASK_API_BASE}/jobs/${jobId}/report.pdf`,

  cancelJob: (jobId: string) =>
    apiFetch<AskJob>(`${ASK_API_BASE}/jobs/${jobId}/cancel`, {
      method: "POST",
    }),

  retryJob: (jobId: string) =>
    apiFetch<AskJob>(`${ASK_API_BASE}/jobs/${jobId}/retry`, {
      method: "POST",
    }),

  // Browser Sessions & Profiles
  startBrowserSession: (payload: {
    start_url: string;
    timeout_minutes?: number;
    profile_id?: string | null;
  }) =>
    apiFetch<BrowserSession>(`${ASK_API_BASE}/browser/sessions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBrowserSession: (sessionId: string) =>
    apiFetch<BrowserSession>(`${ASK_API_BASE}/browser/sessions/${sessionId}`),

  runBrowserAction: (
    sessionId: string,
    payload: {
      action: "navigate" | "click" | "scroll" | "extract";
      url?: string;
      selector?: string;
    }
  ) =>
    apiFetch<BrowserSession>(
      `${ASK_API_BASE}/browser/sessions/${sessionId}/action`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  stopBrowserSession: (sessionId: string) =>
    apiFetch<BrowserSession>(
      `${ASK_API_BASE}/browser/sessions/${sessionId}/stop`,
      { method: "POST" }
    ),

  listBrowserProfiles: () =>
    apiFetch<BrowserProfileMeta[]>(`${ASK_API_BASE}/browser/profiles`),

  createBrowserProfile: (payload: {
    name: string;
    domain_scope: string;
    consent_confirmed: boolean;
  }) =>
    apiFetch<BrowserProfileMeta>(`${ASK_API_BASE}/browser/profiles`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteBrowserProfile: (profileId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/browser/profiles/${profileId}`, {
      method: "DELETE",
    }),

  // Monitors
  listMonitors: () => apiFetch<MonitorRule[]>(`${ASK_API_BASE}/monitors`),

  createMonitor: (payload: {
    name: string;
    target_type: "url" | "topic" | "rfq_watch";
    target_value: string;
    condition_prompt: string;
    cadence_minutes: number;
    notify_in_app: boolean;
  }) =>
    apiFetch<MonitorRule>(`${ASK_API_BASE}/monitors`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateMonitor: (
    ruleId: string,
    payload: Partial<Pick<MonitorRule, "status" | "cadence_minutes" | "notify_in_app">>
  ) =>
    apiFetch<MonitorRule>(`${ASK_API_BASE}/monitors/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteMonitor: (ruleId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/monitors/${ruleId}`, { method: "DELETE" }),

  runMonitorNow: (ruleId: string) =>
    apiFetch<MonitorRun>(`${ASK_API_BASE}/monitors/${ruleId}/run`, {
      method: "POST",
    }),

  listMonitorRuns: (ruleId: string) =>
    apiFetch<MonitorRun[]>(`${ASK_API_BASE}/monitors/${ruleId}/runs`),

  // Datasets
  listDatasets: () => apiFetch<DatasetDefinition[]>(`${ASK_API_BASE}/datasets`),

  createDataset: (payload: {
    name: string;
    prompt: string;
    schema_json: Array<{ name: string; type?: string }>;
    filters_json?: Record<string, unknown>;
    target_count: number;
    conversation_id?: string | null;
  }) =>
    apiFetch<DatasetDefinition>(`${ASK_API_BASE}/datasets`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDataset: (datasetId: string) =>
    apiFetch<DatasetDefinition>(`${ASK_API_BASE}/datasets/${datasetId}`),

  deleteDataset: (datasetId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/datasets/${datasetId}`, {
      method: "DELETE",
    }),

  approveDatasetRow: (datasetId: string, rowId: string) =>
    apiFetch<{ status: string }>(
      `${ASK_API_BASE}/datasets/${datasetId}/rows/${rowId}/approve`,
      { method: "POST" }
    ),

  exportDatasetUrl: (datasetId: string, format: "csv" | "xlsx" | "json") =>
    `${ASK_API_BASE}/datasets/${datasetId}/export?format=${format}`,

  // Vault & Providers
  listVault: () => apiFetch<VaultSecretMeta[]>(`${ASK_API_BASE}/vault`),

  createVaultSecret: (payload: {
    name: string;
    domain_scope?: string;
    secret_value: string;
    secret_type?: string;
  }) =>
    apiFetch<VaultSecretMeta>(`${ASK_API_BASE}/vault`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteVaultSecret: (secretId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/vault/${secretId}`, { method: "DELETE" }),

  getProviderStatus: () =>
    apiFetch<ProviderStatusResponse>(`${ASK_API_BASE}/providers/status`),

  // Section 7 Integrations & Plugins (/api/v1/integrations/*)
  listIntegrationCatalog: () =>
    apiFetch<IntegrationCatalogItem[]>("/integrations/catalog"),

  importPluginManifest: (manifestJson: Record<string, unknown>) =>
    apiFetch<IntegrationCatalogItem>("/integrations/catalog/import", {
      method: "POST",
      body: JSON.stringify(manifestJson),
    }),

  listIntegrations: () =>
    apiFetch<IntegrationInstance[]>("/integrations"),

  installIntegration: (slug: string) =>
    apiFetch<IntegrationInstance>(`/integrations/${slug}/install`, {
      method: "POST",
    }),

  configureIntegration: (
    instanceId: string,
    payload: {
      config_json?: Record<string, unknown>;
      credential_ref_name?: string;
      secret_value?: string;
      credential_secret_type?: "api_key" | "oauth_access_token" | "oauth_refresh_token" | "oauth_client_id" | "oauth_client_secret";
      credential_domain_scope?: string;
      consent_scopes_json?: string[];
    }
  ) =>
    apiFetch<IntegrationInstance>(`/integrations/${instanceId}/configure`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testIntegration: (instanceId: string) =>
    apiFetch<{ status: string; message?: string; latency_ms?: number }>(
      `/integrations/${instanceId}/test`,
      { method: "POST" }
    ),

  enableIntegration: (instanceId: string) =>
    apiFetch<IntegrationInstance>(`/integrations/${instanceId}/enable`, {
      method: "POST",
    }),

  disableIntegration: (instanceId: string) =>
    apiFetch<IntegrationInstance>(`/integrations/${instanceId}/disable`, {
      method: "POST",
    }),

  rollbackIntegration: (instanceId: string) =>
    apiFetch<IntegrationInstance>(`/integrations/${instanceId}/rollback`, {
      method: "POST",
    }),

  uninstallIntegration: (instanceId: string) =>
    apiFetch<void>(`/integrations/${instanceId}/uninstall`, {
      method: "POST",
    }),

  listIntegrationTools: (instanceId: string) =>
    apiFetch<IntegrationToolItem[]>(`/integrations/${instanceId}/tools`),

  discoverMcpTools: (instanceId: string) =>
    apiFetch<{ tools: MCPDiscoveredTool[] }>(`/integrations/${instanceId}/mcp/discover`, {
      method: "POST",
    }),

  grantMcpTools: (
    instanceId: string,
    toolPolicies: Record<string, Exclude<MCPExecutionPolicy, "blocked">>,
    approvalConfirmed: boolean
  ) =>
    apiFetch<{ granted_tools: string[] }>(`/integrations/${instanceId}/mcp/grant`, {
      method: "POST",
      body: JSON.stringify({ tool_names: Object.keys(toolPolicies), tool_policies: toolPolicies, approval_confirmed: approvalConfirmed }),
    }),

  invokeMcpTool: (
    instanceId: string,
    payload: { tool_name: string; arguments: Record<string, unknown>; approval_confirmed: boolean }
  ) =>
    apiFetch<{
      tool_name: string;
      result: Record<string, unknown>;
      fenced_text: string;
      injection_signals: string[];
    }>(`/integrations/${instanceId}/mcp/invoke`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listIntegrationUsage: (instanceId: string) =>
    apiFetch<IntegrationUsageItem[]>(`/integrations/${instanceId}/usage`),
};

export function subscribeJobEvents(
  jobId: string,
  sinceSeq: number,
  onEvent: (event: AskAgentEvent) => void,
  onError?: (err: unknown) => void
): () => void {
  const controller = new AbortController();

  const run = async () => {
    const { accessToken } = getStoredTokens();
    try {
      const res = await fetch(
        `${ASK_API_BASE}/jobs/${jobId}/events?since_seq=${sinceSeq}`,
        {
          headers: {
            Accept: "text/event-stream",
            ...(sinceSeq > 0 ? { "Last-Event-ID": String(sinceSeq) } : {}),
            ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
          },
          signal: controller.signal,
        }
      );

      if (!res.ok || !res.body) {
        throw new Error(`SSE stream failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";

        for (const chunk of chunks) {
          let seqNum = sinceSeq;
          let eventType = "evidence";
          const dataLines: string[] = [];

          for (const line of chunk.split("\n")) {
            if (line.startsWith("id:")) {
              const parsed = Number(line.slice(3).trim());
              if (!Number.isNaN(parsed)) seqNum = parsed;
            } else if (line.startsWith("event:")) {
              eventType = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }

          if (dataLines.length > 0) {
            try {
              const parsedData = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
              onEvent({
                job_id: jobId,
                seq: typeof parsedData.seq === "number" ? parsedData.seq : seqNum,
                event_type: (parsedData.event_type as AskAgentEvent["event_type"]) || (eventType as AskAgentEvent["event_type"]),
                payload_json:
                  (parsedData.payload_json as Record<string, unknown>) || parsedData,
                created_at:
                  typeof parsedData.created_at === "string"
                    ? parsedData.created_at
                    : undefined,
              });
            } catch {
              // ignore non-JSON keepalive
            }
          }
        }
      }
    } catch (err) {
      if (!controller.signal.aborted && onError) {
        onError(err);
      }
    }
  };

  void run();
  return () => controller.abort();
}
