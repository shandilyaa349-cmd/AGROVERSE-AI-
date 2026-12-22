import { createAskEventParser } from "./ask-sse";
import { API_BASE_URL } from "./constants";
import { apiFetch, getStoredTokens } from "./api";
import type {
  AgentMemoryItem,
  AskAgentEvent,
  AskAgentTemplate,
  AskConversation,
  AskDocument,
  AskDocumentChunksResponse,
  AskDepth,
  AskJob,
  AskJobResults,
  AskMessage,
  AskMode,
  AskReasoningEffort,
  BrowserProfileMeta,
  BrowserSession,
  ContractTrackerResult,
  ContractTrackerRunSummary,
  ContactObservation,
  DatasetDefinition,
  GmailConnectionStatus,
  GoogleDriveFileItem,
  ImportedOutreachResult,
  IntegrationCatalogItem,
  IntegrationInstance,
  IntegrationToolItem,
  IntegrationUsageItem,
  MCPDiscoveredTool,
  MCPExecutionPolicy,
  MonitorRule,
  MonitorRun,
  ProviderStatusResponse,
  SupportEscalationResult,
  SupportEscalationRunSummary,
  VaultSecretMeta,
} from "./ask-types";

export const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1$/, "");
export const ASK_API_BASE = `${API_ORIGIN}/api/ask`;

/** Opens a Maps search using our own recorded name and location, without reading Maps data. */
export function googleMapsSearchUrl(name: string, city?: string | null, country?: string | null): string | null {
  const parts = [name, city, country].map(value => value?.trim())
    .filter(value => value && !["XX", "UNK", "UNKNOWN"].includes(value.toUpperCase()));
  if (!name.trim() || parts.join(" ").length > 1500) return null;
  const url = new URL("https://www.google.com/maps/search/");
  url.searchParams.set("api", "1");
  url.searchParams.set("query", parts.join(", "));
  return url.toString();
}

export function isPublicBusinessContact(contact: ContactObservation): boolean {
  if (contact.opt_out_status === "opted_out" || !["email", "phone", "whatsapp"].includes(contact.contact_type)) return false;
  try {
    const url = new URL(contact.source_url || "");
    if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return false;
  } catch { return false; }
  return Boolean(contact.is_published_official || contact.notes?.startsWith("Published on fetched page")
    || contact.notes?.startsWith("Published with a business contact label"));
}

export function publishedBusinessContacts(company: import("./ask-types").DiscoveredCompany): ContactObservation[] {
  return (company.contacts || []).filter(isPublicBusinessContact).filter(contact => Boolean(businessContactHref(contact))).filter(contact =>
    company.evidence?.some(e => e.field_name === "business_" + contact.contact_type
      && e.field_value === contact.normalized_value && e.source_url === contact.source_url
      && e.source_type === "public_web" && Boolean(e.excerpt)))
    .sort((a, b) => {
      const priority = (contact: ContactObservation) => contact.contact_type === "email"
        ? ({ sales: 0, trade: 1, purchase: 2, general: 3 }[contact.label || "general"] ?? 3)
        : contact.contact_type === "phone" ? 4 : 5;
      return priority(a) - priority(b) || Number(b.is_published_official) - Number(a.is_published_official);
    });
}

export function businessContactHref(contact: ContactObservation): string | null {
  const value = contact.normalized_value || "";
  if (contact.contact_type === "email" &&
      /^(?:info|sales|exports?|imports?|buying|procurement|purchasing|purchase|trade|contact|enquiries|inquiries|office)(?:[._-](?:sales|exports?|imports?|trade|office|department|dept))?@[a-z0-9.-]+\.[a-z]{2,}$/i.test(value)) {
    return "mailto:" + value;
  }
  if (["phone", "whatsapp"].includes(contact.contact_type) && /^\+?\d{8,15}$/.test(value)) return "tel:" + value;
  return null;
}

