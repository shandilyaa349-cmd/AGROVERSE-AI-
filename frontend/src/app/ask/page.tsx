"use client";

import React, { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { saveAskRfqQuestion } from "@/lib/trade-draft";
import { useRouter, useSearchParams } from "next/navigation";
import { Brain, History, Cpu, Settings, Search, FileText, Radar, PanelLeft, Sparkles, ClipboardCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { askApi, subscribeJobEvents } from "@/lib/ask-api";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/components/LocaleProvider";
import { trackResearchCompletionOnce } from "@/lib/analytics";
import { AskSidebar } from "@/components/ask/AskSidebar";
import { AskMessageContent } from "@/components/ask/AskMessageContent";
import { AskJobProgress } from "@/components/ask/AskJobProgress";
import type {
  AgentMemoryItem,
  AskAgentEvent,
  AskCitation,
  AskConversation,
  AskDepth,
  AskDocument,
  AskDocumentChunksResponse,
  AskJob,
  AskJobResults,
  AskMessage,
  AskMode,
  BrowserProfileMeta,
  BrowserSession,
  ContractTrackerRunSummary,
  DatasetDefinition,
  IntegrationCatalogItem,
  IntegrationInstance,
  MonitorRule,
  MonitorRun,
  ProviderStatusResponse,
  SupportEscalationRunSummary,
  VaultSecretMeta,
} from "@/lib/ask-types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { AskComposer, SUGGESTED_PROMPTS, type ComposerSubmitPayload } from "@/components/ask/AskComposer";
import type { AskResultTab } from "@/components/ask/AskResultsPane";
import type { AskDrawerKind } from "@/components/ask/AskDrawers";

const AskDrawers = dynamic(() => import("@/components/ask/AskDrawers").then(m => m.AskDrawers));
const AskResultsPane = dynamic(() => import("@/components/ask/AskResultsPane").then(m => m.AskResultsPane));
const DocumentChunkModal = dynamic(() => import("@/components/ask/AskAgentInsights").then(m => m.DocumentChunkModal));
const GmailConnectModal = dynamic(() => import("@/components/outreach/GmailConnectModal").then(m => m.GmailConnectModal));

const WORKSPACE_RESOURCES = [
  "conversations",
  "jobs",
  "monitors",
  "datasets",
  "vault",
  "browserProfiles",
  "providerStatus",
  "integrationCatalog",
  "integrations",
  "contracts",
  "supportEscalations",
  "memories",
  "documents",
] as const;

type WorkspaceResource = (typeof WORKSPACE_RESOURCES)[number] | "messages" | "jobResults";

const WORKSPACE_RESOURCE_LABELS: Record<WorkspaceResource, string> = {
  conversations: "Conversation history",
  jobs: "Research jobs",
  monitors: "Monitors",
  datasets: "Datasets",
  vault: "Vault secrets",
  browserProfiles: "Browser profiles",
  providerStatus: "Provider status",
  integrationCatalog: "Integration catalog",
  integrations: "Installed integrations",
  contracts: "Contract tracker runs",
  supportEscalations: "Support escalation log",
  memories: "Agent memory",
  documents: "RAG knowledge documents",
  messages: "Conversation messages",
  jobResults: "Job results",
};

function AskWorkspaceInner() {
  const { locale, label } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { isAuthenticated, loading: authLoading, canBuy } = useAuth();

  const initialMode = (searchParams.get("mode") as AskMode) || "auto";
  const initialDepth = (searchParams.get("depth") as AskDepth) || "standard";
  const initialConv = searchParams.get("conv");

  const [mode, setMode] = useState<AskMode>(initialMode);
  const [depth, setDepth] = useState<AskDepth>(initialDepth);
  const [openDrawer, setOpenDrawer] = useState<AskDrawerKind>(null);
  const [activeTab, setActiveTab] = useState<AskResultTab>("events");
  const [policyMode, setPolicyMode] = useState("local_only");

  const [conversations, setConversations] = useState<AskConversation[]>([]);
  const [conversationsHaveMore, setConversationsHaveMore] = useState(false);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const conversationPageLock = useRef(false);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(initialConv);
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [historyCursor, setHistoryCursor] = useState<string | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const olderLock = useRef(false);
  const threadRef = useRef<HTMLElement>(null);
  const threadScroll = useRef<{ kind: "bottom" } | { kind: "preserve"; height: number; top: number } | null>(null);
  const [jobs, setJobs] = useState<AskJob[]>([]);
  const [activeJob, setActiveJob] = useState<AskJob | null>(null);
  const [events, setEvents] = useState<AskAgentEvent[]>([]);
  const [results, setResults] = useState<AskJobResults | null>(null);

  const [browserSession, setBrowserSession] = useState<BrowserSession | null>(null);
  const [monitors, setMonitors] = useState<MonitorRule[]>([]);
  const [monitorRuns, setMonitorRuns] = useState<MonitorRun[]>([]);
  const [datasets, setDatasets] = useState<DatasetDefinition[]>([]);
  const [activeDataset, setActiveDataset] = useState<DatasetDefinition | null>(null);

  const [vaultSecrets, setVaultSecrets] = useState<VaultSecretMeta[]>([]);
  const [browserProfiles, setBrowserProfiles] = useState<BrowserProfileMeta[]>([]);
  const [providerStatus, setProviderStatus] = useState<ProviderStatusResponse | null>(null);
  const [catalog, setCatalog] = useState<IntegrationCatalogItem[]>([]);
  const [instances, setInstances] = useState<IntegrationInstance[]>([]);
  const [contractRuns, setContractRuns] = useState<ContractTrackerRunSummary[]>([]);
  const [escalationRuns, setEscalationRuns] = useState<SupportEscalationRunSummary[]>([]);
  const [memories, setMemories] = useState<AgentMemoryItem[]>([]);
  const [documents, setDocuments] = useState<AskDocument[]>([]);

  const [inspectedCitation, setInspectedCitation] = useState<AskCitation | null>(null);
  const [inspectedChunks, setInspectedChunks] = useState<AskDocumentChunksResponse | null>(null);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [chunksError, setChunksError] = useState<string | null>(null);
  const [gmailOpen, setGmailOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [resourceErrors, setResourceErrors] = useState<Partial<Record<WorkspaceResource, unknown>>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [workerOfflineHint, setWorkerOfflineHint] = useState(false);
  const [streamWarning, setStreamWarning] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);

  const sseStopRef = useRef<(() => void) | null>(null);
  const submitLockRef = useRef(false);
  const conversationLoadRef = useRef(0);
  const streamVersionRef = useRef(0);
  const workspaceRequestSequence = useRef(0);
  const hasActiveDatasetRef = useRef(false);

  useEffect(() => {
    hasActiveDatasetRef.current = Boolean(activeDataset);
  }, [activeDataset]);

  const refreshWorkspace = useCallback(async (resource?: WorkspaceResource) => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      setResourceErrors({});
      return;
    }

    const requestId = ++workspaceRequestSequence.current;
    const requestedResources = resource ? [resource] : [...WORKSPACE_RESOURCES];
    const settled = await Promise.all(
      requestedResources.map(async (key) => {
        try {
          let value: unknown;
          switch (key) {
            case "conversations": value = await askApi.listConversations("", 50); break;
            case "jobs": value = await askApi.listJobs(); break;
            case "monitors": value = await askApi.listMonitors(); break;
            case "datasets": value = await askApi.listDatasets(); break;
            case "vault": value = await askApi.listVault(); break;
            case "browserProfiles": value = await askApi.listBrowserProfiles(); break;
            case "providerStatus": value = await askApi.getProviderStatus(); break;
            case "integrationCatalog": value = await askApi.listIntegrationCatalog(); break;
            case "integrations": value = await askApi.listIntegrations(); break;
            case "contracts": value = await askApi.listContracts(); break;
            case "supportEscalations": value = await askApi.listSupportEscalations(); break;
            case "memories": value = await askApi.listMemories(); break;
            case "documents": value = await askApi.listDocuments(); break;
            default: return { resource: key, error: new Error("Unsupported workspace resource") };
          }
          if (key === "conversations" && requestId === workspaceRequestSequence.current) {
            setConversations(value as AskConversation[]);
            setConversationsHaveMore((value as AskConversation[]).length === 50);
            setLoading(false);
          }
          return { resource: key, value };
        } catch (error) {
          if (key === "conversations" && requestId === workspaceRequestSequence.current) setLoading(false);
          return { resource: key, error };
        }
      })
    );

    if (requestId !== workspaceRequestSequence.current) return;

    for (const result of settled) {
      if ("error" in result) continue;
      switch (result.resource) {
        case "conversations": {
          const value = result.value as AskConversation[];
          setConversations(value);
          break;
        }
        case "jobs": setJobs(result.value as AskJob[]); break;
        case "monitors": setMonitors(result.value as MonitorRule[]); break;
        case "datasets": {
          const value = result.value as DatasetDefinition[];
          setDatasets(value);
          if (!hasActiveDatasetRef.current && value.length > 0) {
            try {
              setActiveDataset(await askApi.getDataset(value[0].id));
            } catch (error) {
              setActiveDataset(value[0]);
              setResourceErrors((prev) => ({ ...prev, datasets: error }));
            }
          }
          break;
        }
        case "vault": setVaultSecrets(result.value as VaultSecretMeta[]); break;
        case "browserProfiles": setBrowserProfiles(result.value as BrowserProfileMeta[]); break;
        case "providerStatus": setProviderStatus(result.value as ProviderStatusResponse); break;
        case "integrationCatalog": setCatalog(result.value as IntegrationCatalogItem[]); break;
        case "integrations": setInstances(result.value as IntegrationInstance[]); break;
        case "contracts": setContractRuns(result.value as ContractTrackerRunSummary[]); break;
        case "supportEscalations": setEscalationRuns(result.value as SupportEscalationRunSummary[]); break;
        case "memories": setMemories(result.value as AgentMemoryItem[]); break;
        case "documents": setDocuments(result.value as AskDocument[]); break;
      }
    }

    setResourceErrors((prev) => {
      const next = resource ? { ...prev } : {};
      for (const result of settled) {
        if ("error" in result) next[result.resource] = result.error;
        else delete next[result.resource];
      }
      return next;
    });
    setLoading(false);
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return refreshWorkspace();
    });
    return () => {
      active = false;
    };
  }, [refreshWorkspace]);

  const hasProviderStatus = Boolean(providerStatus);
  const ollamaAvailable = Boolean(providerStatus?.ollama?.available);

  useEffect(() => {
    if (!isAuthenticated || !hasProviderStatus) return;
    let active = true;
    let pending = false;
    const checkProvider = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const status = await askApi.getProviderStatus();
        if (active) setProviderStatus(status);
      } catch {
        // Keep the last successful status on a transient API error.
      } finally {
        pending = false;
      }
    };
    const timer = window.setInterval(checkProvider, ollamaAvailable ? 60000 : 10000);
    document.addEventListener("visibilitychange", checkProvider);
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", checkProvider);
    };
  }, [isAuthenticated, hasProviderStatus, ollamaAvailable]);

  const loadConversationMessages = useCallback(
    async (convId: string) => {
      if (!isAuthenticated) return;
      const sequence = ++conversationLoadRef.current;
      try {
        const msgs = await askApi.listMessages(convId, 50);
        if (sequence !== conversationLoadRef.current) return;
        const thread = threadRef.current;
        if (!thread || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80) {
          threadScroll.current = { kind: "bottom" };
        }
        setHistoryCursor(msgs.length === 50 ? msgs[0].id : null);
        setMessages((previous) => [...msgs, ...previous.filter((message) =>
          message.conversation_id === convId && !msgs.some((saved) => saved.id === message.id))]
          .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id)));
        setResourceErrors((prev) => {
          const next = { ...prev };
          delete next.messages;
          delete next.jobResults;
          return next;
        });
        const latestJobMsg = [...msgs].reverse().find((m) => m.job_id);
        if (latestJobMsg?.job_id) {
          const jobResult = await Promise.resolve(askApi.getJob(latestJobMsg.job_id))
            .then((value) => ({ status: "fulfilled" as const, value }), (reason: unknown) => ({ status: "rejected" as const, reason }));
          if (sequence !== conversationLoadRef.current) return;
          if (jobResult.status === "fulfilled") setActiveJob(jobResult.value);
          const resultsResult = jobResult.status === "fulfilled" && ["completed", "partial", "failed", "cancelled"].includes(jobResult.value.status)
            ? await Promise.resolve(askApi.getJobResults(latestJobMsg.job_id))
              .then((value) => ({ status: "fulfilled" as const, value }), (reason: unknown) => ({ status: "rejected" as const, reason }))
            : null;
          if (sequence !== conversationLoadRef.current) return;
          if (resultsResult?.status === "fulfilled") setResults(resultsResult.value);
          setResourceErrors((prev) => {
            const next = { ...prev };
            if (jobResult.status === "rejected") next.jobs = jobResult.reason;
            else delete next.jobs;
            if (resultsResult?.status === "rejected") next.jobResults = resultsResult.reason;
            else delete next.jobResults;
            return next;
          });
        }
      } catch (err) {
        if (sequence !== conversationLoadRef.current) return;
        setResourceErrors((prev) => ({ ...prev, messages: err }));
      }
    },
    [isAuthenticated]
  );

  useLayoutEffect(() => {
    const thread = threadRef.current;
    const intent = threadScroll.current;
    if (!thread || !intent) return;
    if (intent.kind === "bottom") thread.scrollTop = thread.scrollHeight;
    else thread.scrollTop = intent.top + thread.scrollHeight - intent.height;
    threadScroll.current = null;
  }, [messages, loading, authLoading, isAuthenticated]);

  const loadMoreConversations = async () => {
    if (conversationPageLock.current) return;
    const requestId = workspaceRequestSequence.current;
    conversationPageLock.current = true;
    setLoadingConversations(true);
    try {
      const page = await askApi.listConversations("", 50, conversations.length);
      if (requestId !== workspaceRequestSequence.current) return;
      setConversations(previous => [...previous, ...page.filter(item => !previous.some(p => p.id === item.id))]);
      setConversationsHaveMore(page.length === 50);
    } catch (err) {
      setError(err);
    } finally {
      conversationPageLock.current = false;
      setLoadingConversations(false);
    }
  };

  const loadOlderMessages = async () => {
    if (!activeConversationId || !historyCursor || olderLock.current) return;
    const sequence = conversationLoadRef.current;
    olderLock.current = true;
    setLoadingOlder(true);
    try {
      const older = await askApi.listMessages(activeConversationId, 50, historyCursor);
      if (sequence !== conversationLoadRef.current) return;
      const thread = threadRef.current;
      if (thread) threadScroll.current = { kind: "preserve", height: thread.scrollHeight, top: thread.scrollTop };
      setMessages(previous => [...older.filter(item => !previous.some(p => p.id === item.id)), ...previous]);
      setHistoryCursor(older.length === 50 ? older[0].id : null);
    } catch (err) {
      if (sequence === conversationLoadRef.current) setError(err);
    } finally {
      olderLock.current = false;
      setLoadingOlder(false);
    }
  };

  useEffect(() => {
    if (!activeConversationId || !isAuthenticated) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadConversationMessages(activeConversationId);
    });
    return () => {
      active = false;
      conversationLoadRef.current += 1;
    };
  }, [activeConversationId, isAuthenticated, loadConversationMessages]);

  const retryResource = useCallback(
    (resource: WorkspaceResource) => {
      if (resource === "messages" || resource === "jobResults") {
        if (activeConversationId) void loadConversationMessages(activeConversationId);
        return;
      }
      void refreshWorkspace(resource);
    },
    [activeConversationId, loadConversationMessages, refreshWorkspace]
  );

  // Preserve mode/conv in URL query without full reload
  useEffect(() => {
    const params = new URLSearchParams();
    params.set("mode", mode);
    params.set("depth", depth);
    if (activeConversationId) params.set("conv", activeConversationId);
    router.replace(`/ask?${params.toString()}`, { scroll: false });
  }, [mode, depth, activeConversationId, router]);

  useEffect(() => {
    return () => {
      if (sseStopRef.current) sseStopRef.current();
    };
  }, []);

  const attachJobStream = useCallback(
    (job: AskJob, convId: string) => {
      if (sseStopRef.current) sseStopRef.current();
      const version = ++streamVersionRef.current;
      setActiveJob(job);
      setResults(null);
      setEvents([]);
      setStreamWarning(false);
      setActiveTab("events");

      let stopped = false;
      let lastSeq = 0;
      let polling = false;
      let eventStop: (() => void) | null = null;
      const pollTimer = window.setInterval(() => {
        if (polling || stopped) return;
        polling = true;
        void askApi.getJob(job.id).then((latest) => {
          if (stopped) return;
          setActiveJob(latest);
          if (latest.status === "completed") trackResearchCompletionOnce(latest.id);
          if (["completed", "partial", "failed", "cancelled"].includes(latest.status)) finish();
          else readEvents();
        }).catch(() => undefined).finally(() => { polling = false; });
      }, 5000);
      const finish = () => {
        if (stopped) return;
        stopped = true;
        if (version === streamVersionRef.current) setStreamWarning(false);
        window.clearInterval(pollTimer);
        eventStop?.();
        sseStopRef.current = null;
        void Promise.all([
          askApi.getJob(job.id).then((latest) => { if (version === streamVersionRef.current) setActiveJob(latest); }).catch((err) => {
            setResourceErrors((prev) => ({ ...prev, jobs: err }));
          }),
          askApi.getJobResults(job.id).then((res) => {
            if (version !== streamVersionRef.current) return;
            setResults(res);
            if (res.contract_tracker) {
              setActiveTab("contracts");
            } else if (res.support_escalation?.escalated) {
              setActiveTab("escalations");
            } else if (res.search_results?.length && !res.discovered_companies?.length) {
              setActiveTab("search_fetch");
            } else if (res.discovered_companies?.length) {
              setActiveTab("leads");
            }
          }).catch((err) => {
            setResourceErrors((prev) => ({ ...prev, jobResults: err }));
          }),
          loadConversationMessages(convId),
          refreshWorkspace(),
        ]);
      };
      function readEvents() {
        eventStop?.();
        eventStop = subscribeJobEvents(
        job.id,
        lastSeq,
        (ev) => {
          if (stopped) return;
          setStreamWarning(false);
          lastSeq = Math.max(lastSeq, ev.seq);
          setEvents((prev) =>
            prev.some((p) => p.seq === ev.seq) ? prev : [...prev, ev]
          );
          if (
            ev.event_type === "completed" ||
            ev.event_type === "failed" ||
            ev.event_type === "cancelled"
          ) {
            // A retried job retains events from earlier attempts. Check the
            // current persisted status before treating a replay as terminal.
            void askApi.getJob(job.id).then((latest) => {
              if (stopped || version !== streamVersionRef.current) return;
              setActiveJob(latest);
              if (latest.status === "completed") trackResearchCompletionOnce(latest.id);
              if (["completed", "partial", "failed", "cancelled"].includes(latest.status)) finish();
            }).catch(() => { if (!stopped) setStreamWarning(true); });
          }
        },
        () => {
          if (!stopped && version === streamVersionRef.current) setStreamWarning(true);
        }
        );
      }
      readEvents();
      sseStopRef.current = () => {
        stopped = true;
        window.clearInterval(pollTimer);
        eventStop?.();
      };
    },
    [loadConversationMessages, refreshWorkspace]
  );

  // Reattach after a reload, when there is no live stream for the saved job.
  useEffect(() => {
    if (!activeConversationId || activeJob?.conversation_id !== activeConversationId ||
        !["queued", "running"].includes(activeJob.status) || sseStopRef.current) return;
    attachJobStream(activeJob, activeConversationId);
  }, [activeConversationId, activeJob, attachJobStream]);

  // Surface a clear hint if a queued job sits unclaimed for >10s (worker offline).
  const activeJobId = activeJob?.id;
  const activeJobStatus = activeJob?.status;
  const activeJobCreatedAt = activeJob?.created_at;
  useEffect(() => {
    if (activeJobStatus !== "queued" || !activeJobId) {
      const resetTimer = window.setTimeout(() => setWorkerOfflineHint(false), 0);
      return () => window.clearTimeout(resetTimer);
    }
    const createdMs = activeJobCreatedAt ? Date.parse(activeJobCreatedAt) : NaN;
    const elapsedMs = Number.isFinite(createdMs) ? Math.max(0, Date.now() - createdMs) : 0;
    const delayMs = Math.max(0, 10_000 - elapsedMs);
    const timer = window.setTimeout(() => setWorkerOfflineHint(true), delayMs);
    return () => window.clearTimeout(timer);
  }, [activeJobId, activeJobStatus, activeJobCreatedAt]);

  const handleComposerSubmit = async (payload: ComposerSubmitPayload) => {
    if (submitLockRef.current) return false;
    submitLockRef.current = true;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      let convId = activeConversationId;
      if (!convId) {
        const created = await askApi.createConversation({
          title: payload.goal.slice(0, 60),
          default_mode: payload.mode,
          default_depth: payload.depth,
          language_hint: locale,
        });
        convId = created.id;
        setActiveConversationId(created.id);
        setConversations((prev) => [created, ...prev]);
      }

      const res = await askApi.sendMessage(convId, {
        content: payload.goal,
        mode: payload.mode,
        depth: payload.depth,
        filters: payload.filters,
        attachments: payload.attachments,
        max_records: payload.maxRecords,
        budget: { ...payload.budget, policy_mode: policyMode },
        output_schema: payload.outputSchema,
        vault_secret_refs: payload.vaultSecretRefs,
        browser_profile_id: payload.browserProfileId,
        agent_template: payload.agentTemplate || null,
        reasoning_effort: payload.reasoningEffort,
        extra_params: { ...payload.extraParams, policy_mode: policyMode, response_language: locale,
          ...(searchParams.get("shipment") ? { trade_shipment_id: searchParams.get("shipment") } : {}) },
      });

      threadScroll.current = { kind: "bottom" };
      setMessages((prev) => prev.some((message) => message.id === res.message.id) ? prev : [...prev, res.message]);
      attachJobStream(res.job, convId);
      return true;
    } catch (err) {
      setError(err);
      return false;
    } finally {
      submitLockRef.current = false;
      setSubmitting(false);
    }
  };

  const handleQuickAction = async (
    kind: "start_browser" | "create_monitor" | "create_dataset",
    params: Record<string, unknown>
  ) => {
    setError(null);
    setNotice(null);
    try {
      if (kind === "start_browser") {
        // Move the results pane immediately so a slow public page navigation
        // has visible progress instead of making the Run button feel inert.
        setActiveTab("browser");
        setNotice("Starting isolated browser session…");
        const sess = await askApi.startBrowserSession({
          start_url: String(params.start_url),
          timeout_minutes: Number(params.timeout_minutes || 15),
          profile_id: (params.profile_id as string | null) || null,
        });
        setBrowserSession(sess);
        setNotice(
          sess.status === "active"
            ? "Isolated browser session started."
            : `Browser session ${sess.status}.`
        );
      } else if (kind === "create_monitor") {
        await askApi.createMonitor({
          name: String(params.name),
          target_type: params.target_type as "url" | "topic" | "rfq_watch",
          target_value: String(params.target_value),
          condition_prompt: String(params.condition_prompt),
          cadence_minutes: Number(params.cadence_minutes || 60),
          notify_in_app: Boolean(params.notify_in_app),
        });
        setActiveTab("monitors");
        setNotice("Monitor rule created.");
        void refreshWorkspace();
      } else if (kind === "create_dataset") {
        const ds = await askApi.createDataset({
          name: String(params.name),
          prompt: String(params.prompt),
          schema_json: params.schema_json as Array<{ name: string; type?: string }>,
          filters_json: params.filters_json as Record<string, unknown>,
          target_count: Number(params.target_count || 10),
          conversation_id: activeConversationId,
        });
        const full = await askApi.getDataset(ds.id).catch(() => ds);
        setActiveDataset(full);
        setActiveTab("datasets");
        setNotice(`Dataset "${ds.name}" created.`);
        void refreshWorkspace();
      }
    } catch (err) {
      setError(err);
    }
  };

  const closeMobileSidebar = useCallback(() => setMobileSidebarOpen(false), []);
  const [composerKey, setComposerKey] = useState(0);
  const [composerGoal, setComposerGoal] = useState("");

  const selectConversation = (id: string | null) => {
    if (submitLockRef.current) return;
    streamVersionRef.current += 1;
    conversationLoadRef.current += 1;
    sseStopRef.current?.();
    sseStopRef.current = null;
    setActiveConversationId(id);
    setMessages([]);
    setHistoryCursor(null);
    setResults(null);
    setActiveJob(null);
    setEvents([]);
    setStreamWarning(false);
    setError(null);
    setNotice(null);
    setResourceErrors((previous) => {
      const next = { ...previous };
      delete next.messages;
      delete next.jobResults;
      return next;
    });
    setComposerKey((key) => key + 1);
    setComposerGoal("");
    setOpenDrawer(null);
  };

  const selectSavedDataset = (id: string) => {
    void askApi.getDataset(id).then((dataset) => {
      setActiveDataset(dataset);
      setActiveTab("datasets");
      setToolsOpen(true);
      window.setTimeout(() => document.getElementById("ask-workspace-tools")?.scrollIntoView({ block: "start" }), 0);
    }).catch(setError);
  };

  const downloadReport = (id: string) => {
    void (async () => {
      try {
        const report = await apiFetch<Blob>(askApi.reportUrl(id), { responseType: "blob" });
        const url = URL.createObjectURL(report);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `ask-report-${id.slice(0, 8)}.pdf`;
        anchor.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 5000);
      } catch (error) { setError(error); }
    })();
  };

  const handleInspectDocument = useCallback(async (citation: AskCitation) => {
    setInspectedCitation(citation);
    setInspectedChunks(null);
    setChunksError(null);
    if (!citation.document_id) return;
    setChunksLoading(true);
    try {
      const data = await askApi.getDocumentChunks(citation.document_id, {
        page_number: citation.page_number ?? undefined,
        chunk_index: citation.chunk_index ?? undefined,
      });
      setInspectedChunks(data);
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : "Could not load document chunks.");
    } finally {
      setChunksLoading(false);
    }
  }, []);

  if (authLoading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:py-14">
        <section className="ask-entry">
          <div className="ask-entry-intro">
            <h1 className="text-3xl font-semibold text-ink sm:text-4xl">Agricultural trade research</h1>
            <p className="mt-3 max-w-lg text-base leading-7 text-muted">
              Sign in to ASK to research companies, review source evidence and organize your findings in a private workspace.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/auth/login?next=%2Fask" className="btn-primary px-5 py-2 text-sm">Sign in</Link>
              <Link href="/auth/register?next=%2Fask" className="btn-secondary px-5 py-2 text-sm">Join free</Link>
            </div>
            <p className="mt-6 text-xs text-muted">ASK by Aman Shandilya</p>
          </div>
          <div className="ask-entry-tools">
            {[
              { icon: Search, title: "Search sources", text: "Find relevant public trade and company information." },
              { icon: FileText, title: "Review evidence", text: "Inspect citations and organize research datasets." },
              { icon: Radar, title: "Monitor changes", text: "Track sources with scheduled monitors." },
            ].map(({ icon: Icon, title, text }) => (
              <div key={title} className="ask-entry-tool">
                <Icon className="h-5 w-5 shrink-0 text-brand" aria-hidden="true" />
                <div><h2 className="font-semibold text-ink">{title}</h2><p className="mt-1 text-sm text-muted">{text}</p></div>
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="ask-workspace">
      <header className="ask-workspace-header">
        <div className="ask-workspace-title">
          <button type="button" className="ask-sidebar-desktop-toggle" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!sidebarCollapsed} onClick={() => setSidebarCollapsed((value) => !value)}><PanelLeft size={20} /></button>
          <button type="button" className="ask-sidebar-mobile-toggle" aria-label="Open conversation sidebar"
            aria-expanded={mobileSidebarOpen} onClick={() => setMobileSidebarOpen(true)}><PanelLeft size={20} /></button>
          <div><h1>ASK AI</h1><p>Agricultural research workspace</p>
            {providerStatus && <span className={`ask-provider-status ${ollamaAvailable ? "is-connected" : ""}`} role="status">
              <span aria-hidden="true" />{ollamaAvailable ? "Local AI connected" : "Local AI offline · Deterministic mode"}
            </span>}
          </div>
        </div>
        <details className="ask-header-tools">
          <summary>Workspace tools</summary>
          <div>
            <button type="button" onClick={() => setOpenDrawer("history")}><History size={16} /> History</button>
            <button type="button" onClick={() => setOpenDrawer("memory")}><Brain size={16} /> Memory &amp; documents</button>
            <button type="button" onClick={() => setOpenDrawer("usage")}><Cpu size={16} /> Usage &amp; providers</button>
            <button type="button" onClick={() => setOpenDrawer("settings")}><Settings size={16} /> Settings &amp; integrations</button>
            <Link href="/approvals"><ClipboardCheck size={16} /> Approval center</Link>
          </div>
        </details>
      </header>

      {notice && (
        <div className="mb-4 rounded-lg border border-line bg-leaf px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {workerOfflineHint && activeJob?.status === "queued" && (
        <div
          role="status"
          className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-50 px-4 py-2.5 text-xs text-amber-950"
        >
          <span>
            <strong>ASK Worker Offline:</strong> This job has been queued for over 10 seconds. Start the background worker (
            <code>python -m app.ask_worker</code> or <code>.\scripts\start_local.ps1</code>) to process queued jobs.
          </span>
          <button
            type="button"
            onClick={() => {
              void askApi.getJob(activeJob.id).then(setActiveJob).catch(setError);
              void refreshWorkspace("jobs");
            }}
            className="btn-secondary px-3 py-1 text-xs"
          >
            Refresh status
          </button>
        </div>
      )}
      {error ? <div className="mb-4"><ErrorBanner error={error} /></div> : null}
      {Object.entries(resourceErrors).map(([key, resourceError]) => {
        const resource = key as WorkspaceResource;
        return (
          <div key={resource} className="mb-3">
            <ErrorBanner
              error={resourceError}
              onRetry={() => retryResource(resource)}
            />
            <p className="mt-1 px-1 text-[11px] text-warning">
              {WORKSPACE_RESOURCE_LABELS[resource]} could not be loaded. Existing data is preserved; retry when ready.
            </p>
          </div>
        );
      })}
      {openDrawer && <AskDrawers
        openDrawer={openDrawer}
        onClose={() => setOpenDrawer(null)}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={selectConversation}
        onDeleteConversation={(id) => {
          void askApi
            .deleteConversation(id)
            .then(() => {
              setConversations((prev) => prev.filter((c) => c.id !== id));
              if (activeConversationId === id) {
                sseStopRef.current?.();
                sseStopRef.current = null;
                setActiveConversationId(null);
                setMessages([]);
                setActiveJob(null);
                setResults(null);
                setEvents([]);
              }
            })
            .catch(setError);
        }}
        onNewConversation={() => selectConversation(null)}
        memories={memories}
        documents={documents}
        onInspectDocument={(doc) =>
          void handleInspectDocument({
            document_id: doc.id,
            title: doc.original_filename,
            source_type: "uploaded_document",
            url: askApi.documentDownloadUrl(doc.id),
          })
        }
        jobs={jobs}
        providerStatus={providerStatus}
        vaultSecrets={vaultSecrets}
        browserProfiles={browserProfiles}
        catalog={catalog}
        instances={instances}
        policyMode={policyMode}
        setPolicyMode={setPolicyMode}
        onOpenGmailConnect={() => setGmailOpen(true)}
        onRefreshAll={() => void refreshWorkspace()}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />}

      {loading ? <LoadingSkeleton rows={3} label="Loading ASK workspace" /> : (
        <div className={`ask-workspace-shell ${sidebarCollapsed ? "is-sidebar-collapsed" : ""}`}>
          <AskSidebar conversations={conversations} datasets={datasets} activeId={activeConversationId}
            mobileOpen={mobileSidebarOpen} collapsed={sidebarCollapsed} onClose={closeMobileSidebar}
            hasMore={conversationsHaveMore} loadingMore={loadingConversations} onLoadMore={() => void loadMoreConversations()}
            onNew={() => selectConversation(null)} onSelect={selectConversation} onDataset={selectSavedDataset} />
          <div className="ask-chat-column">
            <section ref={threadRef} className="ask-thread" aria-label="Conversation" aria-live="polite" tabIndex={0}>
              {historyCursor && <button type="button" className="btn-secondary" disabled={loadingOlder}
                onClick={() => void loadOlderMessages()}>{loadingOlder ? "Loading earlier messages…" : "Load earlier messages"}</button>}
              {messages.length === 0 ? (
                <div className="ask-thread-empty">
                  <div className="ask-empty-icon"><Search size={24} aria-hidden="true" /></div>
                  <h2>What would you like to research?</h2>
                  <p>Ask a question about agricultural trade. Review the sources and limitations in each answer.</p>
                  <div className="ask-prompt-suggestions" aria-label="Suggested questions">
                    {SUGGESTED_PROMPTS.map((prompt) => <button type="button" key={prompt} onClick={() => {
                      setComposerGoal(label(prompt));
                      document.getElementById("ask-goal")?.focus();
                    }}><Sparkles size={16} aria-hidden="true" />{label(prompt)}</button>)}
                  </div>
                </div>
              ) : messages.map((message) => (
                <AskMessageContent key={message.id} message={message}
                  onInspect={(citation) => void handleInspectDocument(citation)} onDownload={downloadReport} />
              ))}
            </section>
            {activeJob && <AskJobProgress job={activeJob} events={events} />}
            {streamWarning && <p role="status" className="ask-upload-error">Live events are unavailable. ASK is checking the saved job status.</p>}
            <div className="ask-composer-dock">
              {canBuy && messages.some(m => m.role === "user") && <button type="button" className="btn-secondary mb-2" onClick={() => {
                const question = [...messages].reverse().find(m => m.role === "user")?.content || "";
                if (saveAskRfqQuestion(question)) router.push("/rfqs?compose=1&from_ask=1");
                else setNotice("Unable to transfer this question. Open an RFQ and enter the details manually.");
              }}>Draft RFQ from latest question</button>}
              <AskComposer key={composerKey} mode={mode} setMode={setMode} depth={depth} setDepth={setDepth}
                activeJob={activeJob} submitting={submitting} goal={composerGoal} setGoal={setComposerGoal}
                vaultSecrets={vaultSecrets} browserProfiles={browserProfiles}
                installedModels={providerStatus?.ollama?.installed_models || providerStatus?.ollama?.models || []}
                onSubmit={handleComposerSubmit} onUploadAttachment={(file) => askApi.uploadDocument(file)}
                onCancel={(jobId) => void askApi.cancelJob(jobId).then((job) => {
                  setActiveJob(job); setNotice("Job cancellation requested.");
                }).catch(setError)}
                onRetry={(jobId) => void askApi.retryJob(jobId).then((job) => {
                  if (activeConversationId) attachJobStream(job, activeConversationId);
                }).catch(setError)}
                onQuickAction={(kind, params) => void handleQuickAction(kind, params)} />
            </div>
            <details id="ask-workspace-tools" className="ask-results-tools" open={toolsOpen}
              onToggle={(event) => setToolsOpen(event.currentTarget.open)}>
              <summary>Research tools and detailed results</summary>
          {toolsOpen && <AskResultsPane
            activeTab={activeTab}
            setActiveTab={setActiveTab}
            activeJob={activeJob}
            events={events}
            results={results}
            browserSession={browserSession}
            setBrowserSession={setBrowserSession}
            monitors={monitors}
            monitorRuns={monitorRuns}
            onSelectMonitorRuns={(ruleId) =>
              void askApi.listMonitorRuns(ruleId).then(setMonitorRuns).catch(setError)
            }
            datasets={datasets}
            activeDataset={activeDataset}
            onSelectDataset={(dsId) =>
              void askApi.getDataset(dsId).then(setActiveDataset).catch(setError)
            }
            onFetchUrlFromSearch={(url) => {
              void handleComposerSubmit({
                goal: `Fetch ${url}`,
                mode: "fetch",
                depth: "quick",
                agentTemplate: "",
                reasoningEffort: "low",
                filters: {},
                maxRecords: 1,
                budget: { max_seconds: 30, max_cost_usd: 0, max_urls: 1 },
                outputSchema: null,
                vaultSecretRefs: [],
                browserProfileId: null,
                attachments: [],
                extraParams: { urls: [url], format: "markdown", extract_links: true, extract_metadata: true },
              });
            }}
            onRefreshMonitors={() => void refreshWorkspace()}
            onRefreshDatasets={() => void refreshWorkspace()}
            contractRuns={contractRuns}
            escalationRuns={escalationRuns}
            onInspectDocument={(cit) => void handleInspectDocument(cit)}
            onConfirmContractAsana={async (jobId) => {
              try {
                const res = await askApi.confirmContractAsana(jobId);
                setResults((prev) =>
                  prev && prev.job.id === jobId ? { ...prev, contract_tracker: res.contract_tracker } : prev
                );
                setNotice("Contract Asana draft confirmed.");
                void refreshWorkspace("contracts");
              } catch (err) {
                setError(err);
              }
            }}
            onConfirmSupportSlack={async (jobId) => {
              try {
                const res = await askApi.confirmSupportSlack(jobId);
                setResults((prev) =>
                  prev && prev.job.id === jobId ? { ...prev, support_escalation: res.support_escalation } : prev
                );
                setNotice("Support escalation Slack handoff confirmed.");
                void refreshWorkspace("supportEscalations");
              } catch (err) {
                setError(err);
              }
            }}
            onUpdateEscalationStatus={async (jobId, status) => {
              try {
                const res = await askApi.updateSupportEscalation(jobId, status);
                setResults((prev) =>
                  prev && prev.job.id === jobId ? { ...prev, support_escalation: res.support_escalation } : prev
                );
                setNotice(`Escalation marked as ${status}.`);
                void refreshWorkspace("supportEscalations");
              } catch (err) {
                setError(err);
              }
            }}
            onNotice={(m) => setNotice(m)}
            onError={(e) => setError(e)}
          />}
            </details>
          </div>
      </div>
      )}

      {inspectedCitation && <DocumentChunkModal
        citation={inspectedCitation}
        data={inspectedChunks}
        loading={chunksLoading}
        error={chunksError}
        onClose={() => {
          setInspectedCitation(null);
          setInspectedChunks(null);
          setChunksError(null);
        }}
      />}
      {gmailOpen && <GmailConnectModal
        open={gmailOpen}
        onClose={() => setGmailOpen(false)}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />}
    </div>
  );
}

export default function AskPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-7xl px-4 py-8">
          <LoadingSkeleton rows={3} />
        </div>
      }
    >
      <AskWorkspaceInner />
    </Suspense>
  );
}
