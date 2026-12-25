"use client";

import React, { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { saveAskRfqQuestion } from "@/lib/trade-draft";
import { useRouter, useSearchParams } from "next/navigation";
import { Brain, History, Cpu, Settings, Search, FileText, Radar, PanelLeft, Sparkles, ClipboardCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { askApi, subscribeJobEvents } from "@/lib/ask-api";
import { createAskEventBatcher, mergeAskEvents } from "@/lib/ask-event-batch";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/components/LocaleProvider";
import { trackResearchCompletionOnce } from "@/lib/analytics";
import { AskSidebar } from "@/components/ask/AskSidebar";
import { AskMessageContent } from "@/components/ask/AskMessageContent";
import { AskPriceComparison } from "@/components/ask/AskPriceComparison";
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
import styles from "./ask-workspace.module.css";

const AskDrawers = dynamic(() => import("@/components/ask/AskDrawers").then(m => m.AskDrawers));
const AskResultsPane = dynamic(() => import("@/components/ask/AskResultsPane").then(m => m.AskResultsPane));
const DocumentChunkModal = dynamic(() => import("@/components/ask/AskAgentInsights").then(m => m.DocumentChunkModal));
const GmailConnectModal = dynamic(() => import("@/components/outreach/GmailConnectModal").then(m => m.GmailConnectModal));

async function restoreFetchContext(latest: AskJobResults): Promise<AskJobResults> {
  const chain = [latest];
  const seen = new Set([latest.job.id]);
  let current = latest;
  while (current.fetch_parent_job_id && chain.length < 11 && !seen.has(current.fetch_parent_job_id)) {
    seen.add(current.fetch_parent_job_id);
    try {
      current = await askApi.getJobResults(current.fetch_parent_job_id);
      chain.push(current);
    } catch {
      break;
    }
  }
  if (chain.length === 1) return latest;
  const pages = chain.reverse().flatMap(item => item.fetch_results || []);
  return { ...current, fetch_results: Array.from(new Map(pages.map(page => [page.url, page])).values()) };
}

const CHAT_RESOURCES = ["conversations", "datasets", "providerStatus"] as const;

type WorkspaceResource = "conversations" | "jobs" | "monitors" | "datasets" | "vault" |
  "browserProfiles" | "providerStatus" | "integrationCatalog" | "integrations" | "contracts" |
  "supportEscalations" | "memories" | "documents" | "messages" | "jobResults";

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
  const { isAuthenticated, loading: authLoading, canBuy, user, org } = useAuth();

  const initialMode = (searchParams.get("mode") as AskMode) || "auto";
  const initialDepth = (searchParams.get("depth") as AskDepth) || "standard";
  const initialConv = searchParams.get("conv");
  const handoffRef = useRef<{ shipment: string | null; listings: string | null; biFilters?: Record<string, unknown> }>({
    shipment: searchParams.get("shipment"), listings: searchParams.get("listings") });

  const [mode, setMode] = useState<AskMode>(initialMode);
  const [depth, setDepth] = useState<AskDepth>(initialDepth);
  const [openDrawer, setOpenDrawer] = useState<AskDrawerKind>(null);
  const [activeTab, setActiveTab] = useState<AskResultTab>("events");
  const [policyMode, setPolicyMode] = useState("local_only");
  const [webConsent, setWebConsent] = useState(false);
  const [publicLeadResearch, setPublicLeadResearch] = useState(false);
  const [directoryConsent, setDirectoryConsent] = useState(false);

  const [conversations, setConversations] = useState<AskConversation[]>([]);
  const [conversationsHaveMore, setConversationsHaveMore] = useState(false);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const conversationPageLock = useRef(false);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(initialConv);
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(Boolean(initialConv));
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
  const [selectedMonitorId, setSelectedMonitorId] = useState<string | null>(null);
  const monitorRequestRef = useRef(0);
  const datasetRequestRef = useRef(0);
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
  const [handoffDocumentId, setHandoffDocumentId] = useState(() => searchParams.get("document"));

  const [inspectedCitation, setInspectedCitation] = useState<AskCitation | null>(null);
  const [inspectedChunks, setInspectedChunks] = useState<AskDocumentChunksResponse | null>(null);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [chunksError, setChunksError] = useState<string | null>(null);
  const [gmailOpen, setGmailOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [jobActionPending, setJobActionPending] = useState(false);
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
  const jobActionLock = useRef(false);
  const conversationLoadRef = useRef(0);
  const citationRequestRef = useRef(0);
  const streamVersionRef = useRef(0);
  const workspaceRequestSequence = useRef(0);
  const workspaceRequests = useRef<Partial<Record<WorkspaceResource, number>>>({});
  const loadedResources = useRef(new Set<WorkspaceResource>(CHAT_RESOURCES));
  const workspaceIdentity = useRef<string | null>(null);
  const hasActiveDatasetRef = useRef(false);

  useEffect(() => {
    hasActiveDatasetRef.current = Boolean(activeDataset);
  }, [activeDataset]);

  const refreshWorkspace = useCallback(async function refreshWorkspace(resource?: WorkspaceResource): Promise<void> {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      setResourceErrors({});
      return;
    }

    if (!resource) {
      await Promise.all([...loadedResources.current].map(key => refreshWorkspace(key)));
      return;
    }
    const requestId = ++workspaceRequestSequence.current;
    const requestedResources = [resource];
    for (const key of requestedResources) {
      loadedResources.current.add(key);
      workspaceRequests.current[key] = requestId;
    }
    const isCurrent = (key: WorkspaceResource) => workspaceRequests.current[key] === requestId;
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
          if (key === "conversations" && isCurrent(key)) {
            setConversations(value as AskConversation[]);
            setConversationsHaveMore((value as AskConversation[]).length === 50);
            setLoading(false);
          }
          return { resource: key, value };
        } catch (error) {
          if (key === "conversations" && isCurrent(key)) setLoading(false);
          return { resource: key, error };
        }
      })
    );

    const currentResults = settled.filter(result => isCurrent(result.resource));
    let datasetDetailError: unknown;
    for (const result of currentResults) {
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
              const dataset = await askApi.getDataset(value[0].id);
              if (isCurrent("datasets") && !hasActiveDatasetRef.current) setActiveDataset(dataset);
            } catch (error) {
              if (isCurrent("datasets")) {
                datasetDetailError = error;
              }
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
      const next = { ...prev };
      for (const result of currentResults) {
        if ("error" in result) next[result.resource] = result.error;
        else if (result.resource === "datasets" && datasetDetailError) next.datasets = datasetDetailError;
        else delete next[result.resource];
      }
      return next;
    });
    if (requestedResources.includes("conversations") && isCurrent("conversations")) setLoading(false);
  }, [isAuthenticated, authLoading]);

  const identity = isAuthenticated && user && org ? `${user.id}:${org.id}` : null;
  useEffect(() => {
    if (authLoading) return;
    const previous = workspaceIdentity.current;
    workspaceIdentity.current = identity;
    if (!previous || previous === identity) return;
    workspaceRequests.current = {};
    monitorRequestRef.current += 1;
    datasetRequestRef.current += 1;
    loadedResources.current = new Set(CHAT_RESOURCES);
    conversationLoadRef.current += 1;
    streamVersionRef.current += 1;
    citationRequestRef.current += 1;
    sseStopRef.current?.();
    sseStopRef.current = null;
    queueMicrotask(() => {
      setConversations([]); setMessages([]); setLoadingMessages(false); setJobs([]); setActiveConversationId(null);
      setActiveJob(null); setResults(null); setEvents([]); setDatasets([]); setActiveDataset(null);
      setMonitorRuns([]); setSelectedMonitorId(null); setBrowserSession(null);
      setDocuments([]); setMemories([]); setVaultSecrets([]); setBrowserProfiles([]);
      setCatalog([]); setInstances([]); setContractRuns([]); setEscalationRuns([]); setMonitors([]);
      setProviderStatus(null); setResourceErrors({}); setInspectedCitation(null); setInspectedChunks(null);
      setComposerGoal(""); setComposerKey(key => key + 1); setOpenDrawer(null); setToolsOpen(false);
      setHistoryCursor(null); setError(null); setNotice(null);
    });
  }, [identity, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return refreshWorkspace();
    });
    return () => {
      active = false;
    };
  }, [refreshWorkspace, identity]);

  // Load advanced workspace data only when its existing controls are opened.
  useEffect(() => {
    if (!isAuthenticated || authLoading) return;
    const drawerResources: Record<NonNullable<AskDrawerKind>, WorkspaceResource[]> = {
      history: ["conversations"],
      memory: ["memories", "documents"],
      usage: ["providerStatus", "jobs"],
      settings: ["vault", "browserProfiles", "integrationCatalog", "integrations"],
    };
    const resources = new Set<WorkspaceResource>(openDrawer ? drawerResources[openDrawer] : []);
    if (toolsOpen) {
      for (const key of ["jobs", "monitors", "datasets", "contracts", "supportEscalations", "documents"] as const) {
        resources.add(key);
      }
    }
    if (handoffDocumentId) resources.add("documents");
    let active = true;
    queueMicrotask(() => {
      if (active) for (const key of resources) void refreshWorkspace(key);
    });
    return () => { active = false; };
  }, [isAuthenticated, authLoading, openDrawer, toolsOpen, handoffDocumentId, refreshWorkspace]);

  const ollamaAvailable = Boolean(providerStatus?.ollama?.available);

  useEffect(() => {
    if (!isAuthenticated || authLoading) return;
    let active = true;
    let pending = false;
    let delay = 15000;
    let timer = 0;
    const schedule = () => { window.clearTimeout(timer); if (active) timer = window.setTimeout(checkProvider, delay); };
    const checkProvider = async () => {
      if (pending) return;
      if (document.hidden) { schedule(); return; }
      pending = true;
      try {
        const status = await askApi.getProviderStatus();
        if (active) setProviderStatus(status);
        delay = status.ollama?.available ? 60000 : Math.min(delay * 2, 120000);
      } catch {
        // Keep the last successful status on a transient API error.
        delay = Math.min(delay * 2, 120000);
      } finally {
        pending = false;
        schedule();
      }
    };
    const onVisibility = () => { if (!document.hidden) { window.clearTimeout(timer); void checkProvider(); } };
    schedule();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [isAuthenticated, authLoading, identity]);

  const loadConversationMessages = useCallback(
    async (convId: string) => {
      if (!isAuthenticated) return;
      const sequence = ++conversationLoadRef.current;
      setLoadingMessages(true);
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
          const restored = resultsResult?.status === "fulfilled" ? await restoreFetchContext(resultsResult.value) : null;
          if (sequence !== conversationLoadRef.current) return;
          if (restored) setResults(restored);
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
      } finally {
        if (sequence === conversationLoadRef.current) setLoadingMessages(false);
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
    const requestId = workspaceRequests.current.conversations;
    conversationPageLock.current = true;
    setLoadingConversations(true);
    try {
      const page = await askApi.listConversations("", 50, conversations.length);
      if (requestId !== workspaceRequests.current.conversations) return;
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
    if (handoffRef.current.shipment) params.set("shipment", handoffRef.current.shipment);
    if (handoffRef.current.listings) params.set("listings", handoffRef.current.listings);
    router.replace(`/ask?${params.toString()}`, { scroll: false });
  }, [mode, depth, activeConversationId, router]);

  useEffect(() => {
    return () => {
      if (sseStopRef.current) sseStopRef.current();
    };
  }, []);

  const attachJobStream = useCallback(
    (job: AskJob, convId: string, fetchedFrom?: AskJobResults | null) => {
      if (sseStopRef.current) sseStopRef.current();
      const version = ++streamVersionRef.current;
      setActiveJob(job);
      setResults(fetchedFrom || null);
      setEvents([]);
      setStreamWarning(false);
      setActiveTab(fetchedFrom ? "search_fetch" : "events");

      let stopped = false;
      let lastSeq = 0;
      let eventPending = false;
      let jobCheckPending = false;
      let sawActivity = job.status === "running";
      let nextJobCheckAt = Date.now() + 15000;
      let failures = 0;
      let nextPollAt = 0;
      let eventStop: (() => void) | null = null;
      const eventBatcher = createAskEventBatcher((batch) => {
        if (stopped || version !== streamVersionRef.current) return;
        setStreamWarning(false);
        setEvents(previous => mergeAskEvents(previous, batch));
      });
      const pollTimer = window.setInterval(() => {
        if (stopped || document.hidden || Date.now() < nextPollAt) return;
        if (!eventPending) readEvents();
        if (Date.now() >= nextJobCheckAt) checkJob();
      }, 2500);
      function retryLater() {
        if (stopped) return;
        failures += 1;
        nextPollAt = Date.now() + Math.min(2500 * 2 ** failures, 30000);
        setStreamWarning(true);
      }
      function checkJob() {
        if (stopped || jobCheckPending) return;
        jobCheckPending = true;
        nextJobCheckAt = Date.now() + 15000;
        void askApi.getJob(job.id).then((latest) => {
          if (stopped || version !== streamVersionRef.current) return;
          setActiveJob(latest);
          if (latest.status === "completed") trackResearchCompletionOnce(latest.id);
          if (["completed", "partial", "failed", "cancelled"].includes(latest.status)) finish();
        }).catch(retryLater).finally(() => { jobCheckPending = false; });
      }
      const finish = () => {
        if (stopped) return;
        stopped = true;
        if (version === streamVersionRef.current) setStreamWarning(false);
        window.clearInterval(pollTimer);
        eventStop?.();
        eventBatcher.dispose();
        sseStopRef.current = null;
        void Promise.all([
          askApi.getJobResults(job.id).then(async (res) => {
            if (version !== streamVersionRef.current) return;
            // Fetch is a follow-up action. Keep the original research visible
            // while adding the newly retrieved page to its source results.
            if (fetchedFrom) {
              const pages = [...(fetchedFrom.fetch_results || []), ...(res.fetch_results || [])];
              setResults({ ...fetchedFrom, fetch_results: Array.from(new Map(pages.map(page => [page.url, page])).values()) });
            } else {
              const restored = await restoreFetchContext(res);
              if (version === streamVersionRef.current) setResults(restored);
            }
          }).catch((err) => {
            setResourceErrors((prev) => ({ ...prev, jobResults: err }));
          }),
          loadConversationMessages(convId),
          refreshWorkspace(),
        ]);
      };
      function readEvents() {
        if (eventPending || stopped) return;
        eventPending = true;
        let failed = false;
        eventStop = subscribeJobEvents(
        job.id,
        lastSeq,
        (ev) => {
          if (stopped) return;
          lastSeq = Math.max(lastSeq, ev.seq);
          eventBatcher.push(ev);
          if (!sawActivity) {
            sawActivity = true;
            checkJob();
          }
          if (
            ev.event_type === "completed" ||
            ev.event_type === "failed" ||
            ev.event_type === "cancelled"
          ) {
            // A retried job retains events from earlier attempts. Check the
            // current persisted status before treating a replay as terminal.
            nextJobCheckAt = Date.now();
            checkJob();
          }
        },
        () => {
          failed = true;
          if (version === streamVersionRef.current) retryLater();
        },
        () => {
          eventPending = false;
          if (!failed && !stopped) {
            failures = 0;
            nextPollAt = 0;
            setStreamWarning(false);
          }
        }
        );
      }
      readEvents();
      sseStopRef.current = () => {
        stopped = true;
        window.clearInterval(pollTimer);
        eventStop?.();
        eventBatcher.dispose();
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

  const handleComposerSubmit = async (payload: ComposerSubmitPayload, publicLeadsOnly = false, publicFetchOnly = false) => {
    if (submitLockRef.current) return false;
    if (!publicLeadsOnly && publicLeadResearch && !publicFetchOnly && !payload.attachments.length
      && /\b(?:find|search|discover|list|show)\b/i.test(payload.goal)
      && /\b(?:buyers?|suppliers?|importers?|exporters?|companies|leads?)\b/i.test(payload.goal)
      && !/\b(?:compare|shortlist|my|previous|first|more)\b/i.test(payload.goal)) {
      publicLeadsOnly = true;
      payload = { ...payload, mode: "research", depth: "deep",
        budget: { max_seconds: 900, max_cost_usd: 0, max_urls: 600, max_time_seconds: 900, max_fetch_urls: 600 } };
    }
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

      const routing = payload.extraParams.routing as { profile?: string } | undefined;
      const effectivePolicy = publicLeadsOnly || publicFetchOnly ? "auto_local_first" : webConsent && policyMode === "auto_local_first" && routing?.profile !== "local_only"
        && payload.extraParams.policy_mode === "local_only"
        ? "auto_local_first" : (payload.extraParams.policy_mode || policyMode);
      const res = await askApi.sendMessage(convId, {
        content: payload.goal,
        mode: payload.mode,
        depth: payload.depth,
        filters: payload.filters,
        attachments: payload.attachments,
        max_records: payload.maxRecords,
        budget: { ...payload.budget, policy_mode: effectivePolicy },
        output_schema: payload.outputSchema,
        vault_secret_refs: payload.vaultSecretRefs,
        browser_profile_id: payload.browserProfileId,
        agent_template: payload.agentTemplate || null,
        reasoning_effort: payload.reasoningEffort,
        extra_params: { ...payload.extraParams, policy_mode: effectivePolicy, public_leads_only: publicLeadsOnly, public_fetch_only: publicFetchOnly, ...(publicFetchOnly && activeJob ? { fetch_parent_job_id: activeJob.id } : {}), web_consent: publicLeadsOnly || publicFetchOnly || (webConsent && effectivePolicy !== "local_only"), directory_search_consent: !publicLeadsOnly && !publicFetchOnly && directoryConsent && webConsent && effectivePolicy !== "local_only", response_language: locale,
          ...(handoffRef.current.shipment ? { trade_shipment_id: handoffRef.current.shipment } : {}),
          ...(handoffRef.current.biFilters ? { bi_filters: handoffRef.current.biFilters } : {}),
          ...(handoffRef.current.listings ? { listing_ids: handoffRef.current.listings.split(",").slice(0, 4) } : {}) },
      });

      threadScroll.current = { kind: "bottom" };
      setMessages((prev) => prev.some((message) => message.id === res.message.id) ? prev : [...prev, res.message]);
      attachJobStream(res.job, convId, publicFetchOnly ? results : null);
      return true;
    } catch (err) {
      setError(err);
      return false;
    } finally {
      submitLockRef.current = false;
      setSubmitting(false);
    }
  };

  const handleJobAction = async (action: "cancel" | "retry", jobId: string) => {
    if (jobActionLock.current) return;
    jobActionLock.current = true;
    setJobActionPending(true);
    const version = streamVersionRef.current;
    try {
      const job = action === "cancel" ? await askApi.cancelJob(jobId) : await askApi.retryJob(jobId);
      if (version !== streamVersionRef.current) return;
      if (action === "retry" && activeConversationId) attachJobStream(job, activeConversationId);
      else { setActiveJob(job); setNotice("Job cancellation requested."); }
    } catch (err) {
      if (version === streamVersionRef.current) setError(err);
    } finally {
      jobActionLock.current = false;
      setJobActionPending(false);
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
  const [composerGoal, setComposerGoal] = useState(() => (searchParams.get("question") || "").slice(0, 4000));
  useEffect(() => {
    if (!searchParams.get("bi") || !isAuthenticated || !user || !org) return;
    try {
      const raw = sessionStorage.getItem("agroverse:bi-question");
      sessionStorage.removeItem("agroverse:bi-question");
      if (!raw) return;
      const handoff = JSON.parse(raw) as { user: string; org: string; prompt: string; filters?: Record<string, unknown> };
      if (handoff.user === user.id && handoff.org === org.id && typeof handoff.prompt === "string") {
        handoffRef.current.biFilters = handoff.filters;
        void Promise.resolve().then(() => setComposerGoal(handoff.prompt.slice(0, 4000)));
      }
    } catch { /* Ignore invalid or unavailable session storage. */ }
  }, [searchParams, isAuthenticated, user, org]);

  const selectConversation = (id: string | null) => {
    if (submitLockRef.current) return;
    setHandoffDocumentId(null);
    handoffRef.current = { shipment: null, listings: null };
    streamVersionRef.current += 1;
    conversationLoadRef.current += 1;
    sseStopRef.current?.();
    sseStopRef.current = null;
    setActiveConversationId(id);
    setMessages([]);
    setLoadingMessages(Boolean(id));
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

  const downloadReport = useCallback((id: string) => {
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
  }, []);

  const handleInspectDocument = useCallback(async (citation: AskCitation) => {
    const request = ++citationRequestRef.current;
    setInspectedCitation(citation);
    setInspectedChunks(null);
    setChunksError(null);
    setChunksLoading(false);
    if (!citation.document_id) return;
    setChunksLoading(true);
    try {
      const data = await askApi.getDocumentChunks(citation.document_id, {
        page_number: citation.page_number ?? undefined,
        chunk_index: citation.chunk_index ?? undefined,
      });
      if (request === citationRequestRef.current) setInspectedChunks(data);
    } catch (err) {
      if (request === citationRequestRef.current) setChunksError(err instanceof Error ? err.message : "Could not load document chunks.");
    } finally {
      if (request === citationRequestRef.current) setChunksLoading(false);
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
    <div className={`ask-workspace ${styles.workspace}`}>
      <header className="ask-workspace-header">
        <div className="ask-workspace-title">
          <button type="button" className="ask-sidebar-desktop-toggle" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!sidebarCollapsed} onClick={() => setSidebarCollapsed((value) => !value)}><PanelLeft size={20} /></button>
          <button type="button" className="ask-sidebar-mobile-toggle" aria-label="Open conversation sidebar"
            aria-expanded={mobileSidebarOpen} onClick={() => setMobileSidebarOpen(true)}><PanelLeft size={20} /></button>
          <div><h1>ASK AI</h1><p>Agricultural research workspace</p>
            {providerStatus && <span className={`ask-provider-status ${ollamaAvailable ? "is-connected" : ""}`} role="status">
              <span aria-hidden="true" />{ollamaAvailable ? "Ollama connected" : "Ollama offline"}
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
        if (resource === "conversations" || resource === "datasets" ||
            (!toolsOpen && !openDrawer && !["messages", "jobResults"].includes(resource))) return null;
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
        webConsent={webConsent}
        setWebConsent={setWebConsent}
        directoryConsent={directoryConsent}
        setDirectoryConsent={setDirectoryConsent}
        onOpenGmailConnect={() => setGmailOpen(true)}
        onRefreshAll={() => void refreshWorkspace()}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />}

      {loading ? <LoadingSkeleton rows={3} label="Loading ASK workspace" /> : (
        <div className={`ask-workspace-shell ${sidebarCollapsed ? "is-sidebar-collapsed" : ""}`}>
          <AskSidebar conversations={conversations} datasets={datasets} activeId={activeConversationId}
            mobileOpen={mobileSidebarOpen} collapsed={sidebarCollapsed} onClose={closeMobileSidebar}
            historyError={Boolean(resourceErrors.conversations)} datasetsError={Boolean(resourceErrors.datasets)}
            onRetryHistory={() => retryResource("conversations")} onRetryDatasets={() => retryResource("datasets")}
            hasMore={conversationsHaveMore} loadingMore={loadingConversations} onLoadMore={() => void loadMoreConversations()}
            onRename={async (id, title) => {
              const updated = await askApi.renameConversation(id, title);
              setConversations(previous => previous.map(item => item.id === id ? updated : item));
            }}
            onDelete={async (id) => {
              await askApi.deleteConversation(id);
              setConversations(previous => previous.filter(item => item.id !== id));
              if (activeConversationId === id) selectConversation(null);
            }}
            onNew={() => selectConversation(null)} onSelect={selectConversation} onDataset={selectSavedDataset} />
          <div className={`ask-chat-column ${!activeConversationId && messages.length === 0 ? "is-new-chat" : ""}`}>
            <section ref={threadRef} className="ask-thread" aria-label="Conversation" aria-live="polite" tabIndex={0}>
              {historyCursor && <button type="button" className="btn-secondary" disabled={loadingOlder}
                onClick={() => void loadOlderMessages()}>{loadingOlder ? "Loading earlier messages…" : "Load earlier messages"}</button>}
              {loadingMessages && messages.length === 0 ? (
                <p role="status" className="ask-sidebar-empty">Loading conversation…</p>
              ) : activeConversationId && messages.length === 0 ? (
                <p role="status" className="ask-sidebar-empty">{resourceErrors.messages ? "Conversation could not be loaded." : "This conversation has no messages yet."}</p>
              ) : messages.length === 0 ? (
                <div className="ask-thread-empty">
                  <div className="ask-empty-icon"><Sparkles size={24} aria-hidden="true" /></div>
                  <h2>How can I help with trade?</h2>
                  <p>Research markets, compare suppliers and prepare sourcing requests with AGROVERSE ASK.</p>
                </div>
              ) : messages.map((message) => (
                <AskMessageContent key={message.id} message={message}
                  onInspect={handleInspectDocument} onDownload={downloadReport} />
              ))}
            </section>
            {results?.job.id === activeJob?.id && !!results?.public_price_rows?.length &&
              <AskPriceComparison key={results.job.id} rows={results.public_price_rows} canDraft={canBuy} />}
            {activeJob && <AskJobProgress job={activeJob} events={events} />}
            {streamWarning && <p role="status" className="ask-upload-error">The connection was interrupted. ASK will keep checking the saved job status.</p>}
            <div className="ask-composer-dock">
              {/\b(?:prices?|pricing|rates?)\b/i.test(composerGoal) &&
                /\b(?:suppliers?|exporters?|wholesale|FOB)\b/i.test(composerGoal) &&
                !/\b(?:my|shortlist|shortlisted|compare)\b/i.test(composerGoal) &&
                <button type="button" className="btn-secondary mb-2" disabled={submitting || jobActionPending}
                  onClick={async () => {
                    const ok = await handleComposerSubmit({
                      goal: composerGoal, mode: "research", depth: "deep", agentTemplate: "", reasoningEffort: "low",
                      filters: {}, maxRecords: 20, budget: { max_seconds: 180, max_cost_usd: 0, max_urls: 24,
                        max_time_seconds: 180, max_fetch_urls: 24 }, outputSchema: null, vaultSecretRefs: [],
                      browserProfileId: null, attachments: [], extraParams: {},
                    }, true);
                    if (ok) setComposerGoal("");
                  }}>Check public supplier prices · no paid AI</button>}
              <label className="mb-2 flex items-start gap-2 text-xs text-muted">
                <input type="checkbox" checked={publicLeadResearch} onChange={e => setPublicLeadResearch(e.target.checked)} />
                Research public company leads automatically for this session · no paid AI providers
              </label>
              {canBuy && messages.some(m => m.role === "user") && <button type="button" className="btn-secondary mb-2" onClick={() => {
                const question = [...messages].reverse().find(m => m.role === "user")?.content || "";
                if (saveAskRfqQuestion(question)) router.push("/rfqs?compose=1&from_ask=1");
                else setNotice("Unable to transfer this question. Open an RFQ and enter the details manually.");
              }}>Draft RFQ from latest question</button>}
              <AskComposer key={composerKey} mode={mode} setMode={setMode} depth={depth} setDepth={setDepth}
                activeJob={activeJob} submitting={submitting} jobActionPending={jobActionPending} goal={composerGoal} setGoal={setComposerGoal}
                initialDocument={documents.find(d => d.id === handoffDocumentId)}
                vaultSecrets={vaultSecrets} browserProfiles={browserProfiles}
                installedModels={providerStatus?.ollama?.installed_models || providerStatus?.ollama?.models || []}
                onSubmit={async payload => { const ok = await handleComposerSubmit(payload);
                  if (ok) setHandoffDocumentId(null); return ok; }} onUploadAttachment={(file) => askApi.uploadDocument(file)}
                onCancel={(jobId) => void handleJobAction("cancel", jobId)}
                onRetry={(jobId) => void handleJobAction("retry", jobId)}
                onQuickAction={(kind, params) => void handleQuickAction(kind, params)} />
            </div>
            {!activeConversationId && messages.length === 0 && <div className="ask-prompt-suggestions" aria-label="Suggested questions">
              {SUGGESTED_PROMPTS.map((prompt) => <button type="button" key={prompt} onClick={() => {
                setComposerGoal(label(prompt));
                document.getElementById("ask-goal")?.focus();
              }}><Sparkles size={16} aria-hidden="true" />{label(prompt)}</button>)}
            </div>}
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
            selectedMonitorId={selectedMonitorId}
            onSelectMonitorRuns={(ruleId) => {
              const request = ++monitorRequestRef.current;
              setSelectedMonitorId(ruleId);
              setMonitorRuns([]);
              void askApi.listMonitorRuns(ruleId).then(runs => {
                if (request === monitorRequestRef.current) setMonitorRuns(runs);
              }).catch(setError);
            }}
            datasets={datasets}
            activeDataset={activeDataset}
            onSelectDataset={(dsId) => {
              const request = ++datasetRequestRef.current;
              void askApi.getDataset(dsId).then(dataset => {
                if (request === datasetRequestRef.current) setActiveDataset(dataset);
              }).catch(setError);
            }}
            onSearchPublicLeads={/\b(?:buyers?|suppliers?|importers?|exporters?|companies|leads?)\b/i.test(
              [...messages].reverse().find(message => message.role === "user")?.content || ""
            ) ? () => {
              const goal = [...messages].reverse().find(message => message.role === "user")?.content;
              if (!goal || submitting) return;
              const requested = goal.match(/\b(?:top|shortlist|find|get|max|research|discover|identify|provide|list)\s+(?:me\s+)?(\d{1,2})\b/i)
                || goal.match(/\b(\d{1,2})\s+(?:buyers?|customers?|suppliers?|companies|leads?|records?|results?|contacts?)\b/i);
              const target = requested ? Math.min(50, Math.max(1, Number(requested[1]))) : 10;
              void handleComposerSubmit({
                goal, mode: "research", depth: "deep", agentTemplate: "", reasoningEffort: "low",
                filters: {}, maxRecords: target, budget: { max_seconds: 900, max_cost_usd: 0, max_urls: 600,
                  max_time_seconds: 900, max_fetch_urls: 600 },
                outputSchema: null, vaultSecretRefs: [], browserProfileId: null, attachments: [], extraParams: {},
              }, true);
            } : undefined}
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
              }, false, true);
            }}
            onQuickAction={(kind, params) => void handleQuickAction(kind, params)}
            submitting={submitting}
            onRefreshMonitors={() => void refreshWorkspace("monitors")}
            onRefreshDatasets={() => {
              void refreshWorkspace("datasets");
              if (activeDataset) {
                const request = ++datasetRequestRef.current;
                void askApi.getDataset(activeDataset.id).then(dataset => {
                  if (request === datasetRequestRef.current) setActiveDataset(dataset);
                }).catch(setError);
              }
            }}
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
          citationRequestRef.current += 1;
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