export const askApi = {
  listDocuments: () => apiFetch<AskDocument[]>(`${ASK_API_BASE}/documents`),
  deleteDocument: (id: string) => apiFetch<void>(`${ASK_API_BASE}/documents/${encodeURIComponent(id)}`, { method: "DELETE" }),
  reindexDocument: (id: string) => apiFetch<AskDocument>(`${ASK_API_BASE}/documents/${encodeURIComponent(id)}/reindex`, { method: "POST" }),
  getMemoryPreferences: () => apiFetch<{ enabled: boolean }>("/agent-memory/preferences"),
  setMemoryPreferences: (enabled: boolean) => apiFetch<{ enabled: boolean }>("/agent-memory/preferences", {
    method: "PUT", body: JSON.stringify({ enabled }),
  }),

  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<AskDocument>(`${ASK_API_BASE}/documents`, {
      method: "POST",
      body: form,
    });
  },

  // Conversations
  listConversations: (query = "", limit?: number, offset = 0) => {
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (limit) { params.set("limit", String(limit)); params.set("offset", String(offset)); }
    return apiFetch<AskConversation[]>(`${ASK_API_BASE}/conversations${params.size ? `?${params}` : ""}`);
  },

  createConversation: (payload: {
    title?: string;
    default_mode?: AskMode;
    default_depth?: AskDepth;
    language_hint?: string;
  }) =>
    apiFetch<AskConversation>(`${ASK_API_BASE}/conversations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteConversation: (conversationId: string) =>
    apiFetch<void>(`${ASK_API_BASE}/conversations/${conversationId}`, {
      method: "DELETE",
    }),

  renameConversation: (conversationId: string, title: string) =>
    apiFetch<AskConversation>(`${ASK_API_BASE}/conversations/${conversationId}`, {
      method: "PATCH", body: JSON.stringify({ title }),
    }),

  listMessages: (conversationId: string, limit?: number, before?: string) =>
    apiFetch<AskMessage[]>(
      `${ASK_API_BASE}/conversations/${conversationId}/messages${limit ? `?limit=${limit}${before ? `&before=${encodeURIComponent(before)}` : ""}` : ""}`
    ),

  sendMessage: async (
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
      agent_template?: AskAgentTemplate | null;
      reasoning_effort?: AskReasoningEffort | null;
      extra_params?: Record<string, unknown>;
    }
  ) => {
    const serialized = JSON.stringify(payload);
    const storageKey = `agroverse:ask-pending:${conversationId}`;
    let idempotencyKey = crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, "0")).join("");
    try {
      // Persist a digest for retry detection without storing the question or attachments.
      const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(serialized))),
        byte => byte.toString(16).padStart(2, "0")).join("");
      const pending = JSON.parse(sessionStorage.getItem(storageKey) || "null");
      if (pending?.digest === digest && typeof pending.key === "string") {
        idempotencyKey = pending.key;
      }
      sessionStorage.setItem(storageKey, JSON.stringify({ digest, key: idempotencyKey }));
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
      agent_template?: AskAgentTemplate | null;
      reasoning_effort?: AskReasoningEffort | null;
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

  getDocumentChunks: (
    documentId: string,
    params?: { page_number?: number | null; chunk_index?: number | null }
  ) => {
    const query = new URLSearchParams();
    if (params?.page_number != null) query.set("page_number", String(params.page_number));
    if (params?.chunk_index != null) query.set("chunk_index", String(params.chunk_index));
    const qs = query.toString();
    return apiFetch<AskDocumentChunksResponse>(
      `${ASK_API_BASE}/documents/${documentId}/chunks${qs ? `?${qs}` : ""}`
    );
  },

  documentDownloadUrl: (documentId: string) =>
    `${ASK_API_BASE}/documents/${documentId}/download`,

  listContracts: () =>
    apiFetch<ContractTrackerRunSummary[]>(`${ASK_API_BASE}/contracts`),

  confirmContractAsana: (jobId: string) =>
    apiFetch<{ contract_tracker: ContractTrackerResult; mcp_result: Record<string, unknown> }>(
      `${ASK_API_BASE}/contracts/${jobId}/confirm-asana`,
      { method: "POST" }
    ),

  listSupportEscalations: () =>
    apiFetch<SupportEscalationRunSummary[]>(`${ASK_API_BASE}/support-escalations`),

  confirmSupportSlack: (jobId: string) =>
    apiFetch<{ support_escalation: SupportEscalationResult; mcp_result: Record<string, unknown> }>(
      `${ASK_API_BASE}/support-escalations/${jobId}/confirm-slack`,
      { method: "POST" }
    ),

  updateSupportEscalation: (
    jobId: string,
    review_status: "pending_review" | "handed_off" | "resolved"
  ) =>
    apiFetch<{ support_escalation: SupportEscalationResult }>(
      `${ASK_API_BASE}/support-escalations/${jobId}`,
      {
        method: "PATCH",
        body: JSON.stringify({ review_status }),
      }
    ),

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
    apiFetch<MonitorRun | { status: "queued"; job_id: string }>(`${ASK_API_BASE}/monitors/${ruleId}/run`, {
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

  reviewDatasetRow: (datasetId: string, rowId: string, decision: "approved" | "rejected", notes: string) =>
    apiFetch<{ status: string }>(`${ASK_API_BASE}/datasets/${datasetId}/rows/${rowId}/review`, {
      method: "POST", body: JSON.stringify({ decision, notes }),
    }),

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
    payload: { tool_name: string; arguments: Record<string, unknown>; approval_confirmed: boolean; approval_request_id?: string }
  ) =>
    apiFetch<{
      tool_name?: string;
      result?: Record<string, unknown>;
      fenced_text?: string;
      injection_signals?: string[];
      status?: string;
      approval_request_id?: string;
    }>(`/integrations/${instanceId}/mcp/invoke`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listIntegrationUsage: (instanceId: string) =>
    apiFetch<IntegrationUsageItem[]>(`/integrations/${instanceId}/usage`),

  listDriveFiles: (query = "") => {
    const qs = query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
    return apiFetch<{ files: GoogleDriveFileItem[] }>(`${ASK_API_BASE}/drive/files${qs}`);
  },

  importDriveFile: (fileId: string) =>
    apiFetch<AskDocument>(`${ASK_API_BASE}/drive/import`, {
      method: "POST",
      body: JSON.stringify({ file_id: fileId }),
    }),

  importLeadsToOutreach: (payload: {
    job_id: string;
    discovered_company_ids?: string[];
    role_override?: "buyer" | "supplier" | "unknown";
  }) =>
    apiFetch<ImportedOutreachResult>("/outreach/import-from-ask", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getGmailStatus: () =>
    apiFetch<GmailConnectionStatus>("/outreach/gmail/status"),

  saveGmailCredentials: (payload: {
    client_id?: string;
    client_secret?: string;
    refresh_token?: string;
    access_token?: string;
    expires_in_seconds?: number;
  }) =>
    apiFetch<GmailConnectionStatus>("/outreach/gmail/credentials", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startGmailOAuth: (payload: {
    client_id?: string;
    client_secret?: string;
    redirect_uri?: string;
  }) =>
    apiFetch<{ authorize_url: string; redirect_uri: string }>("/outreach/gmail/oauth/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  disconnectGmail: () =>
    apiFetch<GmailConnectionStatus>("/outreach/gmail/credentials", {
      method: "DELETE",
    }),

  // Persistent Agent Memory (/api/v1/agent-memory)
  listMemories: () =>
    apiFetch<AgentMemoryItem[]>("/agent-memory"),

  saveMemory: (payload: { namespace?: string; memory_key: string; content: string }) =>
    apiFetch<AgentMemoryItem>("/agent-memory", {
      method: "PUT",
      body: JSON.stringify({ namespace: payload.namespace || "ask", ...payload }),
    }),

  deleteMemory: (memoryId: string) =>
    apiFetch<void>(`/agent-memory/${encodeURIComponent(memoryId)}`, {
      method: "DELETE",
    }),
};

export function subscribeJobEvents(
  jobId: string,
  sinceSeq: number,
  onEvent: (event: AskAgentEvent) => void,
  onError?: (err: unknown) => void,
  onComplete?: () => void
): () => void {
  const controller = new AbortController();

  const run = async () => {
    const { accessToken } = getStoredTokens();
    try {
      const res = await fetch(
        `${ASK_API_BASE}/jobs/${jobId}/events?since_seq=${sinceSeq}`,
        {
          cache: "no-store",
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
      const parse = createAskEventParser(({ id, event, data }) => {
        let parsed: Record<string, unknown>;
        try { parsed = JSON.parse(data) as Record<string, unknown>; }
        catch { return; }
        if (!parsed || typeof parsed !== "object") return;
        const seq = typeof parsed.seq === "number" ? parsed.seq : Number(id);
        if (!Number.isSafeInteger(seq) || seq < 0) return;
        const eventType = (parsed.event_type || event || "evidence") as AskAgentEvent["event_type"];
        onEvent({
          job_id: jobId, seq, event_type: eventType,
          payload_json: (parsed.payload_json as Record<string, unknown>) || parsed,
          created_at: typeof parsed.created_at === "string" ? parsed.created_at : undefined,
        });
      });
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          parse(decoder.decode(value, { stream: true }));
        }
        parse(decoder.decode(), true);
      } finally {
        reader.releaseLock();
      }
    } catch (err) {
      if (!controller.signal.aborted && onError) {
        onError(err);
      }
    } finally {
      onComplete?.();
    }
  };

  void run();
  return () => controller.abort();
}
