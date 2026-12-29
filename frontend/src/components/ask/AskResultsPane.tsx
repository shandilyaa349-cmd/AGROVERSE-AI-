"use client";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";
import { trackEvent } from "@/lib/analytics";

import React, { useEffect, useId, useState } from "react";
import {
  Activity,
  Search,
  Globe,
  Bell,
  Table2,
  Building2,
  CalendarClock,
  Download,
  CheckCircle2,
  Pause,
  Play,
  Trash2,
  AlertTriangle,
  ExternalLink,
  FileText,
  Mail,
  MessageSquareWarning,
} from "lucide-react";
import { ApiClientError, apiFetch, getStoredTokens } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import Link from "next/link";
import { safeExternalUrl } from "@/components/CompanyCard";
import { privateScreenshotUrl, publicSourceUrl } from "@/lib/ask-source-url";
import { nextAskTabIndex } from "@/lib/ask-tab-navigation";
import { BusinessContact, BuyingRequirementCard, DraftInquiryButton } from "@/components/finder/PublicSourcingResearch";
import { API_ORIGIN, ASK_API_BASE, askApi, googleMapsSearchUrl, publishedBusinessContacts as publishedContacts } from "@/lib/ask-api";
import {
  ContractTrackerView,
  DeepResearchAuditPanel,
  SourceAuthorityBadge,
  SupportEscalationView,
  inferAuthorityTier,
} from "./AskAgentInsights";
import type {
  AskAgentEvent,
  AskCitation,
  AskJob,
  AskJobResults,
  BrowserSession,
  ContractTrackerRunSummary,
  DatasetDefinition,
  MonitorRule,
  MonitorRun,
  SupportEscalationRunSummary,
} from "@/lib/ask-types";

export type AskResultTab =
  | "events"
  | "search_fetch"
  | "contracts"
  | "escalations"
  | "browser"
  | "monitors"
  | "datasets"
  | "leads";

