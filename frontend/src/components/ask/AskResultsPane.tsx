"use client";

import React, { useEffect, useState } from "react";
import {
  Activity,
  Search,
  Globe,
  Bell,
  Table2,
  Building2,
  Download,
  CheckCircle2,
  Pause,
  Play,
  Trash2,
  AlertTriangle,
  ExternalLink,
  Mail,
} from "lucide-react";
import { ApiClientError, apiFetch, getStoredTokens } from "@/lib/api";
import { API_ORIGIN, askApi } from "@/lib/ask-api";
import type {
  AskAgentEvent,
  AskJob,
  AskJobResults,
  BrowserSession,
  DatasetDefinition,
  DiscoveredCompany,
  MonitorRule,
  MonitorRun,
} from "@/lib/ask-types";

export type AskResultTab =
  | "events"
  | "search_fetch"
  | "browser"
  | "monitors"
  | "datasets"
  | "leads";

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
  onSelectMonitorRuns,
  datasets,
  activeDataset,
  onSelectDataset,
  onFetchUrlFromSearch,
  onRefreshMonitors,
  onRefreshDatasets,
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
  onSelectMonitorRuns: (ruleId: string) => void;
  datasets: DatasetDefinition[];
  activeDataset: DatasetDefinition | null;
  onSelectDataset: (datasetId: string) => void;
  onFetchUrlFromSearch: (url: string) => void;
  onRefreshMonitors: () => void;
  onRefreshDatasets: () => void;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  const [browserActionUrl, setBrowserActionUrl] = useState("");
  const [browserSelector, setBrowserSelector] = useState("");
  const [browserScreenshotSrc, setBrowserScreenshotSrc] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;

    const loadScreenshot = async () => {
      if (!browserSession?.screenshot_url) {
        setBrowserScreenshotSrc(null);
        return;
      }

      const resolveUrl = (url: string) =>
        url.startsWith("http") ? url : `${API_ORIGIN}${url}`;
      const { accessToken } = getStoredTokens();
      const headers = accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined;

      try {
        let currentUrl = resolveUrl(browserSession.screenshot_url);
        let response = await fetch(currentUrl, { headers });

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
          currentUrl = resolveUrl(refreshed.screenshot_url);
          response = await fetch(currentUrl, { headers });
        }

        if (!response.ok) throw new Error(`Browser preview unavailable (${response.status})`);
        const blob = await response.blob();
        objectUrl = URL.createObjectURL(blob);
        if (!cancelled) setBrowserScreenshotSrc(objectUrl);
      } catch {
        if (!cancelled) setBrowserScreenshotSrc(null);
      }
    };

    void loadScreenshot();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [browserSession?.id, browserSession?.screenshot_url, setBrowserSession]);

  const tabs: Array<{ id: AskResultTab; label: string; icon: React.ReactNode }> = [
    { id: "events", label: "Plan & Events", icon: <Activity className="h-3.5 w-3.5" /> },
    { id: "search_fetch", label: "Search & Fetch", icon: <Search className="h-3.5 w-3.5" /> },
    { id: "browser", label: "Browser", icon: <Globe className="h-3.5 w-3.5" /> },
    { id: "monitors", label: `Monitors (${monitors.length})`, icon: <Bell className="h-3.5 w-3.5" /> },
    { id: "datasets", label: `Datasets (${datasets.length})`, icon: <Table2 className="h-3.5 w-3.5" /> },
    {
      id: "leads",
      label: `Leads (${results?.discovered_companies?.length || 0})`,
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
  ]).size;
  const missingFieldCounts = discoveredCompanies.reduce<Record<string, number>>((counts, company) => {
    const hasEmail = company.contacts?.some((contact) => contact.contact_type === "email");
    const hasPhone = company.contacts?.some((contact) => contact.contact_type === "phone");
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
      const { accessToken } = getStoredTokens();
      const res = await fetch(askApi.exportDatasetUrl(datasetId, format), {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `ask-dataset-${datasetId.slice(0, 8)}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      onError(err);
    }
  };

  const handleDownloadResearchPdf = async () => {
    if (!activeJob?.id) return;
    try {
      const { accessToken } = getStoredTokens();
      const res = await fetch(askApi.reportUrl(activeJob.id), {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error(`PDF export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `ask-report-${activeJob.id.slice(0, 8)}.pdf`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      onError(err);
    }
  };

  const handleGenerateOutreach = async (company: DiscoveredCompany) => {
    const emailContact = company.contacts?.find((c) => c.contact_type === "email")?.normalized_value;
    if (!emailContact) {
      onNotice(`No published business email found for ${company.legal_name}; cannot draft email without contact evidence.`);
      return;
    }
    try {
      await apiFetch("/trade-ai/outreach-drafts", {
        method: "POST",
        body: JSON.stringify({
          recipient_company: company.legal_name,
          recipient_contact: emailContact,
          channel: "email",
          consent_basis: "Published official business inquiry contact from ASK evidence",
          opt_in_verified: true,
          product_name: (company.categories_json && company.categories_json[0]) || "Agricultural Commodities",
          hs_code: (company.hs_codes_json && company.hs_codes_json[0]) || "100630",
          is_bulk: false,
        }),
      });
      onNotice(`Approval-gated outreach draft created for ${company.legal_name}. Review in Trade Intel before sending.`);
    } catch (err) {
      onError(err);
    }
  };

  return (
    <section aria-label="ASK live workspace results" className="panel flex flex-col p-4 sm:p-5">
      {hasResearchOutput && (
        <div className="mb-4 rounded-lg border border-[#b7cbb3] bg-[#edf5e9] p-3.5 text-xs text-[#254b35]">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                <h2 className="text-sm font-semibold">Research snapshot</h2>
                {activeJob && (
                  <span className="rounded bg-white/70 px-2 py-0.5 text-[10px] font-semibold uppercase">
                    {activeJob.status}
                  </span>
                )}
              </div>
              <p className="mt-1 text-[11px] text-[#4b5548]">
                Results stay visible here while you move between Leads, sources, Browser, datasets, and Monitor history.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {discoveredCompanies.length > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("leads")}
                  className="rounded-md border border-[#254b35] bg-[#254b35] px-2.5 py-1.5 text-[11px] font-semibold text-white"
                >
                  Review leads
                </button>
              )}
              {searchResults.length > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("search_fetch")}
                  className="rounded-md border border-[#9fbea0] bg-white/70 px-2.5 py-1.5 text-[11px] font-semibold"
                >
                  Review sources
                </button>
              )}
              {activeJob && ["completed", "partial"].includes(activeJob.status) && (
                <button
                  type="button"
                  onClick={() => void handleDownloadResearchPdf()}
                  className="rounded-md border border-[#9fbea0] bg-white/70 px-2.5 py-1.5 text-[11px] font-semibold"
                >
                  Download report
                </button>
              )}
            </div>
          </div>

          <div className="mt-3 grid gap-2 sm:grid-cols-4">
            <div className="rounded-md border border-[#c9ddc5] bg-white/55 px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-[#687363]">Leads found</p>
              <p className="mt-0.5 text-base font-semibold">{discoveredCompanies.length}</p>
            </div>
            <div className="rounded-md border border-[#c9ddc5] bg-white/55 px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-[#687363]">Sources</p>
              <p className="mt-0.5 text-base font-semibold">{sourceCount}</p>
            </div>
            <div className="rounded-md border border-[#c9ddc5] bg-white/55 px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-[#687363]">Search / fetched</p>
              <p className="mt-0.5 text-base font-semibold">{searchResults.length} / {fetchedResults.length}</p>
            </div>
            <div className="rounded-md border border-[#c9ddc5] bg-white/55 px-2.5 py-2">
              <p className="text-[10px] uppercase tracking-wide text-[#687363]">Missing / restricted</p>
              <p className="mt-0.5 truncate text-[11px] font-semibold" title={missingSummary || "None recorded"}>
                {missingSummary || "None recorded"}
              </p>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-start gap-2 rounded-md border border-[#ead7b5] bg-[#fff8e8] px-2.5 py-2 text-[11px] text-[#76551f]">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <p>
              <span className="font-semibold">Next actions:</span>{" "}
              {discoveredCompanies.length > 0
                ? "review lead evidence and buyer intent, then create approval-gated outreach drafts only for suitable contacts"
                : searchResults.length > 0
                ? "review the source pages and fetch permitted company pages to turn public evidence into leads"
                : "run Research with a specific commodity and customer count to discover evidence-backed leads"}
              {missingSummary ? "; resolve missing fields through permitted verification or manual evidence review." : "."}
            </p>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="mb-4 flex flex-wrap gap-1.5 border-b border-[#dedfd4] pb-3" role="tablist">
        {tabs.map((t) => {
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(t.id)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                active
                  ? "border-[#254b35] bg-[#dce9d8] text-[#254b35]"
                  : "border-[#dedfd4] bg-[#fffefa] text-[#4b5548] hover:bg-[#f1f0e8]"
              }`}
            >
              {t.icon}
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Tab 1: Plan & Events */}
      {activeTab === "events" && (
        <div className="space-y-4 text-xs">
          {activeJob ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
              <div>
                <span className="font-semibold text-[#20291f]">
                  Job {activeJob.id.slice(0, 8)} · {activeJob.mode.toUpperCase()}
                </span>
                <span className="ml-2 rounded bg-[#dce9d8] px-2 py-0.5 font-semibold uppercase text-[#254b35]">
                  {activeJob.status}
                </span>
              </div>
              <span className="text-[11px] text-[#4b5548]">
                Provider: {activeJob.provider_used || "local-first"}
              </span>
            </div>
          ) : (
            <p className="text-[#4b5548]">
              Submit a goal in the composer to view the factual plan and live SSE tool events.
            </p>
          )}

          {events.length > 0 && (
            <div className="space-y-2">
              <h3 className="font-semibold text-[#20291f]">Execution Timeline ({events.length})</h3>
              <ol className="space-y-1.5">
                {events.map((ev, idx) => (
                  <li
                    key={`${ev.seq}-${idx}`}
                    className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] px-3 py-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold uppercase text-[#254b35]">
                        #{ev.seq} {ev.event_type}
                      </span>
                      {ev.created_at && (
                        <span className="text-[10px] text-[#737c6d]">
                          {new Date(ev.created_at).toLocaleTimeString()}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-[#20291f]">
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

          {(results?.answer_markdown || results?.report_markdown) && (
            <div className="rounded-lg border border-[#dedfd4] bg-[#fffefa] p-4">
              <div className="flex items-center justify-between gap-3">
                <h3 className="text-sm font-semibold text-[#20291f]">Cited Research Summary</h3>
                <button
                  type="button"
                  onClick={() => void handleDownloadResearchPdf()}
                  aria-label="Download research report PDF"
                  title="Download research report PDF"
                  className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                  disabled={!activeJob || !["completed", "partial"].includes(activeJob.status)}
                >
                  <Download className="h-3 w-3" /> Download research report
                </button>
              </div>
              <pre className="mt-2 whitespace-pre-wrap font-sans text-xs leading-relaxed text-[#20291f]">
                {results.answer_markdown || results.report_markdown}
              </pre>
              {results.limitations && results.limitations.length > 0 && (
                <div className="mt-3 rounded border border-[#e5d0aa] bg-[#f6ead4] p-2.5 text-[11px] text-[#83561a]">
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
          <div>
            <h3 className="font-semibold text-[#20291f]">
              Search Results ({results?.search_results?.length || 0})
            </h3>
            {!results?.search_results || results.search_results.length === 0 ? (
              <p className="mt-1 text-[#4b5548]">Run Search or Auto mode to inspect ranked agricultural sources.</p>
            ) : (
              <div className="mt-2 space-y-2">
                {results.search_results.map((item, idx) => (
                  <div key={idx} className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 font-semibold text-[#254b35] hover:underline"
                      >
                        {item.title || item.url}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                      <button
                        type="button"
                        onClick={() => onFetchUrlFromSearch(item.url)}
                        className="btn-secondary px-2.5 py-1 text-[11px]"
                      >
                        Fetch URL
                      </button>
                    </div>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-[#737c6d]">{item.url}</p>
                    {item.snippet && <p className="mt-1 text-[#4b5548]">{item.snippet}</p>}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <h3 className="font-semibold text-[#20291f]">
              Fetched Pages ({results?.fetch_results?.length || 0})
            </h3>
            {!results?.fetch_results || results.fetch_results.length === 0 ? (
              <p className="mt-1 text-[#4b5548]">Use Fetch mode or click Fetch URL on any search hit.</p>
            ) : (
              <div className="mt-2 space-y-2">
                {results.fetch_results.map((fr, idx) => (
                  <div key={idx} className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono font-semibold text-[#20291f]">{fr.url}</span>
                      <span className="rounded bg-[#fffefa] px-2 py-0.5 text-[11px]">
                        HTTP {fr.status ?? "err"}
                      </span>
                    </div>
                    {fr.error ? (
                      <p className="mt-1 text-[#a52d35]">{fr.error}</p>
                    ) : (
                      <pre className="mt-2 max-h-48 overflow-y-auto whitespace-pre-wrap rounded border border-[#dedfd4] bg-[#fffefa] p-2 font-sans text-[11px] text-[#20291f]">
                        {fr.content || "No text content extracted."}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Browser Preview */}
      {activeTab === "browser" && (
        <div className="space-y-3 text-xs">
          {!browserSession ? (
            <p className="text-[#4b5548]">
              Select Browser mode and run with a permitted public URL to start an isolated Playwright Chromium session.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
                <div>
                  <span className="font-semibold text-[#20291f]">Session {browserSession.id.slice(0, 8)}</span>
                  <span className="ml-2 rounded bg-[#dce9d8] px-2 py-0.5 text-[11px] font-semibold uppercase text-[#254b35]">
                    {browserSession.status}
                  </span>
                  <p className="mt-0.5 font-mono text-[11px] text-[#4b5548]">
                    {browserSession.current_url || browserSession.start_url}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void askApi
                      .stopBrowserSession(browserSession.id)
                      .then((s) => setBrowserSession(s))
                      .catch(onError)
                  }
                  className="btn-secondary px-3 py-1.5 text-xs text-[#a52d35]"
                >
                  Stop Session
                </button>
              </div>

              <div className="grid gap-2 sm:grid-cols-4">
                <input
                  type="url"
                  placeholder="Navigate URL"
                  value={browserActionUrl}
                  onChange={(e) => setBrowserActionUrl(e.target.value)}
                  className="input-dark sm:col-span-2"
                />
                <input
                  type="text"
                  placeholder="CSS selector (click/extract)"
                  value={browserSelector}
                  onChange={(e) => setBrowserSelector(e.target.value)}
                  className="input-dark"
                />
                <div className="flex gap-1.5">
                  <button type="button" onClick={() => void handleBrowserAction("navigate")} className="btn-primary px-2.5 py-1.5 text-[11px]">
                    Go
                  </button>
                  <button type="button" onClick={() => void handleBrowserAction("scroll")} className="btn-secondary px-2.5 py-1.5 text-[11px]">
                    Scroll
                  </button>
                  <button type="button" onClick={() => void handleBrowserAction("extract")} className="btn-secondary px-2.5 py-1.5 text-[11px]">
                    Extract
                  </button>
                </div>
              </div>

              {browserScreenshotSrc && (
                <div className="overflow-hidden rounded-lg border border-[#dedfd4] bg-[#fffefa] p-2">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={browserScreenshotSrc}
                    alt="Isolated ASK browser preview"
                    className="max-h-72 w-full object-contain"
                  />
                </div>
              )}

              {browserSession.extracted_text && (
                <pre className="max-h-48 overflow-auto rounded border border-[#dedfd4] bg-[#f7f6f1] p-2.5 font-mono text-[11px]">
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
          {monitors.length === 0 ? (
            <p className="text-[#4b5548]">
              Use Monitor mode to watch a source or schedule recurring customer research that refreshes its tenant-owned dataset.
            </p>
          ) : (
            <div className="space-y-2">
              {monitors.map((m) => (
                <div key={m.id} className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <strong className="text-[#20291f]">{m.name}</strong>
                      <span className="ml-2 rounded bg-[#fffefa] px-2 py-0.5 text-[10px] uppercase">
                        {m.target_type === "rfq_watch" ? "customer research" : m.status}
                      </span>
                      <p className="mt-0.5 font-mono text-[11px] text-[#4b5548]">{m.target_value}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          void askApi
                            .runMonitorNow(m.id)
                            .then(() => {
                              onNotice(`Monitor "${m.name}" executed.`);
                              onSelectMonitorRuns(m.id);
                              onRefreshMonitors();
                            })
                            .catch(onError)
                        }
                        className="btn-primary px-2.5 py-1 text-[11px]"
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
                        onClick={() =>
                          void askApi.deleteMonitor(m.id).then(onRefreshMonitors).catch(onError)
                        }
                        className="btn-secondary px-2 py-1 text-[#a52d35]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {monitorRuns.length > 0 && (
            <div className="rounded-lg border border-[#dedfd4] bg-[#fffefa] p-3">
              <h4 className="font-semibold text-[#20291f]">Monitor Run Diffs</h4>
              <ul className="mt-2 space-y-1">
                {monitorRuns.map((r) => (
                  <li key={r.id} className="rounded bg-[#f7f6f1] px-2.5 py-1.5 text-[11px]">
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
          <div className="flex flex-wrap gap-2">
            {datasets.map((ds) => (
              <button
                key={ds.id}
                type="button"
                onClick={() => onSelectDataset(ds.id)}
                className={`rounded-lg border px-3 py-1.5 text-left ${
                  activeDataset?.id === ds.id
                    ? "border-[#254b35] bg-[#dce9d8] text-[#254b35]"
                    : "border-[#dedfd4] bg-[#f7f6f1] text-[#20291f]"
                }`}
              >
                <strong>{ds.name}</strong> ({ds.status})
              </button>
            ))}
          </div>

          {activeDataset ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-3">
                <div>
                  <strong className="text-[#20291f]">{activeDataset.name}</strong>
                  <p className="text-[11px] text-[#4b5548]">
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
                <div className="overflow-x-auto rounded-lg border border-[#dedfd4]">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b border-[#dedfd4] bg-[#f7f6f1] text-[#4b5548]">
                      <tr>
                        {activeDataset.schema_json.map((col) => (
                          <th key={col.name} className="px-2.5 py-2">{col.name}</th>
                        ))}
                        <th className="px-2.5 py-2">Review</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#dedfd4] bg-[#fffefa]">
                      {activeDataset.rows.map((row) => (
                        <tr key={row.id}>
                          {activeDataset.schema_json.map((col) => {
                            const val = row.row_data_json[col.name];
                            const prov = row.cell_provenance_json?.[col.name];
                            return (
                              <td key={col.name} className="px-2.5 py-2" title={prov?.source_url || prov?.reason || ""}>
                                {val != null && val !== "" ? String(val) : (
                                  <span className="italic text-[#737c6d]">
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
                            ) : (
                              <span className="text-[#254b35]">{row.approval_status}</span>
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
            <p className="text-[#4b5548]">
              Create or select a dataset to inspect structured rows, per-cell provenance, and CSV/XLSX/JSON exports.
            </p>
          )}
        </div>
      )}

      {/* Tab 6: Leads & Evidence */}
      {activeTab === "leads" && (
        <div className="space-y-3 text-xs">
          {!results?.discovered_companies || results.discovered_companies.length === 0 ? (
            <p className="text-[#4b5548]">
              Run Research or Auto mode to discover evidence-backed agricultural buyers and suppliers.
            </p>
          ) : (
            results.discovered_companies.map((comp) => (
              <article key={comp.id} className="rounded-lg border border-[#dedfd4] bg-[#f7f6f1] p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-semibold text-[#20291f]">{comp.legal_name}</h4>
                    <p className="text-[11px] text-[#4b5548]">
                      {[comp.city, comp.country_code].filter(Boolean).join(", ")} · {comp.company_type} ·{" "}
                      Activity: <strong>{comp.buyer_activity_status || "unknown"}</strong> ·{" "}
                      Verification: <strong>{comp.verification_state || "discovered"}</strong>
                    </p>
                    <p className="mt-1 text-[11px] text-[#687363]">
                      {comp.buyer_activity_status === "active"
                        ? "Active intent evidence found in a live sourcing, RFQ, procurement, or buying-requirement statement."
                        : "Buyer intent not confirmed; product or import relevance alone does not mean this company wants your quantity."}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {comp.lead_score && (
                      <span className="rounded-full bg-[#dce9d8] px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#254b35]">
                        Lead Score {(comp.lead_score.overall_score * 100).toFixed(0)}%
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleGenerateOutreach(comp)}
                      className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    >
                      <Mail className="h-3 w-3" /> Draft Outreach
                    </button>
                  </div>
                </div>

                {comp.lead_score && (
                  <p className="mt-2 text-[11px] text-[#4b5548]">
                    Breakdown — Identity: {(comp.lead_score.identity_score * 100).toFixed(0)}% · Relevance:{" "}
                    {(comp.lead_score.product_relevance_score * 100).toFixed(0)}% · Contact:{" "}
                    {(comp.lead_score.contact_availability_score * 100).toFixed(0)}% · Activity:{" "}
                    {(comp.lead_score.activity_score * 100).toFixed(0)}% · Freshness:{" "}
                    {(comp.lead_score.freshness_score * 100).toFixed(0)}%
                  </p>
                )}

                {comp.evidence && comp.evidence.some((e) => e.is_conflicting) && (
                  <p className="mt-2 inline-flex items-center gap-1 rounded bg-[#f6ead4] px-2 py-1 text-[11px] text-[#83561a]">
                    <AlertTriangle className="h-3.5 w-3.5" /> Conflicting source observations preserved below
                  </p>
                )}

                {comp.contacts && comp.contacts.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    {comp.contacts.map((c, idx) => (
                      <span
                        key={idx}
                        className="rounded border border-[#dedfd4] bg-[#fffefa] px-2 py-0.5 text-[11px]"
                        title={c.notes || "Public contact observation; ownership and deliverability are not proven."}
                      >
                        {c.contact_type}: {c.normalized_value}
                        {c.contact_type === "email" && (
                          <span className="ml-1 text-[10px] text-[#687363]">
                            · domain {c.domain_matches_website === true ? "match" : c.domain_matches_website === false ? "differs" : "unknown"}
                            {c.mx_checked === true ? " · MX" : c.mx_checked === false ? " · no MX" : " · MX unknown"}
                          </span>
                        )}
                        {c.retrieved_at && (
                          <span className="ml-1 text-[10px] text-[#687363]">
                            · checked {new Date(c.retrieved_at).toLocaleDateString()}
                          </span>
                        )}
                      </span>
                    ))}
                  </div>
                )}

                {comp.registry_checks && comp.registry_checks.length > 0 && (
                  <div className="mt-2 space-y-2">
                    <div className="flex flex-wrap gap-2">
                      {comp.registry_checks.map((rc, idx) => (
                        <span key={idx} className="rounded border border-[#dedfd4] bg-[#fffefa] px-2 py-0.5 text-[11px]">
                          {rc.registry_type}: {rc.status}
                        </span>
                      ))}
                    </div>
                    {comp.registry_checks.some((rc) => rc.status === "restricted_manual") && (
                      <div className="flex flex-wrap items-center gap-2 rounded border border-[#ead7b5] bg-[#fff8e8] px-2 py-1.5 text-[11px] text-[#76551f]">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                        <span>
                          Official registry access is restricted for this record. It is not marked verified; submit permitted evidence for review in the{" "}
                          <a href="/verification" className="font-semibold underline underline-offset-2">
                            verification vault
                          </a>
                          .
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </article>
            ))
          )}
        </div>
      )}
    </section>
  );
}
