"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { History, Cpu, Settings, Sparkles } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { askApi, subscribeJobEvents } from "@/lib/ask-api";
import type {
  AskAgentEvent,
  AskConversation,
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
  MonitorRule,
  MonitorRun,
  ProviderStatusResponse,
  VaultSecretMeta,
} from "@/lib/ask-types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { AskComposer, type ComposerSubmitPayload } from "@/components/ask/AskComposer";
import { AskResultsPane, type AskResultTab } from "@/components/ask/AskResultsPane";
import { AskDrawers, type AskDrawerKind } from "@/components/ask/AskDrawers";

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
  messages: "Conversation messages",
  jobResults: "Job results",
};

function AskWorkspaceInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { isAuthenticated, loading: authLoading } = useAuth();

  const initialMode = (searchParams.get("mode") as AskMode) || "auto";
  const initialDepth = (searchParams.get("depth") as AskDepth) || "standard";
  const initialConv = searchParams.get("conv");

  const [mode, setMode] = useState<AskMode>(initialMode);
  const [depth, setDepth] = useState<AskDepth>(initialDepth);
  const [openDrawer, setOpenDrawer] = useState<AskDrawerKind>(null);
  const [activeTab, setActiveTab] = useState<AskResultTab>("events");
  const [policyMode, setPolicyMode] = useState("local_only");

  const [conversations, setConversations] = useState<AskConversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(initialConv);
  const [messages, setMessages] = useState<AskMessage[]>([]);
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

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [resourceErrors, setResourceErrors] = useState<Partial<Record<WorkspaceResource, unknown>>>({});
  const [notice, setNotice] = useState<string | null>(null);

  const sseStopRef = useRef<(() => void) | null>(null);
  const workspaceRequestSequence = useRef(0);

  const refreshWorkspace = useCallback(async (resource?: WorkspaceResource) => {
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
            case "conversations": value = await askApi.listConversations(); break;
            case "jobs": value = await askApi.listJobs(); break;
            case "monitors": value = await askApi.listMonitors(); break;
            case "datasets": value = await askApi.listDatasets(); break;
            case "vault": value = await askApi.listVault(); break;
            case "browserProfiles": value = await askApi.listBrowserProfiles(); break;
            case "providerStatus": value = await askApi.getProviderStatus(); break;
            case "integrationCatalog": value = await askApi.listIntegrationCatalog(); break;
            case "integrations": value = await askApi.listIntegrations(); break;
            default: return { resource: key, error: new Error("Unsupported workspace resource") };
          }
          return { resource: key, value };
        } catch (error) {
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
          if (!activeConversationId && value.length > 0) {
            setActiveConversationId(value[0].id);
          }
          break;
        }
        case "jobs": setJobs(result.value as AskJob[]); break;
        case "monitors": setMonitors(result.value as MonitorRule[]); break;
        case "datasets": {
          const value = result.value as DatasetDefinition[];
          setDatasets(value);
          if (!activeDataset && value.length > 0) {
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
  }, [isAuthenticated, activeConversationId, activeDataset]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return refreshWorkspace();
    });
    return () => {
      active = false;
    };
  }, [refreshWorkspace]);

  const loadConversationMessages = useCallback(
    async (convId: string) => {
      if (!isAuthenticated) return;
      try {
        const msgs = await askApi.listMessages(convId);
        setMessages(msgs);
        setResourceErrors((prev) => {
          const next = { ...prev };
          delete next.messages;
          delete next.jobResults;
          return next;
        });
        const latestJobMsg = [...msgs].reverse().find((m) => m.job_id);
        if (latestJobMsg?.job_id) {
          const [jobResult, resultsResult] = await Promise.allSettled([
            askApi.getJob(latestJobMsg.job_id),
            askApi.getJobResults(latestJobMsg.job_id),
          ]);
          if (jobResult.status === "fulfilled") setActiveJob(jobResult.value);
          if (resultsResult.status === "fulfilled") setResults(resultsResult.value);
          setResourceErrors((prev) => {
            const next = { ...prev };
            if (jobResult.status === "rejected") next.jobs = jobResult.reason;
            else delete next.jobs;
            if (resultsResult.status === "rejected") next.jobResults = resultsResult.reason;
            else delete next.jobResults;
            return next;
          });
        }
      } catch (err) {
        setResourceErrors((prev) => ({ ...prev, messages: err }));
      }
    },
    [isAuthenticated]
  );

  useEffect(() => {
    if (!activeConversationId || !isAuthenticated) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadConversationMessages(activeConversationId);
    });
    return () => {
      active = false;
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
      setActiveJob(job);
      setEvents([]);
      setActiveTab("events");

      let stopped = false;
      let eventStop: (() => void) | null = null;
      const pollTimer = window.setInterval(() => {
        void askApi.getJob(job.id).then((latest) => {
          if (stopped) return;
          setActiveJob(latest);
          if (["completed", "partial", "failed", "cancelled"].includes(latest.status)) finish();
        }).catch(() => undefined);
      }, 5000);
      const finish = () => {
        if (stopped) return;
        stopped = true;
        window.clearInterval(pollTimer);
        eventStop?.();
        void Promise.all([
          askApi.getJob(job.id).then(setActiveJob).catch(() => undefined),
          askApi.getJobResults(job.id).then((res) => {
            setResults(res);
            if (res.search_results?.length && !res.discovered_companies?.length) {
              setActiveTab("search_fetch");
            } else if (res.discovered_companies?.length) {
              setActiveTab("leads");
            }
          }).catch(() => undefined),
          loadConversationMessages(convId),
          refreshWorkspace(),
        ]);
      };
      eventStop = subscribeJobEvents(
        job.id,
        0,
        (ev) => {
          setEvents((prev) =>
            prev.some((p) => p.seq === ev.seq) ? prev : [...prev, ev]
          );
          if (
            ev.event_type === "completed" ||
            ev.event_type === "failed" ||
            ev.event_type === "cancelled"
          ) {
            finish();
          }
        },
        () => {
          // TinyFish runs last minutes; continue checking persisted state after
          // the one-shot event stream closes (including on Cloudflare Workers).
        }
      );
      sseStopRef.current = () => {
        stopped = true;
        window.clearInterval(pollTimer);
        eventStop?.();
      };
    },
    [loadConversationMessages, refreshWorkspace]
  );

  const handleComposerSubmit = async (payload: ComposerSubmitPayload) => {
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
        extra_params: payload.extraParams,
      });

      setMessages((prev) => [...prev, res.message]);
      attachJobStream(res.job, convId);
    } catch (err) {
      setError(err);
    } finally {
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

  const handleNewConversation = async () => {
    try {
      const conv = await askApi.createConversation({
        title: `Research ${new Date().toLocaleTimeString()}`,
        default_mode: mode,
        default_depth: depth,
      });
      setConversations((prev) => [conv, ...prev]);
      setActiveConversationId(conv.id);
      setMessages([]);
      setResults(null);
      setEvents([]);
      setOpenDrawer(null);
    } catch (err) {
      setError(err);
    }
  };

  if (authLoading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Sparkles className="mx-auto h-10 w-10 text-[#254b35]" aria-hidden="true" />
          <h1 className="mt-3 text-2xl font-bold text-[#20291f]">
            ASK — by Aman Shandilya
          </h1>
          <p className="mt-2 text-sm text-[#4b5548]">
            Sign in with your AGROVERSE AI buyer, supplier, or admin account to run local-first agricultural research, source fetching, browser previews, monitors, and evidence-backed datasets.
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <Link href="/auth/login" className="btn-primary px-4 py-2 text-xs">
              Sign In
            </Link>
            <Link href="/auth/register" className="btn-secondary px-4 py-2 text-xs">
              Join Free
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      {/* Workspace Header */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-[#20291f] sm:text-3xl">
            ASK — by Aman Shandilya
          </h1>
          <p className="mt-0.5 text-xs text-[#4b5548]">
            Local-first agricultural trade research workspace · Zero external keys required · Evidence-backed & tenant-isolated
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setOpenDrawer((d) => (d === "history" ? null : "history"))}
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <History className="h-3.5 w-3.5" /> History ({conversations.length})
          </button>
          <button
            type="button"
            onClick={() => setOpenDrawer((d) => (d === "usage" ? null : "usage"))}
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <Cpu className="h-3.5 w-3.5 text-[#254b35]" /> Usage & Providers
          </button>
          <button
            type="button"
            onClick={() => setOpenDrawer((d) => (d === "settings" ? null : "settings"))}
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <Settings className="h-3.5 w-3.5" /> Settings & Integrations
          </button>
        </div>
      </div>

      {notice && (
        <div className="mb-4 rounded-lg border border-[#b7cbb3] bg-[#dce9d8] px-4 py-2 text-xs font-medium text-[#254b35]">
          {notice}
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
            <p className="mt-1 px-1 text-[11px] text-[#76551c]">
              {WORKSPACE_RESOURCE_LABELS[resource]} could not be loaded. Existing data is preserved; retry when ready.
            </p>
          </div>
        );
      })}
      {providerStatus && (
        <div
          role="status"
          className={`mb-4 rounded-lg border px-4 py-2 text-xs font-medium ${
            providerStatus.ollama?.available
              ? "border-[#b7cbb3] bg-[#dce9d8] text-[#254b35]"
              : "border-[#e4c98d] bg-[#fff7df] text-[#76551c]"
          }`}
        >
          {providerStatus.ollama?.available
            ? `Fast deterministic mode is ready. Ollama ${providerStatus.ollama?.active_model || "local model"} is available for explicit AI runs.`
            : "AI unavailable — using the fast deterministic fallback. Results remain evidence-backed; natural-language synthesis is skipped until Ollama is available."}
        </div>
      )}

      <AskDrawers
        openDrawer={openDrawer}
        onClose={() => setOpenDrawer(null)}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={(id) => {
          setActiveConversationId(id);
          setOpenDrawer(null);
        }}
        onDeleteConversation={(id) => {
          void askApi
            .deleteConversation(id)
            .then(() => {
              setConversations((prev) => prev.filter((c) => c.id !== id));
              if (activeConversationId === id) {
                setActiveConversationId(null);
                setMessages([]);
              }
            })
            .catch(setError);
        }}
        onNewConversation={() => void handleNewConversation()}
        jobs={jobs}
        providerStatus={providerStatus}
        vaultSecrets={vaultSecrets}
        browserProfiles={browserProfiles}
        catalog={catalog}
        instances={instances}
        policyMode={policyMode}
        setPolicyMode={setPolicyMode}
        onRefreshAll={() => void refreshWorkspace()}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />

      {loading ? (
        <LoadingSkeleton rows={3} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1.05fr_1fr]">
          {/* Left Column: Conversation Thread + Composer */}
          <div className="space-y-4">
            <section aria-label="ASK conversation messages" className="panel space-y-3 p-4 sm:p-5">
              <div className="flex items-center justify-between border-b border-[#dedfd4] pb-2">
                <h2 className="text-sm font-semibold text-[#20291f]">
                  Conversation Context
                </h2>
                <button
                  type="button"
                  onClick={() => void handleNewConversation()}
                  className="text-xs font-semibold text-[#254b35] hover:underline"
                >
                  + New Chat
                </button>
              </div>

              {messages.length === 0 ? (
                <p className="py-4 text-xs text-[#4b5548]">
                  Start a conversation in English, Hindi, or Hinglish. Follow-up prompts stay in the same thread even when switching between Auto, Search, Fetch, Browser, Monitor, Research, and Datasets.
                </p>
              ) : (
                <div className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
                  {messages.map((m) => (
                    <div
                      key={m.id}
                      className={`rounded-lg border p-3 text-xs ${
                        m.role === "user"
                          ? "ml-6 border-[#b7cbb3] bg-[#dce9d8] text-[#20291f]"
                          : "mr-6 border-[#dedfd4] bg-[#f7f6f1] text-[#20291f]"
                      }`}
                    >
                      <p className="mb-1 font-semibold uppercase text-[#4b5548]">{m.role}</p>
                      <p className="whitespace-pre-wrap leading-relaxed">{m.content}</p>
                      {m.citations_json && m.citations_json.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1.5 border-t border-[#dedfd4] pt-2">
                          {m.citations_json.map((cit, i) => (
                            cit.source_type === "uploaded_document" ? (
                              <span
                                key={i}
                                title={cit.excerpt}
                                className="rounded bg-[#fffefa] px-2 py-0.5 text-[10px] text-[#254b35]"
                              >
                                {cit.title || "Uploaded document"} · {cit.location || (cit.page_number ? `Page ${cit.page_number}` : "source location unavailable")}
                              </span>
                            ) : (
                              <a
                                key={i}
                                href={cit.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="rounded bg-[#fffefa] px-2 py-0.5 text-[10px] text-[#254b35] underline"
                              >
                                {cit.title || cit.url || `Source ${i + 1}`}
                              </a>
                            )
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <AskComposer
              mode={mode}
              setMode={setMode}
              depth={depth}
              setDepth={setDepth}
              activeJob={activeJob}
              submitting={submitting}
              vaultSecrets={vaultSecrets}
              browserProfiles={browserProfiles}
              installedModels={
                providerStatus?.ollama?.installed_models ||
                providerStatus?.ollama?.models ||
                []
              }
              onSubmit={(p) => void handleComposerSubmit(p)}
              onUploadAttachment={(file) => askApi.uploadDocument(file)}
              onCancel={(jobId) =>
                void askApi
                  .cancelJob(jobId)
                  .then((j) => {
                    setActiveJob(j);
                    setNotice("Job cancellation requested.");
                  })
                  .catch(setError)
              }
              onRetry={(jobId) =>
                void askApi
                  .retryJob(jobId)
                  .then((j) => {
                    if (activeConversationId) attachJobStream(j, activeConversationId);
                  })
                  .catch(setError)
              }
              onQuickAction={(k, p) => void handleQuickAction(k, p)}
            />
          </div>

          {/* Right Column: Live Results / Tools / Monitors / Datasets / Leads */}
          <AskResultsPane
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
            onNotice={(m) => setNotice(m)}
            onError={(e) => setError(e)}
          />
        </div>
      )}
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