function citationHref(raw?: string): string | undefined {
  if (!raw || Array.from(raw).some((char) => char.charCodeAt(0) <= 32 || char.charCodeAt(0) === 127)) return undefined;
  if (/^\/(?!\/)[^\\]*$/.test(raw)) return raw;
  if (!/^https?:\/\//i.test(raw)) return undefined;
  return publicSourceUrl(raw) || undefined;
}

function CitationSources({ citations }: { citations: AskCitation[] }) {
  if (!citations.length) return null;
  return (
    <div className="mt-3 border-t border-line pt-3">
      <h4 className="text-xs font-semibold text-ink">Source citations ({citations.length})</h4>
      <ul className="mt-2 space-y-2">
        {citations.map((cit, index) => {
          const href = citationHref(cit.url);
          return <li key={index} className="rounded border border-line bg-canvas p-2 text-[11px] text-muted">
            <div className="font-semibold text-ink">
              {cit.citation_numbers?.length ? `[${cit.citation_numbers.join(", ")}] ` : ""}
              {href ? <a href={href} className="break-all text-brand underline" target={href.startsWith("/") ? undefined : "_blank"} rel="noopener noreferrer">{cit.title || cit.url}</a> : cit.title || "Source URL unavailable"}
            </div>
            {cit.url && <p className="break-all">{cit.url}</p>}
            {[cit.source_type, cit.published_at && `Published ${cit.published_at}`, cit.retrieved_at && `Retrieved ${cit.retrieved_at}`].filter(Boolean).join(" · ")}
            {cit.excerpt && <p className="mt-1 whitespace-pre-wrap">{cit.excerpt}</p>}
          </li>;
        })}
      </ul>
    </div>
  );
}

export function AskResultsPane({
  activeTab,
  setActiveTab,
  activeJob,
  events,
  results,
  browserSession,
  setBrowserSession,
  monitors,
  monitorRuns,
  selectedMonitorId,
  onSelectMonitorRuns,
  datasets,
  activeDataset,
  onSelectDataset,
  onFetchUrlFromSearch,
  onSearchPublicLeads,
  onRefreshMonitors,
  onRefreshDatasets,
  onQuickAction,
  submitting = false,
  contractRuns = [],
  escalationRuns = [],
  onInspectDocument = () => undefined,
  onConfirmContractAsana = async () => undefined,
  onConfirmSupportSlack = async () => undefined,
  onUpdateEscalationStatus = async () => undefined,
  onNotice,
  onError,
}: {
  activeTab: AskResultTab;
  setActiveTab: (t: AskResultTab) => void;
  activeJob: AskJob | null;
  events: AskAgentEvent[];
  results: AskJobResults | null;
  browserSession: BrowserSession | null;
  setBrowserSession: (s: BrowserSession | null) => void;
  monitors: MonitorRule[];
  monitorRuns: MonitorRun[];
  selectedMonitorId: string | null;
  onSelectMonitorRuns: (ruleId: string) => void;
  datasets: DatasetDefinition[];
  activeDataset: DatasetDefinition | null;
  onSelectDataset: (datasetId: string) => void;
  onFetchUrlFromSearch: (url: string) => void;
  onSearchPublicLeads?: () => void;
  onRefreshMonitors: () => void;
  onRefreshDatasets: () => void;
  onQuickAction: (kind: "start_browser" | "create_monitor" | "create_dataset", params: Record<string, unknown>) => void;
  submitting?: boolean;
  contractRuns?: ContractTrackerRunSummary[];
  escalationRuns?: SupportEscalationRunSummary[];
  onInspectDocument?: (citation: AskCitation) => void;
  onConfirmContractAsana?: (jobId: string) => Promise<void>;
  onConfirmSupportSlack?: (jobId: string) => Promise<void>;
  onUpdateEscalationStatus?: (jobId: string, status: "pending_review" | "handed_off" | "resolved") => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  const { role } = useAuth();
  const tabGroupId = useId();
  const [reviewRow, setReviewRow] = useState<string | null>(null);
  const [reviewNote, setReviewNote] = useState("");
  const [reviewPending, setReviewPending] = useState(false);
  const [browserActionUrl, setBrowserActionUrl] = useState("");
  const [monitorName, setMonitorName] = useState("");
  const [monitorTarget, setMonitorTarget] = useState("");
  const [monitorType, setMonitorType] = useState<"topic" | "url">("topic");
  const [datasetName, setDatasetName] = useState("");
  const [datasetPrompt, setDatasetPrompt] = useState("");
  const [savingCompany, setSavingCompany] = useState<string | null>(null);
  const [browserSelector, setBrowserSelector] = useState("");
  const [browserScreenshotSrc, setBrowserScreenshotSrc] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    const controller = new AbortController();

    const loadScreenshot = async () => {
      if (!browserSession?.screenshot_url) {
        setBrowserScreenshotSrc(null);
        return;
      }

      const { accessToken } = getStoredTokens();
      const headers = accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined;

      try {
        let currentUrl = privateScreenshotUrl(browserSession.screenshot_url, API_ORIGIN);
        if (!currentUrl) throw new Error("Invalid browser preview URL");
        let response = await fetch(currentUrl, { headers, signal: controller.signal });

        // Screenshot download tokens are intentionally short-lived. Refresh the
        // serialized session once when an old conversation has a stale preview.
        if (!response.ok && browserSession.id) {
          const refreshed = await askApi.getBrowserSession(browserSession.id);
          if (cancelled) return;
          setBrowserSession(refreshed);
          if (!refreshed.screenshot_url) {
            setBrowserScreenshotSrc(null);
            return;
          }
          currentUrl = privateScreenshotUrl(refreshed.screenshot_url, API_ORIGIN);
          if (!currentUrl) throw new Error("Invalid browser preview URL");
          response = await fetch(currentUrl, { headers, signal: controller.signal });
        }

        if (!response.ok) throw new Error(`Browser preview unavailable (${response.status})`);
        const blob = await response.blob();
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setBrowserScreenshotSrc(objectUrl);
      } catch {
        if (!cancelled) setBrowserScreenshotSrc(null);
      }
    };

    void loadScreenshot();
    return () => {
      cancelled = true;
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [browserSession?.id, browserSession?.screenshot_url, setBrowserSession]);

  const tabs: Array<{ id: AskResultTab; label: string; icon: React.ReactNode }> = [
    { id: "events", label: "Plan & Events", icon: <Activity className="h-3.5 w-3.5" /> },
    { id: "search_fetch", label: "Search & Fetch", icon: <Search className="h-3.5 w-3.5" /> },
    {
      id: "contracts",
      label: `Contracts (${contractRuns.length})`,
      icon: <CalendarClock className="h-3.5 w-3.5" />,
    },
    {
      id: "escalations",
      label: `Escalations (${escalationRuns.filter((e) => e.support_escalation?.escalated).length})`,
      icon: <MessageSquareWarning className="h-3.5 w-3.5" />,
    },
    { id: "browser", label: "Browser", icon: <Globe className="h-3.5 w-3.5" /> },
    { id: "monitors", label: `Monitors (${monitors.length})`, icon: <Bell className="h-3.5 w-3.5" /> },
    { id: "datasets", label: `Datasets (${datasets.length})`, icon: <Table2 className="h-3.5 w-3.5" /> },
    {
      id: "leads",
      label: `Leads & requirements (${(results?.discovered_companies?.length || 0) + (results?.buying_requirements?.length || 0)})`,
      icon: <Building2 className="h-3.5 w-3.5" />,
    },
  ];

  const discoveredCompanies = results?.discovered_companies || [];
  const searchResults = results?.search_results || [];
  const fetchedResults = results?.fetch_results || [];
  const evidenceUrls = [
    ...(results?.evidence_observations || []),
    ...(results?.evidences || []),
  ]
    .map((e) => e.source_url)
    .filter((url): url is string => Boolean(url));
  const sourceCount = new Set([
    ...searchResults.map((item) => item.url),
    ...fetchedResults.map((item) => item.url),
    ...evidenceUrls,
    ...(results?.citations || []).map((item) => item.url),
    ...(results?.document_citations || []).map((item) => item.url),
  ].filter((url): url is string => Boolean(url?.trim()))).size;
  const successfulFetchCount = fetchedResults.filter((item) =>
    !item.error && item.ok !== false && (item.ok === true ||
      ((item.http_status ?? item.status ?? 0) >= 200 && (item.http_status ?? item.status ?? 0) < 300))
  ).length;
  const missingFieldCounts = discoveredCompanies.reduce<Record<string, number>>((counts, company) => {
    const hasEmail = publishedContacts(company).some(contact => contact.contact_type === "email");
    const hasPhone = publishedContacts(company).some(contact => contact.contact_type === "phone");
    const hasRegistryVerification = company.registry_checks?.some((check) => check.status === "verified");
    if (!company.website) counts.website = (counts.website || 0) + 1;
    if (!hasEmail) counts.email = (counts.email || 0) + 1;
    if (!hasPhone) counts.phone = (counts.phone || 0) + 1;
    if (!hasRegistryVerification) counts.registry = (counts.registry || 0) + 1;
    return counts;
  }, {});
  const missingSummary = Object.entries(missingFieldCounts)
    .map(([field, count]) => `${field} (${count})`)
    .join(" · ");
  const hasResearchOutput = Boolean(activeJob || results);
  const currentResearchJob = Boolean(activeJob && activeJob.id === results?.job?.id);
  const status = activeJob?.status ?? results?.job?.status;
  const portalsOnly = searchResults.length > 0 &&
    searchResults.every((item) => item.source_provider?.startsWith("curated_registry:"));
  const guidance = (() => {
    if (status === "queued") return "Your request is queued. Results will appear here automatically.";
    if (status === "running") return "Research is in progress. Follow Plan & Events for updates.";
    if (status === "failed") return "Research failed. Review the error and Plan & Events before retrying.";
    if (status === "cancelled") return "Research was cancelled. Any results shown may be incomplete.";
    if (!results) return "Waiting for the research results.";
    if (status === "partial") return "Research is partial. Review the available sources and limitations before relying on the findings.";
    if (results.answer_markdown || results.report_markdown) return "Review the research summary and its available sources before relying on the findings.";
    if (discoveredCompanies.length) return "Review each company’s sources and trading role before contacting it." +
      (missingSummary ? " Verify missing details independently." : "");
    if (portalsOnly) return "Only background portals were found. Search public company websites to look for relevant leads and published contacts.";
    if (fetchedResults.length && fetchedResults.every((item) => item.ok === false || item.error || (item.http_status ?? item.status ?? 0) >= 400)) return "No pages could be read. Review the fetch errors or try another public company URL.";
    if (sourceCount) return "No company matched the available evidence. Review the sources or try a broader market.";
    return "No sources matched this request. Check the country and site filters, or use Fetch with a public company URL.";
  })();

  const handleBrowserAction = async (
    action: "navigate" | "click" | "scroll" | "extract"
  ) => {
    if (!browserSession) return;

    const restartExpiredSession = async () => {
      const restarted = await askApi.startBrowserSession({
        start_url: browserSession.current_url || browserSession.start_url,
        timeout_minutes: browserSession.timeout_minutes,
      });
      setBrowserSession(restarted);
      onNotice("The previous Browser session expired. A fresh isolated session is ready; retry the action.");
    };

    try {
      if (browserSession.status === "expired") {
        await restartExpiredSession();
        return;
      }
      const updated = await askApi.runBrowserAction(browserSession.id, {
        action,
        url: action === "navigate" ? browserActionUrl.trim() : undefined,
        selector: action === "click" || action === "extract" ? browserSelector.trim() || undefined : undefined,
      });
      setBrowserSession(updated);
      onNotice(`Browser ${action} completed.`);
    } catch (err) {
      if (
        err instanceof ApiClientError &&
        err.status === 409 &&
        /expired/i.test(err.message)
      ) {
        try {
          await restartExpiredSession();
          return;
        } catch (restartError) {
          onError(restartError);
          return;
        }
      }
      onError(err);
    }
  };

  const handleDownloadDataset = async (
    datasetId: string,
    format: "csv" | "xlsx" | "json"
  ) => {
    try {
      const blob = await apiFetch<Blob>(askApi.exportDatasetUrl(datasetId, format), { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `ask-dataset-${datasetId.slice(0, 8)}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (err) {
      onError(err);
    }
  };

  const handleDownloadResearchPdf = async () => {
    if (!activeJob?.id) return;
    try {
      const blob = await apiFetch<Blob>(askApi.reportUrl(activeJob.id), { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `ask-report-${activeJob.id.slice(0, 8)}.pdf`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 5000);
      onNotice("Downloaded ASK research PDF report.");
    } catch (err) {
      onError(err);
    }
  };

  const handleDownloadResearchMarkdown = () => {
    if (!results) return;
    const body = results.answer_markdown || results.report_markdown || "";
    const citations = (results.citations || [])
      .map((c, idx) => `- [${idx + 1}] ${c.title || c.url || "Source"}${c.url ? ` (${c.url})` : ""}`)
      .join("\n");
    const limits = (results.limitations || []).map((l) => `- ${l}`).join("\n");
    const md = [
      `# AGROVERSE ASK Research Report`,
      ``,
      `**Job ID:** ${results.job.id} · **Mode:** ${results.job.mode} · **Status:** ${results.job.status}`,
      ``,
      body,
      citations ? `\n## Citations\n${citations}` : "",
      limits ? `\n## Coverage & Limitations\n${limits}` : "",
    ]
      .filter(Boolean)
      .join("\n");
    const url = URL.createObjectURL(new Blob([md], { type: "text/markdown;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `ask-report-${results.job.id.slice(0, 8)}.md`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    onNotice("Downloaded ASK research Markdown report.");
  };

  const handleDownloadResearchJson = () => {
    if (!results) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(results, null, 2)], { type: "application/json" })
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `ask-report-${results.job.id.slice(0, 8)}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    onNotice("Downloaded ASK research JSON report.");
  };

  const handleImportToOutreach = async (companyIds?: string[]) => {
    const jobId = results?.job?.id || activeJob?.id;
    if (!jobId) return;
    try {
      const res = await askApi.importLeadsToOutreach({
        job_id: jobId,
        discovered_company_ids: companyIds,
      });
      onNotice(
        `Imported ${res.imported_count} prospect(s) to Outreach CRM (${res.skipped_count} updated). Open /outreach to verify email and opt-in basis.`
      );
    } catch (err) {
      onError(err);
    }
  };

  return (
    <section aria-label="ASK live workspace results" className="panel flex flex-col p-4 sm:p-5">
      {hasResearchOutput && (
        <div className="mb-4 rounded-lg border border-line bg-leaf p-3.5 text-xs text-brand">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                <h2 className="text-sm font-semibold">Research snapshot</h2>
                {activeJob && (
                  <span className="rounded bg-paper px-2 py-0.5 text-[10px] font-semibold uppercase">
                    {activeJob.status}
                  </span>
                )}
              </div>
              <p className="mt-1 text-[11px] text-muted">
                Results stay visible here while you move between Leads, sources, Browser, datasets, and Monitor history.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(discoveredCompanies.length > 0 || !!results?.buying_requirements?.length) && (
                <button
                  type="button"
                  onClick={() => setActiveTab("leads")}
                  className="rounded-md border border-brand bg-action px-2.5 py-1.5 text-[11px] font-semibold text-action-ink"
                >
                  Review leads
                </button>
              )}
              {(sourceCount > 0 || !!results?.document_citations?.length || !!results?.evidence_observations?.length || !!results?.evidences?.length) && (
                <button
                  type="button"
                  onClick={() => setActiveTab("search_fetch")}
                  className="min-h-[44px] sm:min-h-[34px] rounded-md border border-line bg-paper px-2.5 py-1.5 text-[11px] font-semibold"
                >
                  Review sources
                </button>
              )}
              {activeJob && ["completed", "partial"].includes(activeJob.status) && (
                <>
                  <button
                    type="button"
                    onClick={() => void handleDownloadResearchPdf()}
                    className="min-h-[44px] sm:min-h-[34px] rounded-md border border-line bg-paper px-2.5 py-1.5 text-[11px] font-semibold"
                  >
                    Download PDF
                  </button>
                  {results && (
                    <button
                      type="button"
                      onClick={handleDownloadResearchMarkdown}
                      className="min-h-[44px] sm:min-h-[34px] rounded-md border border-line bg-paper px-2.5 py-1.5 text-[11px] font-semibold"
                    >
                      Download MD
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
          {onSearchPublicLeads && status && ["completed", "partial"].includes(status) && (
            <div className="mt-3 rounded-md border border-line bg-paper p-3">
              <button type="button" onClick={onSearchPublicLeads} className="btn-primary px-3 py-2 text-xs">
                Search public company websites
              </button>
              <p className="mt-2 text-[11px] text-muted">
                Continues checking public company pages until the requested number of distinct leads with a published
                business email or phone is found, or the research limits are reached. Research can check up to 600 pages
                and make up to 128 searches over 15 minutes.
                This request uses no paid AI providers. Maps links open manual searches.
              </p>
            </div>
          )}

          {results && status !== "running" && status !== "queued" && <div className="mt-3 grid gap-2 sm:grid-cols-4">
            <div className="rounded-md border border-line bg-paper px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-muted">Leads found</p>
              <p className="mt-0.5 text-base font-semibold">{discoveredCompanies.length}</p>
            </div>
            <div className="rounded-md border border-line bg-paper px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-muted">Distinct source URLs</p>
              <p className="mt-0.5 text-base font-semibold">{sourceCount}</p>
            </div>
            <div className="rounded-md border border-line bg-paper px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-muted">Search hits / successful fetches</p>
              <p className="mt-0.5 text-base font-semibold">{searchResults.length} / {successfulFetchCount}</p>
            </div>
            <div className="rounded-md border border-line bg-paper px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-muted">Missing / restricted</p>
              <p className="mt-0.5 truncate text-[11px] font-semibold" title={missingSummary || "None recorded"}>
                {missingSummary || "None recorded"}
              </p>
            </div>
          </div>}

          <div role="status" className="mt-3 flex items-start gap-2 rounded-md border border-line bg-warning-surface px-2.5 py-2 text-[11px] text-warning">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <p>{guidance}</p>
          </div>
          {(activeJob ? activeJob.error_message : results?.job.error_message) && (
            <p className="mt-2 text-[11px] text-danger" role="alert">
              {activeJob ? activeJob.error_message : results?.job.error_message}
            </p>
          )}
          {!!results?.limitations?.length && !results.answer_markdown && !results.report_markdown && (
            <div className="mt-2 text-[11px] text-warning">
              <strong>Coverage &amp; limitations</strong>
              <ul className="list-disc pl-4">{results.limitations.map((limit, index) => <li key={index}>{limit}</li>)}</ul>
            </div>
          )}
          {results && activeJob && !currentResearchJob && (
            <p className="mt-2 text-[11px] text-warning">The displayed results belong to a different research job.</p>
          )}
        </div>
      )}

      {/* Tabs */}
      <div className="mb-4 flex flex-wrap gap-1.5 border-b border-line pb-3" role="tablist"
        aria-label="Research details" onKeyDown={(event) => {
          const index = tabs.findIndex(tab => tab.id === activeTab);
          const next = nextAskTabIndex(event.key, index, tabs.length);
          if (next === null) return;
          event.preventDefault();
          setActiveTab(tabs[next].id);
          document.getElementById(`${tabGroupId}-tab-${tabs[next].id}`)?.focus();
        }}>
        {tabs.map((t) => {
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`${tabGroupId}-tab-${t.id}`}
              aria-controls={`${tabGroupId}-panel`}
              aria-selected={active}
              tabIndex={active ? 0 : -1}
              onClick={() => setActiveTab(t.id)}
              className={`inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                active
                  ? "border-brand bg-leaf text-brand"
                  : "border-line bg-paper text-muted hover:bg-elevated"
              }`}
            >
              {t.icon}
              {t.label}
            </button>
          );
        })}
      </div>

      <div role="tabpanel" id={`${tabGroupId}-panel`}
        aria-labelledby={`${tabGroupId}-tab-${activeTab}`} tabIndex={0}>
      {/* Tab 1: Plan & Events */}
      {activeTab === "events" && (
        <div className="space-y-4 text-xs">
          {activeJob ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas p-3">
              <div>
                <span className="font-semibold text-ink">
                  Job {activeJob.id.slice(0, 8)} · {(activeJob.mode || "auto").toUpperCase()}
                </span>
                <span className="ml-2 rounded bg-leaf px-2 py-0.5 font-semibold uppercase text-brand">
                  {activeJob.status}
                </span>
              </div>
              <span className="text-[11px] text-muted">
                Provider: {activeJob.provider_used || "local-first"}
              </span>
            </div>
          ) : (
            <p className="text-muted">
              Submit a goal in the composer to view the factual plan and live SSE tool events.
            </p>
          )}

          {events.length > 0 && (
            <div className="space-y-2">
              <h3 className="font-semibold text-ink">Execution Timeline ({events.length})</h3>
              <ol className="space-y-1.5">
                {events.map((ev, idx) => (
                  <li
                    key={`${ev.seq}-${idx}`}
                    className="rounded-lg border border-line bg-canvas px-3 py-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold uppercase text-brand">
                        #{ev.seq} {ev.event_type}
                      </span>
                      {ev.created_at && (
                        <span className="text-[10px] text-muted">
                          {new Date(ev.created_at).toLocaleTimeString()}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-ink">
                      {String(
                        ev.payload_json.summary ||
                          ev.payload_json.message ||
                          ev.payload_json.tool ||
                          JSON.stringify(ev.payload_json)
                      )}
                    </p>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {(results?.sub_questions?.length || results?.citation_audit) && (
            <DeepResearchAuditPanel
              subQuestions={results.sub_questions}
              citationAudit={results.citation_audit}
            />
          )}

          {results?.document_citations && results.document_citations.length > 0 && (
            <div className="rounded-lg border border-line bg-canvas p-3">
              <p className="mb-1.5 text-[11px] font-semibold text-ink">
                Linked Document Citations ({results.document_citations.length})
              </p>
              <div className="flex flex-wrap gap-1.5">
                {results.document_citations.map((cit, idx) => (
                  <button
                    key={idx}
                    type="button"
                    title={cit.excerpt}
                    onClick={() => onInspectDocument(cit)}
                    className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2.5 py-1 text-[11px] font-medium text-brand hover:bg-leaf"
                  >
                    <FileText className="h-3 w-3" />
                    {cit.title || "Document"} · {cit.location || (cit.page_number ? `Page ${cit.page_number}` : "Chunk")}
                  </button>
                ))}
              </div>
            </div>
          )}

          {(results?.answer_markdown || results?.report_markdown) && (
            <div className="rounded-lg border border-line bg-paper p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">Cited Research Summary</h3>
                <div className="flex flex-wrap gap-1.5">
                  {results?.job?.id && ["completed", "partial"].includes(results.job.status) &&
                    <WorkspaceShareButton kind="research" id={results.job.id} title="Research report" />}
                  <button
                    type="button"
                    onClick={() => void handleDownloadResearchPdf()}
                    aria-label="Download research report PDF"
                    title="Download research report PDF"
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    disabled={!activeJob || !["completed", "partial"].includes(activeJob.status)}
                  >
                    <Download className="h-3 w-3" /> PDF
                  </button>
                  <button
                    type="button"
                    onClick={handleDownloadResearchMarkdown}
                    aria-label="Download research report Markdown"
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    disabled={!results}
                  >
                    <Download className="h-3 w-3" /> MD
                  </button>
                  <button
                    type="button"
                    onClick={handleDownloadResearchJson}
                    aria-label="Download research report JSON"
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    disabled={!results}
                  >
                    <Download className="h-3 w-3" /> JSON
                  </button>
                </div>
              </div>
              <pre className="mt-2 whitespace-pre-wrap font-sans text-xs leading-relaxed text-ink">
                {results.answer_markdown || results.report_markdown}
              </pre>
              <CitationSources citations={results.citations || []} />
              {results.limitations && results.limitations.length > 0 && (
                <div className="mt-3 rounded border border-line bg-warning-surface p-2.5 text-[11px] text-warning">
                  <strong>Coverage & Limitations:</strong> {results.limitations.join(" · ")}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Search & Fetch */}
      {activeTab === "search_fetch" && (
        <div className="space-y-4 text-xs">
          <CitationSources citations={results?.citations || []} />
          {!!results?.document_citations?.length && (
            <div>
              <h3 className="font-semibold text-ink">Linked documents</h3>
              <ul className="mt-2 space-y-1">
                {results.document_citations.map((cit, index) => <li key={index}>
                  <button type="button" className="text-brand underline" onClick={() => onInspectDocument(cit)}>
                    {cit.title || "Document"}{cit.location ? ` · ${cit.location}` : cit.page_number != null ? ` · Page ${cit.page_number}` : ""}
                  </button>
                  {cit.excerpt && <p className="text-muted">{cit.excerpt}</p>}
                </li>)}
              </ul>
            </div>
          )}
          {!!(results?.evidence_observations?.length || results?.evidences?.length) && (
            <div>
              <h3 className="font-semibold text-ink">Evidence observations</h3>
              <ul className="mt-2 space-y-2">
                {[...(results.evidence_observations || []), ...(results.evidences || [])].map((e, index) => {
                  const href = citationHref(e.source_url || undefined);
                  return <li key={index} className="rounded border border-line bg-canvas p-2">
                    <strong>{e.field_name.replaceAll("_", " ")}</strong>
                    {e.field_value && <span> · {e.field_value}</span>}
                    {e.is_conflicting && <span className="text-warning"> · Conflicting</span>}
                    {href ? <a href={href} className="block break-all text-brand underline" target="_blank" rel="noopener noreferrer">{e.source_url}</a> : <p className="text-muted">Source URL unavailable</p>}
                    {[e.provider_name, e.source_type, e.retrieved_at && `Retrieved ${e.retrieved_at}`].filter(Boolean).join(" · ")}
                    {e.excerpt && <p className="mt-1 text-muted">{e.excerpt}</p>}
                    {e.limitations && <p className="text-warning">{e.limitations}</p>}
                  </li>;
                })}
              </ul>
            </div>
          )}
          <div>
            <h3 className="font-semibold text-ink">
              Search Results ({results?.search_results?.length || 0})
            </h3>
            {!results?.search_results || results.search_results.length === 0 ? (
              <p className="mt-1 text-muted">Run Search or Auto mode to inspect ranked agricultural sources.</p>
            ) : (
              <div className="mt-2 space-y-2">
                {results.search_results.map((item, idx) => {
                  const tier = results.citation_audit?.authority_tiers?.[item.url] || inferAuthorityTier(item.url);
                  return (
                  <div key={idx} className="rounded-lg border border-line bg-canvas p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <a
                          href={publicSourceUrl(item.url) || undefined}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-semibold text-brand hover:underline"
                        >
                          {item.title || item.url}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                        <SourceAuthorityBadge tier={tier} />
                      </div>
                      <button
                        type="button"
                        disabled={submitting || !publicSourceUrl(item.url)}
                        onClick={() => onFetchUrlFromSearch(item.url)}
                        className="btn-secondary px-2.5 py-1 text-[11px] disabled:opacity-50"
                      >
                        Fetch URL
                      </button>
                    </div>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-muted">{item.url}</p>
                    <p className="mt-1 text-[11px] text-muted">
                      Search result{item.source_provider ? ` · ${item.source_provider}` : ""}{item.retrieved_at ? ` · Retrieved ${item.retrieved_at}` : ""}
                    </p>
                    {item.snippet && <p className="mt-1 text-muted">{item.snippet}</p>}
                  </div>
                  );
                })}
              </div>
            )}
          </div>

          <div>
            <h3 className="font-semibold text-ink">
              Fetched Pages ({results?.fetch_results?.length || 0})
            </h3>
            {!results?.fetch_results || results.fetch_results.length === 0 ? (
              <p className="mt-1 text-muted">Use Fetch mode or click Fetch URL on any search hit.</p>
            ) : (
              <div className="mt-2 space-y-2">
                {results.fetch_results.map((fr, idx) => {
                  const tier = results.citation_audit?.authority_tiers?.[fr.url] || inferAuthorityTier(fr.url);
                  return (
                  <div key={idx} className="rounded-lg border border-line bg-canvas p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                        {citationHref(fr.url) ? <a href={citationHref(fr.url)} target="_blank" rel="noopener noreferrer" className="break-all font-mono font-semibold text-brand underline">{fr.url}</a> : <span className="break-all font-mono font-semibold text-ink">{fr.url}</span>}
                        <SourceAuthorityBadge tier={tier} />
                      </div>
                      <span className="rounded bg-paper px-2 py-0.5 text-[11px]">
                        {fr.error || fr.ok === false || (fr.http_status ?? fr.status ?? 0) >= 400 ? "Fetch failed" : fr.ok === true ? "Fetched" : "Fetch status unknown"}
                        {(fr.http_status ?? fr.status) != null ? ` · HTTP ${fr.http_status ?? fr.status}` : ""}
                      </span>
                    </div>
                    {fr.retrieved_at && <p className="mt-1 text-[11px] text-muted">Retrieved {fr.retrieved_at}</p>}
                    {fr.error ? (
                      <p className="mt-1 text-danger">{fr.error}</p>
                    ) : (
                      <pre className="mt-2 max-h-48 overflow-y-auto whitespace-pre-wrap rounded border border-line bg-paper p-2 font-sans text-[11px] text-ink">
                        {fr.content?.replace(/<\/?untrusted_external_data[^>]*>/g, "").trim() || "No text content extracted."}
                      </pre>
                    )}
                  </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab: Contract Tracker Timeline */}
      {activeTab === "contracts" && (
        <ContractTrackerView
          activeJobId={results?.job.id || activeJob?.id}
          tracker={results?.contract_tracker}
          history={contractRuns}
          onInspectDocument={onInspectDocument}
          onConfirmAsana={onConfirmContractAsana}
        />
      )}

      {/* Tab: Support Escalations Review Log */}
      {activeTab === "escalations" && (
        <SupportEscalationView
          activeJobId={results?.job.id || activeJob?.id}
          escalation={results?.support_escalation}
          history={escalationRuns}
          onInspectDocument={onInspectDocument}
          onConfirmSlack={onConfirmSupportSlack}
          onUpdateStatus={onUpdateEscalationStatus}
        />
      )}

      {/* Tab 3: Browser Preview */}
      {activeTab === "browser" && (
        <div className="space-y-3 text-xs">
          {!browserSession ? (
            <form className="space-y-2 rounded-lg border border-line bg-canvas p-3" onSubmit={(event) => {
              event.preventDefault();
              if (safeExternalUrl(browserActionUrl)) onQuickAction("start_browser", { start_url: browserActionUrl, timeout_minutes: 15 });
            }}>
              <p className="text-muted">Open a public website in an isolated browser. Private addresses and logins are unavailable.</p>
              <label className="block font-semibold text-ink">Public URL
                <input type="url" required value={browserActionUrl} onChange={e => setBrowserActionUrl(e.target.value)} placeholder="https://supplier-portal.example" className="input-dark mt-1 w-full" />
              </label>
              <button type="submit" disabled={!safeExternalUrl(browserActionUrl)} className="btn-primary px-3 py-2 disabled:opacity-50">Start browser</button>
            </form>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas p-3">
                <div>
                  <span className="font-semibold text-ink">Session {browserSession.id.slice(0, 8)}</span>
                  <span className="ml-2 rounded bg-leaf px-2 py-0.5 text-[11px] font-semibold uppercase text-brand">
                    {browserSession.status}
                  </span>
                  <p className="mt-0.5 font-mono text-[11px] text-muted">
                    {browserSession.current_url || browserSession.start_url}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void askApi
                      .stopBrowserSession(browserSession.id)
                      .then(() => { setBrowserSession(null); onNotice("Browser session stopped."); })
                      .catch(onError)
                  }
                  className="btn-secondary px-3 py-1.5 text-xs text-danger"
                >
                  Stop Session
                </button>
              </div>

              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                <input
                  type="url"
                  placeholder="Navigate URL"
                  value={browserActionUrl}
                  onChange={(e) => setBrowserActionUrl(e.target.value)}
                  className="input-dark lg:col-span-2"
                />
                <input
                  type="text"
                  placeholder="CSS selector (click/extract)"
                  value={browserSelector}
                  onChange={(e) => setBrowserSelector(e.target.value)}
                  className="input-dark"
                />
                <div className="flex flex-wrap gap-1.5">
                  <button type="button" onClick={() => void handleBrowserAction("navigate")} className="btn-primary min-h-[44px] sm:min-h-[34px] px-2.5 py-1.5 text-[11px]">
                    Go
                  </button>
                  <button
                    type="button"
                    disabled={!browserSelector.trim()}
                    onClick={() => void handleBrowserAction("click")}
                    className="btn-secondary min-h-[44px] sm:min-h-[34px] px-2.5 py-1.5 text-[11px] disabled:opacity-50"
                  >
                    Click
                  </button>
                  <button type="button" onClick={() => void handleBrowserAction("scroll")} className="btn-secondary min-h-[44px] sm:min-h-[34px] px-2.5 py-1.5 text-[11px]">
                    Scroll
                  </button>
                  <button type="button" onClick={() => void handleBrowserAction("extract")} className="btn-secondary min-h-[44px] sm:min-h-[34px] px-2.5 py-1.5 text-[11px]">
                    Extract
                  </button>
                </div>
              </div>

              {browserScreenshotSrc && (
                <div className="aspect-video max-h-72 w-full overflow-hidden rounded-[var(--radius-control)] border border-line bg-paper p-2">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={browserScreenshotSrc}
                    alt="Isolated ASK browser preview"
                    loading="lazy"
                    className="h-full w-full object-contain object-center"
                  />
                </div>
              )}

              {browserSession.extracted_text && (
                <pre className="max-h-48 overflow-auto rounded border border-line bg-canvas p-2.5 font-mono text-[11px]">
                  {browserSession.extracted_text}
                </pre>
              )}
            </>
          )}
        </div>
      )}

      {/* Tab 4: Monitors */}
      {activeTab === "monitors" && (
        <div className="space-y-3 text-xs">
          <details className="rounded-lg border border-line bg-canvas p-3">
            <summary className="cursor-pointer font-semibold text-brand">Create monitor</summary>
            <form className="mt-3 space-y-2" onSubmit={event => {
              event.preventDefault();
              onQuickAction("create_monitor", { name: monitorName.trim(), target_type: monitorType, target_value: monitorTarget.trim(),
                condition_prompt: "Report new publicly documented information about this topic.", cadence_minutes: 1440, notify_in_app: true });
            }}>
              <label className="block">Monitor name<input required minLength={2} maxLength={200} value={monitorName} onChange={e => setMonitorName(e.target.value)} className="input-dark mt-1 w-full" /></label>
              <label className="block">Monitor type
                <select value={monitorType} onChange={e => setMonitorType(e.target.value as "topic" | "url")} className="input-dark mt-1 w-full">
                  <option value="topic">Research topic</option><option value="url">Public URL</option>
                </select>
              </label>
              <label className="block">{monitorType === "url" ? "Public URL" : "Public research topic"}<input type={monitorType === "url" ? "url" : "text"} required minLength={2} maxLength={500} value={monitorTarget} onChange={e => setMonitorTarget(e.target.value)} className="input-dark mt-1 w-full" /></label>
              <p className="text-muted">Runs daily using configured permissions and limits. Alerts stay in the app.</p>
              <button type="submit" className="btn-primary px-3 py-2">Create monitor</button>
            </form>
          </details>
          {monitors.length === 0 ? (
            <p className="text-muted">
              Use Monitor mode to watch a source or schedule recurring customer research that refreshes its tenant-owned dataset.
            </p>
          ) : (
            <div className="space-y-2">
              {monitors.map((m) => (
                <div key={m.id} className="rounded-lg border border-line bg-canvas p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <strong className="text-ink">{m.name}</strong>
                      <span className="ml-2 rounded bg-paper px-2 py-0.5 text-[10px] uppercase">
                        {m.target_type === "rfq_watch" ? "customer research" : m.status}
                      </span>
                      <p className="mt-0.5 font-mono text-[11px] text-muted">{m.target_value}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          void askApi
                            .runMonitorNow(m.id)
                            .then((run) => {
                              if (run.status === "failed") onError(new Error(("diff_summary" in run && run.diff_summary) || "Monitor run failed."));
                              else onNotice(run.status === "queued" ? `Research for "${m.name}" was queued.` : `Monitor "${m.name}" checked.`);
                              onSelectMonitorRuns(m.id);
                              onRefreshMonitors();
                            })
                            .catch(onError)
                        }
                        disabled={m.status !== "active"}
                        className="btn-primary px-2.5 py-1 text-[11px] disabled:opacity-50"
                      >
                        Run Now
                      </button>
                      <button
                        type="button"
                        onClick={() => onSelectMonitorRuns(m.id)}
                        className="btn-secondary px-2.5 py-1 text-[11px]"
                      >
                        History
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void askApi
                            .updateMonitor(m.id, {
                              status: m.status === "active" ? "paused" : "active",
                            })
                            .then(onRefreshMonitors)
                            .catch(onError)
                        }
                        className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                      >
                        {m.status === "active" ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                        {m.status === "active" ? "Pause" : "Resume"}
                      </button>
                      <button
                        type="button"
                        aria-label="Delete monitor"
                        onClick={() => {
                          if (window.confirm(`Delete monitor ${m.name} and its run history?`))
                            void askApi.deleteMonitor(m.id).then(onRefreshMonitors).catch(onError);
                        }}
                        className="btn-secondary px-2 py-1 text-danger"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {selectedMonitorId && (
            <div className="rounded-lg border border-line bg-paper p-3">
              <h4 className="font-semibold text-ink">Run history · {monitors.find(m => m.id === selectedMonitorId)?.name || "Monitor"}</h4>
              {monitorRuns.length === 0 && <p className="mt-1 text-muted">No runs recorded yet.</p>}
              <ul className="mt-2 space-y-1">
                {monitorRuns.map((r) => (
                  <li key={r.id} className="rounded bg-canvas px-2.5 py-1.5 text-[11px]">
                    <strong>[{r.status}]</strong> {r.diff_summary || "Checked"} ·{" "}
                    {new Date(r.ran_at).toLocaleString()}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Tab 5: Datasets */}
      {activeTab === "datasets" && (
        <div className="space-y-3 text-xs">
          <details className="rounded-lg border border-line bg-canvas p-3">
            <summary className="cursor-pointer font-semibold text-brand">Create dataset</summary>
            <form className="mt-3 space-y-2" onSubmit={event => {
              event.preventDefault();
              onQuickAction("create_dataset", { name: datasetName.trim(), prompt: datasetPrompt.trim(),
                schema_json: ["company", "country", "commodity", "source_url"].map(name => ({ name })), target_count: 10 });
            }}>
              <label className="block">Dataset name<input required minLength={2} maxLength={200} value={datasetName} onChange={e => setDatasetName(e.target.value)} className="input-dark mt-1 w-full" /></label>
              <label className="block">Research objective<textarea required minLength={2} maxLength={2000} value={datasetPrompt} onChange={e => setDatasetPrompt(e.target.value)} className="input-dark mt-1 w-full" /></label>
              <p className="text-muted">Creates a private dataset with company, country, commodity and source URL fields.</p>
              <button type="submit" className="btn-primary px-3 py-2">Create dataset</button>
            </form>
          </details>
          <div className="flex flex-wrap gap-2">
            {datasets.map((ds) => (
              <button
                key={ds.id}
                type="button"
                onClick={() => onSelectDataset(ds.id)}
                className={`rounded-lg border px-3 py-1.5 text-start ${
                  activeDataset?.id === ds.id
                    ? "border-brand bg-leaf text-brand"
                    : "border-line bg-canvas text-ink"
                }`}
              >
                <strong>{ds.name}</strong> ({ds.status})
              </button>
            ))}
          </div>

          {activeDataset ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas p-3">
                <div>
                  <strong className="text-ink">{activeDataset.name}</strong>
                  <p className="text-[11px] text-muted">
                    Rows: {activeDataset.rows?.length || 0} / target {activeDataset.target_count}
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => void handleDownloadDataset(activeDataset.id, "csv")}
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                  >
                    <Download className="h-3 w-3" /> CSV
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDownloadDataset(activeDataset.id, "xlsx")}
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                  >
                    <Download className="h-3 w-3" /> XLSX
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDownloadDataset(activeDataset.id, "json")}
                    className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                  >
                    <Download className="h-3 w-3" /> JSON
                  </button>
                </div>
              </div>

              {activeDataset.rows && activeDataset.rows.length > 0 && (
                <div className="overflow-x-auto rounded-lg border border-line">
                  <table className="w-full text-start text-[11px]">
                    <thead className="border-b border-line bg-canvas text-muted">
                      <tr>
                        {activeDataset.schema_json.map((col) => (
                          <th key={col.name} className="px-2.5 py-2">{col.name}</th>
                        ))}
                        <th className="px-2.5 py-2">Review</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line bg-paper">
                      {activeDataset.rows.map((row) => (
                        <tr key={row.id}>
                          {activeDataset.schema_json.map((col) => {
                            const val = row.row_data_json[col.name];
                            const prov = row.cell_provenance_json?.[col.name];
                            return (
                              <td key={col.name} className="px-2.5 py-2" title={prov?.source_url || prov?.reason || ""}>
                                {val != null && val !== "" ? String(val) : (
                                  <span className="italic text-muted">
                                    null ({prov?.reason || "not found"})
                                  </span>
                                )}
                              </td>
                            );
                          })}
                          <td className="px-2.5 py-2">
                            {row.approval_status === "private" ? (
                              <button
                                type="button"
                                onClick={() =>
                                  void askApi
                                    .approveDatasetRow(activeDataset.id, row.id)
                                    .then(() => {
                                      onNotice("Row submitted for moderation review.");
                                      onRefreshDatasets();
                                    })
                                    .catch(onError)
                                }
                                className="btn-secondary inline-flex items-center gap-1 px-2 py-0.5 text-[10px]"
                              >
                                <CheckCircle2 className="h-3 w-3" /> Submit Review
                              </button>
                            ) : row.approval_status === "pending_review" && (role === "admin" || role === "moderator") ? (
                              reviewRow === row.id ? (
                                <div className="space-y-2">
                                  {Object.entries(row.cell_provenance_json || {}).filter(([, p]) =>
                                    typeof p?.source_url === "string" && Boolean(publicSourceUrl(p.source_url))
                                  ).slice(0, 10).map(([field, p]) => (
                                    <p key={field} className="text-xs text-muted">
                                      <a className="text-brand underline" href={publicSourceUrl(p.source_url) || undefined} target="_blank" rel="noopener noreferrer">{field} source</a>
                                      {p.retrieved_at ? ` · ${new Date(p.retrieved_at).toLocaleDateString()}` : " · Date unavailable"}
                                    </p>
                                  ))}
                                  <label className="block text-xs">Review reason
                                    <input className="input mt-1 w-full" value={reviewNote} onChange={e => setReviewNote(e.target.value)} />
                                  </label>
                                  {(["approved", "rejected"] as const).map(decision => (
                                    <button key={decision} disabled={reviewPending || reviewNote.trim().length < 3}
                                      className="btn-secondary mr-1 px-2 py-1 text-xs" onClick={async () => {
                                        setReviewPending(true);
                                        try {
                                          await askApi.reviewDatasetRow(activeDataset.id, row.id, decision, reviewNote.trim());
                                          setReviewRow(null); setReviewNote(""); onRefreshDatasets(); onNotice("Review recorded.");
                                        } catch (err) { onError(err); } finally { setReviewPending(false); }
                                      }}>{decision === "approved" ? "Approve" : "Reject"}</button>
                                  ))}
                                  <button className="text-xs underline" onClick={() => setReviewRow(null)}>Cancel</button>
                                </div>
                              ) : <button className="btn-secondary px-2 py-1 text-xs" onClick={() => { setReviewRow(row.id); setReviewNote(""); }}>Review evidence</button>
                            ) : (
                              <span className="text-brand">{row.approval_status}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : (
            <p className="text-muted">
              Create or select a dataset to inspect structured rows, per-cell provenance, and CSV/XLSX/JSON exports.
            </p>
          )}
        </div>
      )}

      {/* Tab 6: Leads & Evidence */}
      {activeTab === "leads" && (
        <div className="space-y-3 text-xs">
          {!!results?.buying_requirements?.length && <div className="finder-grid">
            {results.buying_requirements.map(item => <BuyingRequirementCard key={item.id} item={item} jobId={results.job.id} />)}
          </div>}
          {discoveredCompanies.length > 0 && (
            <div className="overflow-x-auto rounded-lg border border-line bg-paper">
              <table className="w-full text-start text-[11px]">
                <caption className="px-3 py-2 text-start font-semibold text-ink">
                  Public business contacts · potential leads
                </caption>
                <thead className="border-y border-line bg-canvas text-muted">
                  <tr>{["Company", "Country / city", "Commodity evidence", "Email", "Phone / WhatsApp", "Website / Maps", "Actions"].map(label =>
                    <th key={label} scope="col" className="px-3 py-2">{label}</th>)}</tr>
                </thead>
                <tbody>
                  {discoveredCompanies.map(comp => {
                    const evidence = comp.evidence?.find(e => e.field_name === "product");
                    const contacts = publishedContacts(comp);
                    const source = publicSourceUrl(evidence?.source_url || comp.website);
                    return (
                      <tr key={comp.id} className="border-b border-line align-top">
                        <th scope="row" className="px-3 py-2 font-semibold text-ink">
                          {comp.legal_name}
                          {safeExternalUrl(comp.website) && <div><a className="font-normal text-brand underline"
                            href={safeExternalUrl(comp.website) || undefined} target="_blank" rel="noopener noreferrer">Observed website</a></div>}
                        </th>
                        <td className="px-3 py-2">{[comp.city, comp.country_code].filter(value => value && !["XX", "UNK"].includes(value.toUpperCase())).join(", ") || "Unconfirmed"}</td>
                        <td className="max-w-xs px-3 py-2">{evidence?.excerpt || "Not recorded"}
                          {evidence?.record_period && <div className="text-muted">Published {evidence.record_period}</div>}
                        </td>
                        <td className="px-3 py-2">
                          {contacts.some(c => c.contact_type === "email")
                            ? contacts.filter(c => c.contact_type === "email").map(c => <BusinessContact key={c.normalized_value} contact={c}
                              conflicting={comp.evidence?.some(e => e.is_conflicting && e.field_name === "business_email" && e.field_value === c.normalized_value)} />)
                            : "Not publicly available"}
                        </td>
                        <td className="px-3 py-2">
                          {contacts.some(c => c.contact_type === "phone" || c.contact_type === "whatsapp")
                            ? contacts.filter(c => c.contact_type !== "email").map(c => <BusinessContact key={c.contact_type + c.normalized_value} contact={c}
                              conflicting={comp.evidence?.some(e => e.is_conflicting && e.field_name === "business_" + c.contact_type && e.field_value === c.normalized_value)} />)
                            : "Not publicly available"}
                        </td>
                        <td className="px-3 py-2">
                          {safeExternalUrl(comp.website) ? <a href={safeExternalUrl(comp.website) || undefined} target="_blank"
                            rel="noopener noreferrer" className="break-all text-brand underline">{comp.website}</a> : "Unavailable"}
                          {googleMapsSearchUrl(comp.legal_name, comp.city, comp.country_code) && <div><a
                            href={googleMapsSearchUrl(comp.legal_name, comp.city, comp.country_code) || undefined}
                            target="_blank" rel="noopener noreferrer" className="text-brand underline">Find on Google Maps</a></div>}
                          {source && <div><a href={source} target="_blank" rel="noopener noreferrer" className="text-brand underline">Commodity source</a></div>}
                          {comp.evidence?.filter(e => e.field_name === "directory_reference").map((e, index) => {
                          const directoryUrl = publicSourceUrl(e.source_url);
                            return <div key={index} className="text-muted">Directory only · unverified{" "}
                              {directoryUrl && <a href={directoryUrl} target="_blank" rel="noopener noreferrer" className="text-brand underline">{e.provider_name || "Source"}</a>}
                            </div>;
                          })}
                          {evidence?.retrieved_at && <div className="text-muted">Checked {new Date(evidence.retrieved_at).toLocaleDateString()}</div>}
                        </td>
                        <td className="px-3 py-2">
                          <button type="button" disabled={savingCompany === comp.id} className="btn-secondary px-2 py-1"
                            onClick={() => {
                              setSavingCompany(comp.id);
                              void apiFetch<{ dataset_id: string }>(`${ASK_API_BASE}/companies/${comp.id}/shortlist`, { method: "POST" })
                                .then(() => { void trackEvent({ event_name: "shortlist_saved" }); onNotice("Saved to your research shortlist."); })
                                .catch(onError).finally(() => setSavingCompany(null));
                            }}>Save to shortlist</button>
                          {results?.job?.id && <div className="mt-2"><DraftInquiryButton company={comp} jobId={results.job.id} /></div>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="px-3 py-2 text-muted">Published contact details and commodity mentions do not establish current purchasing demand or verified ownership.</p>
            </div>
          )}
          {results?.discovered_companies && results.discovered_companies.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-leaf px-3 py-2">
              <span className="text-[11px] text-brand">
                Promote ASK evidence-backed companies and their observed URLs straight into `/outreach`.
              </span>
              <button
                type="button"
                onClick={() => void handleImportToOutreach()}
                disabled={!currentResearchJob || activeJob?.status === "running" || activeJob?.status === "queued"}
                className="btn-primary px-2.5 py-1 text-[11px]"
              >
                Import All to Outreach ({results.discovered_companies.length})
              </button>
            </div>
          )}
          {results?.discovered_companies?.some((company) => company.registry_checks?.some((check) => check.status === "restricted_manual")) && (
            <p className="rounded border border-line bg-warning-surface px-3 py-2 text-warning">
              Registry checks marked “restricted manual” need evidence review. A restricted check does not establish registry verification. Submit permitted documents in the{" "}
              <a href="/verification" className="font-semibold underline underline-offset-2">verification vault</a>.
            </p>
          )}
          {(!results?.discovered_companies || results.discovered_companies.length === 0) && !results?.buying_requirements?.length ? (
            <p className="text-muted">
              {hasResearchOutput ? guidance : "Describe the agricultural buyers or suppliers you want to find."}
            </p>
          ) : (
            (results?.discovered_companies || []).map((comp) => (
              <article key={comp.id} className="rounded-lg border border-line bg-canvas p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-semibold text-ink">{comp.legal_name}</h4>
                    {comp.has_direct_public_contact && <p className="text-[11px] text-brand">
                      Direct public contact source · company website self-identification checked
                    </p>}
                    <p className="text-[11px] text-muted">
                      {[comp.city, comp.country_code].filter(value => value && !["XX", "UNK"].includes(value.toUpperCase())).join(", ") || "Country unconfirmed"} · {comp.company_type} ·{" "}
                      Activity: <strong>{comp.buyer_activity_status || "unknown"}</strong> ·{" "}
                      Verification: <strong>{comp.verification_state || "discovered"}</strong>
                    </p>
                    {comp.company_type === "buyer" && <p className="mt-1 text-[11px] text-muted">
                      {comp.buyer_activity_status === "active"
                        ? "An open published requirement was checked. Confirm its deadline and terms before acting."
                        : "Buyer intent not confirmed; product or import relevance alone does not mean this company wants your quantity."}
                    </p>}
                    {googleMapsSearchUrl(comp.legal_name, comp.city, comp.country_code) && <a
                      href={googleMapsSearchUrl(comp.legal_name, comp.city, comp.country_code) || undefined}
                      target="_blank" rel="noopener noreferrer" className="text-[11px] text-brand underline">Find on Google Maps</a>}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {comp.lead_score && (
                      <span className="rounded-full bg-leaf px-2.5 py-0.5 font-mono text-[11px] font-semibold text-brand">
                        Lead Score {(comp.lead_score.overall_score * 100).toFixed(0)}%
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleImportToOutreach([comp.id])}
                      disabled={!currentResearchJob || activeJob?.status === "running" || activeJob?.status === "queued"}
                      className="btn-primary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    >
                      Import to Outreach
                    </button>
                    <button
                      type="button"
                      disabled={savingCompany === comp.id}
                      className="btn-secondary px-2.5 py-1 text-[11px]"
                      onClick={() => {
                        setSavingCompany(comp.id);
                        void apiFetch<{ dataset_id: string }>(`${ASK_API_BASE}/companies/${comp.id}/shortlist`, { method: "POST" })
                          .then(() => { void trackEvent({ event_name: "shortlist_saved" }); onNotice("Saved to your agent research shortlist in Datasets."); })
                          .catch(onError).finally(() => setSavingCompany(null));
                      }}
                    >Save to shortlist</button>
                    {comp.company_type !== "buyer" && <a className="btn-secondary px-2.5 py-1 text-[11px]"
                      href={`/rfqs?${new URLSearchParams({ compose: "1", title: "Agricultural supply quotation",
                        category: comp.categories_json?.[0] || "", hs_code: comp.hs_codes_json?.[0] || "",
                        description: `Please provide availability, specifications, pricing and delivery terms for ${comp.legal_name}. Review quantities and destination before publishing.` })}`}>
                      Prepare RFQ</a>}
                    <Link href="/trade-intelligence#outreach-drafts" className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]">
                      <Mail className="h-3 w-3" /> Review Outreach
                    </Link>
                  </div>
                </div>

                {comp.lead_score && (
                  <p className="mt-2 text-[11px] text-muted">
                    {comp.lead_score.explanation}
                  </p>
                )}

                {comp.evidence && comp.evidence.some((e) => e.is_conflicting) && (
                  <p className="mt-2 inline-flex items-center gap-1 rounded bg-warning-surface px-2 py-1 text-[11px] text-warning">
                    <AlertTriangle className="h-3.5 w-3.5" /> Conflicting source observations preserved below
                  </p>
                )}

                {!!comp.evidence?.length && (
                  <details className="mt-3 text-xs text-muted">
                    <summary className="cursor-pointer font-semibold text-brand">Claim sources ({comp.evidence.length})</summary>
                    <ul className="mt-2 space-y-2">
                      {comp.evidence.map((e, index) => {
                        const url = publicSourceUrl(e.source_url);
                        return <li key={index} className="rounded border border-line p-2">
                          <strong className="text-ink">{e.field_name.replaceAll("_", " ")}</strong>
                          {" · "}{e.freshness || "unknown"}{e.retrieved_at ? ` · checked ${new Date(e.retrieved_at).toLocaleDateString()}` : " · date unavailable"}
                          {url && <a className="ml-2 text-brand underline" href={url} target="_blank" rel="noopener noreferrer">Source</a>}
                          {e.record_period && <p>Published {e.record_period}</p>}
                          {e.excerpt && <p className="mt-1">{e.excerpt}</p>}
                        </li>;
                      })}
                    </ul>
                  </details>
                )}

                {!!publishedContacts(comp).length && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    {publishedContacts(comp).map(c => (
                      <div key={c.contact_type + c.normalized_value} className="rounded border border-line bg-paper px-2 py-1 text-[11px]">
                        {c.contact_type}<BusinessContact contact={c}
                          conflicting={comp.evidence?.some(e => e.is_conflicting && e.field_name === "business_" + c.contact_type && e.field_value === c.normalized_value)} />
                      </div>
                    ))}
                  </div>
                )}

                {comp.registry_checks && comp.registry_checks.length > 0 && (
                  <div className="mt-2 space-y-1.5">
                    <div className="flex flex-wrap gap-2">
                      {comp.registry_checks.map((rc, idx) => {
                        const normalized = (rc.status || "").toLowerCase();
                        const label =
                          normalized === "verified"
                            ? "Verified"
                            : normalized === "unavailable" ||
                                normalized === "not_configured" ||
                                normalized === "restricted_manual"
                              ? "Unavailable / Source Not Configured"
                              : normalized === "unverified"
                                ? "Unverified"
                                : rc.status;
                        return (
                          <span
                            key={idx}
                            title={rc.limitations || undefined}
                            className="rounded border border-line bg-paper px-2 py-0.5 text-[11px] text-ink"
                          >
                            <strong>{rc.registry_type}:</strong> {label}
                            {rc.checked_at && (
                              <span className="ml-1 text-[10px] text-muted">
                                · checked {new Date(rc.checked_at).toLocaleDateString()}
                              </span>
                            )}
                            {publicSourceUrl(rc.source_url) && (
                              <a
                                href={publicSourceUrl(rc.source_url)!}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="ml-1.5 inline-flex items-center gap-0.5 text-[10px] font-medium text-brand underline"
                              >
                                Source <ExternalLink className="h-2.5 w-2.5" />
                              </a>
                            )}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}
              </article>
            ))
          )}
        </div>
      )}
      </div>
      {tabs.findIndex(tab => tab.id === activeTab) < tabs.length - 1 && (
        <div className="mt-4 flex justify-end border-t border-line pt-3">
          <button type="button" className="btn-secondary px-3 py-2"
            onClick={() => {
              const next = tabs[tabs.findIndex(tab => tab.id === activeTab) + 1];
              if (!next) return;
              setActiveTab(next.id);
              document.getElementById(`${tabGroupId}-tab-${next.id}`)?.focus();
            }}>
            Next: {tabs[tabs.findIndex(tab => tab.id === activeTab) + 1].label}
          </button>
        </div>
      )}
    </section>
  );
}
