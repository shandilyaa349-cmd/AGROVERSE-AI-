"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { BarChart3, BookOpen, Download, FileText, Globe2, Search, ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { askApi, subscribeJobEvents } from "@/lib/ask-api";
import { createAskEventBatcher, mergeAskEvents } from "@/lib/ask-event-batch";
import type { AskAgentEvent, AskJob } from "@/lib/ask-types";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import { commodityDescription, commodityName, countryName } from "@/lib/i18n";
import { AG_CATEGORIES, COMMON_COUNTRIES } from "@/lib/constants";
import { INITIAL_MARKET_SCOPE, marketQuery, safeMarketUrl } from "@/lib/market-workspace";
import type { MarketEntry, MarketResearch, MarketRow, MarketScope, MarketView } from "@/lib/market-workspace";
import { AskJobProgress } from "@/components/ask/AskJobProgress";
import { AskMessageContent } from "@/components/ask/AskMessageContent";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import TradeIntelTools from "@/components/TradeIntelTools";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";

const commodities: Record<string, string> = {
  "": "All agriculture", basmati: "Basmati rice", rice: "Rice", wheat: "Wheat", turmeric: "Turmeric",
  ...Object.fromEntries(AG_CATEGORIES.map((category) => ["category_" + category.slug, category.name])),
};
const codes: Record<string, string> = { basmati: "100630", rice: "1006", wheat: "1001", turmeric: "091030" };
const previewCountries = new Set(["IN", "AE", "US", "GB", "CN", "SG", "SA", "DE", "NL", "JP"]);
const country = (code: string) => COMMON_COUNTRIES.find((item) => item.code === code)?.name || code || "All countries";
const date = (value?: string | null) => value && !Number.isNaN(Date.parse(value))
  ? new Date(value).toLocaleDateString() : "Not available";
const money = (value?: number | null) => value == null ? "Not available"
  : new Intl.NumberFormat("en", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
const sessionKey = (org: string) => "agroverse:market-research:" + org;

function SourceLink({ url, children }: { url?: string; children: React.ReactNode }) {
  const href = safeMarketUrl(url);
  return href ? <a className="market-link" href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children} (link unavailable)</span>;
}

function Trend({ rows }: { rows: MarketRow[] }) {
  // A series must share reporter, partner, flow, HS and source. Never sum mirrored reports.
  const series = new Map<string, Map<number, MarketRow>>();
  for (const row of rows) {
    if (row.month || row.value_usd == null || row.is_demo) continue;
    const key = [row.source_id, row.hs_code, row.reporter, row.partner, row.flow].join("|");
    if (!series.has(key)) series.set(key, new Map());
    const years = series.get(key)!;
    if (!years.has(row.year) || Date.parse(row.retrieved_at) > Date.parse(years.get(row.year)!.retrieved_at)) {
      years.set(row.year, row);
    }
  }
  const groups = [...series.entries()].filter(([, years]) => years.size > 1).slice(0, 6);
  if (!groups.length) return <p className="market-muted">At least two annual, non-demo observations from the same source and trade direction are needed for a trend.</p>;
  return <div className="market-trends">{groups.map(([key, years]) => {
    const points = [...years.values()].sort((a, b) => a.year - b.year);
    const max = Math.max(...points.map((p) => p.value_usd || 0), 1);
    const first = points[0];
    return <figure key={key} className="market-chart">
      <figcaption><strong>{country(first.reporter)} → {country(first.partner)} · {first.flow}</strong>
        <span>{first.source} · HS {first.hs_code} · USD</span></figcaption>
      <ul>{points.map((p) => <li key={p.year}>
        <span>{p.year}</span><span className="market-bar-track" aria-hidden="true">
          <span className="market-bar" style={{ width: (100 * (p.value_usd || 0) / max) + "%" }} />
        </span><span>{money(p.value_usd)}</span>
      </li>)}</ul>
    </figure>;
  })}</div>;
}

export default function TradeIntelligencePage() {
  const aiSelection = useAISelection();
  const { t, locale } = useI18n();
  const { isAuthenticated, loading: authLoading, org, canBuy } = useAuth();
  const [form, setForm] = useState<MarketScope>(INITIAL_MARKET_SCOPE);
  const [scope, setScope] = useState<MarketScope>(INITIAL_MARKET_SCOPE);
  const [view, setView] = useState<MarketView | null>(null);
  const [entries, setEntries] = useState<MarketEntry[]>([]);
  const [selected, setSelected] = useState<MarketEntry | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);
  const [year, setYear] = useState(String(new Date().getFullYear() - 1));
  const [question, setQuestion] = useState("");
  const [followup, setFollowup] = useState("");
  const [job, setJob] = useState<AskJob | null>(null);
  const [results, setResults] = useState<MarketResearch | null>(null);
  const [events, setEvents] = useState<AskAgentEvent[]>([]);
  const [conversation, setConversation] = useState("");
  const [researchScope, setResearchScope] = useState<MarketScope | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const [researchError, setResearchError] = useState<unknown>(null);
  const [reviewed, setReviewed] = useState<Record<string, boolean>>({});
  const orgId = org?.id;

  useEffect(() => {
    const openOutreach = () => {
      if (window.location.hash === "#outreach-drafts") setAdvanced(true);
    };
    openOutreach();
    window.addEventListener("hashchange", openOutreach);
    return () => window.removeEventListener("hashchange", openOutreach);
  }, []);

  const refreshEntries = useCallback(async () => {
    setEntries(await apiFetch<MarketEntry[]>("/market-workspace/entries"));
  }, []);

  useEffect(() => {
    if (!isAuthenticated || !orgId) return;
    const controller = new AbortController();
    Promise.resolve().then(() => {
      if (controller.signal.aborted) return;
      setLoading(true); setView(null); setError(null);
      return apiFetch<MarketView>("/market-workspace?" + marketQuery(scope), { signal: controller.signal });
    })
      .then((data) => {
        if (!data) return;
        if (!Array.isArray(data.rows) || !Array.isArray(data.compliance) || !data.filters) {
          throw new Error("Unexpected market data response. Please try again.");
        }
        if (!controller.signal.aborted) setView(data);
      })
      .catch((e) => { if (!controller.signal.aborted) setError(e); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [scope, reload, isAuthenticated, orgId]);

  useEffect(() => {
    if (!isAuthenticated || !orgId) return;
    let active = true;
    apiFetch<MarketEntry[]>("/market-workspace/entries")
      .then((data) => { if (active) setEntries(data); })
      .catch((e) => { if (active) setError(e); });
    try {
      const saved = JSON.parse(sessionStorage.getItem(sessionKey(orgId)) || "null");
      if (saved?.job && saved?.conversation && saved?.scope) {
        void askApi.getJob(saved.job).then((restored) => {
          if (!active) return;
          setJob(restored); setConversation(saved.conversation); setResearchScope(saved.scope);
          setScope(saved.scope); setForm(saved.scope);
        }).catch((e) => { if (active) setResearchError(e); });
      }
    } catch { /* Session storage is optional. */ }
    return () => { active = false; };
  }, [isAuthenticated, orgId]);

  const jobId = job?.id;
  const jobStatus = job?.status;
  const jobPending = jobStatus === "queued" || jobStatus === "running";
  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: number | undefined;
    let reconnectTimer: number | undefined;
    let finished = false;
    let lastSeq = 0;
    let retries = 0;
    let unsubscribe = () => {};
    const eventBatcher = createAskEventBatcher(batch => {
      if (active) setEvents(previous => mergeAskEvents(previous, batch));
    });
    const connect = () => {
      if (!active || finished) return;
      unsubscribe = subscribeJobEvents(jobId, lastSeq, (event) => {
        if (!active) return;
        lastSeq = Math.max(lastSeq, event.seq);
        retries = 0;
        eventBatcher.push(event);
      }, () => {
        if (active && !finished) {
          reconnectTimer = window.setTimeout(connect, Math.min(30000, 4000 * 2 ** Math.min(retries++, 3)));
        }
      });
    };
    connect();
    const update = async () => {
      try {
        const next = await askApi.getJob(jobId);
        if (!active) return;
        setJob(next); setResearchError(null);
        if (["completed", "partial", "failed", "cancelled"].includes(next.status)) {
          if (["completed", "partial"].includes(next.status)) {
            const data = await apiFetch<MarketResearch>("/market-workspace/research/" + jobId);
            if (active) setResults(data);
          }
          finished = true;
          window.clearTimeout(reconnectTimer);
          unsubscribe();
        }
      } catch (e) { if (active) setResearchError(e); }
      finally {
        // Schedule after the request completes to avoid overlapping slow polls.
        if (active && !finished) timer = window.setTimeout(() => { void update(); }, 4000);
      }
    };
    void update();
    return () => { active = false; eventBatcher.dispose(); window.clearTimeout(timer); window.clearTimeout(reconnectTimer); unsubscribe(); };
  }, [jobId]);

  const activeResearch = jobStatus === "queued" || jobStatus === "running";
  const matchingResearch = useMemo(() => researchScope && marketQuery(researchScope) === marketQuery(scope)
    ? job : null, [researchScope, scope, job]);
  const visibleResults = matchingResearch ? results : null;
  const selectedView = selected?.kind === "report" ? selected.data : null;
  const displayed = selectedView || view;
  const displayedScope = displayed?.filters || scope;
  const lane = country(displayedScope.origin) + " → " + country(displayedScope.destination);
  const commodityLabel = commodities[displayedScope.commodity] || displayedScope.commodity || "Agriculture";
  const rfqHref = "/rfqs?" + new URLSearchParams({
    compose: "1", title: commodityLabel + " sourcing requirement",
    category: displayedScope.commodity === "basmati" ? "rice" : displayedScope.commodity === "wheat" ? "grains"
      : displayedScope.commodity === "turmeric" ? "spices" : displayedScope.commodity.replace(/^category_/, ""),
    hs_code: displayedScope.hs, origin: displayedScope.origin, destination: displayedScope.destination,
  }).toString();
  const supplierHref = "/suppliers?" + new URLSearchParams({
    q: commodityLabel, country: displayedScope.origin, hs_code: displayedScope.hs,
  }).toString();

  function apply(e: React.FormEvent) {
    e.preventDefault(); setSelected(null); setNotice(""); setScope({ ...form });
  }

  async function action(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(null); setNotice("");
    try { await fn(); } catch (e) { setError(e); } finally { setBusy(false); }
  }

  async function save(kind: "lane" | "report") {
    await action(async () => {
      const current = displayedScope;
      const saved = await apiFetch<{ id: string }>("/market-workspace/entries", {
        method: "POST", body: JSON.stringify({
          kind, title: (kind === "lane" ? "Trade lane · " : "Market report · ") + commodityLabel + " · " + lane,
          scope: current, job_id: kind === "report" && matchingResearch &&
            ["completed", "partial"].includes(matchingResearch.status) ? matchingResearch.id : null,
        }),
      });
      await refreshEntries();
      setNotice(kind === "lane" ? "Trade lane saved to your organization." : "Report saved to your organization.");
      if (kind === "report") {
        const list = await apiFetch<MarketEntry[]>("/market-workspace/entries");
        setEntries(list); setSelected(list.find((entry) => entry.id === saved.id) || null);
      }
    });
  }

  async function preview() {
    await action(async () => {
      const res = await apiFetch<{ count: number; status: string }>("/market-workspace/preview", {
        method: "POST", body: JSON.stringify({ scope, year: Number(year) }),
      });
      setSelected(null); setReload((n) => n + 1);
      setNotice(res.count ? "Public preview loaded for " + year + "." : "The public preview returned no matching records.");
    });
  }

  async function research(text: string, isFollowup: boolean) {
    if (!text.trim() || activeResearch || !orgId || !aiSelection.ready) return;
    await action(async () => {
      const current = isFollowup && researchScope ? researchScope : scope;
      const conv = isFollowup && conversation ? conversation : (await askApi.createConversation({
        title: "Market research · " + (commodities[current.commodity] || current.commodity || "Agriculture"),
        default_mode: "research",
      })).id;
      const prompt = text.trim() + " Scope: " + (commodities[current.commodity] || current.commodity || "agriculture")
        + ", HS " + (current.hs || "unspecified") + ", origin " + country(current.origin)
        + ", destination " + country(current.destination)
        + ". Separate findings, evidence, limitations and next actions. Cite official sources and dates.";
      const response = await askApi.sendMessage(conv, {
        content: prompt, mode: "research", depth: "standard", max_records: 12,
        filters: { commodity: current.commodity, hs_code: current.hs, origin_country: current.origin,
          country: current.destination },
        budget: { max_records: 12, max_fetch_urls: 6, max_time_seconds: 90, max_llm_tokens: 800 },
        extra_params: {
          policy_mode: "local_only", market_workspace: true, ...aiSelection.params,
          ...(current.origin === "IN" && current.destination === "AE" ? {
            allowed_domains: ["apeda.gov.in", "dgft.gov.in", "icp.gov.ae", "uaelegislation.gov.ae", "dm.gov.ae", "un.org"],
          } : {}),
        },
      });
      setJob(response.job); setConversation(conv); setResearchScope(current);
      aiSelection.setConsent(false);
      setResults(null); setEvents([]); setResearchError(null); setFollowup("");
      if (!isFollowup) { setSelected(null); setQuestion(""); }
      try { sessionStorage.setItem(sessionKey(orgId), JSON.stringify({ job: response.job.id, conversation: conv, scope: current })); }
      catch { /* Research remains available through ASK history. */ }
    });
  }

  async function exportSaved(entry: MarketEntry, format: "pdf" | "csv") {
    await action(async () => {
      const blob = await apiFetch<Blob>("/market-workspace/entries/" + entry.id + "/export?format=" + format,
        { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = "market-report-" + entry.id + "." + format;
      link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    });
  }

  const safePreview = scope.hs.length === 6 && previewCountries.has(scope.origin)
    && previewCountries.has(scope.destination) && scope.origin !== scope.destination;
  const citations = visibleResults?.citations || [];

  return <div className="market-page">
    <header className="market-hero">
      <div className="market-eyebrow"><Globe2 size={17} aria-hidden="true" /> Trade intelligence</div>
      <h1>{t("Agricultural market research")}</h1>
      <p>Explore reported trade flows, review official requirements and prepare your next sourcing decision.</p>
      <Link className="btn-secondary" href="/trade-intelligence/data">Open agricultural data workspace</Link>
      {isAuthenticated && <Link className="btn-primary" href="/trade-intelligence/opportunities">Explore global trade opportunities</Link>}
      {isAuthenticated && <Link className="btn-secondary" href={"/ai-workspace?" + new URLSearchParams({
        agent: "builtin:trade_intelligence", commodity: commodities[form.commodity] || form.commodity,
        origin: form.origin, destination: form.destination,
      }).toString()}>Run trade intelligence agent</Link>}
    </header>

    {authLoading ? <LoadingSkeleton label="Checking your session" /> : !isAuthenticated ? (
      <EmptyState title="Open your research workspace" description="Sign in to explore sourced statistics and save reports within your organization."
        action={<Link className="btn-primary" href="/auth/login?next=%2Ftrade-intelligence">Sign in</Link>} />
    ) : <>
      <form className="market-panel" onSubmit={apply}>
        <div className="market-section-title"><Search size={18} aria-hidden="true" /><h2>{t("Define your market")}</h2></div>
        <div className="market-filters">
          <label>{t("Commodity")}<select className="input-dark" value={form.commodity} onChange={(e) => {
            const commodity = e.target.value; setForm({ ...form, commodity, hs: codes[commodity] || "" });
          }}>{Object.entries(commodities).map(([value, label]) => <option key={value} value={value}>{commodityName(value, locale) || label}</option>)}</select></label>
          <label>{t("HS code")}<input className="input-dark font-mono" value={form.hs} pattern="[0-9]{4,10}" maxLength={10}
            required={["basmati", "rice", "wheat", "turmeric"].includes(form.commodity)}
            placeholder="All codes" onChange={(e) => setForm({ ...form, hs: e.target.value.trim() })} /></label>
          {(["origin", "destination"] as const).map((field) => <label key={field}>{field === "origin" ? t("Origin country") : t("Destination country")}
            <select className="input-dark" value={form[field]} onChange={(e) => setForm({ ...form, [field]: e.target.value })}>
              <option value="">All countries</option>{COMMON_COUNTRIES.map((c) => <option key={c.code} value={c.code}>{countryName(c.code, locale)}</option>)}
            </select></label>)}
        </div>
        {commodityDescription(form.commodity, locale) && <p className="market-muted">{commodityDescription(form.commodity, locale)}</p>}
        <div className="market-actions">
          <button className="btn-primary" type="submit">Apply filters</button>
          <button className="btn-secondary" type="button" disabled={busy} onClick={() => void save("lane")}>Save current lane</button>
          <label className="market-check"><input type="checkbox" checked={form.include_demo}
            onChange={(e) => setForm({ ...form, include_demo: e.target.checked })} /> Include labeled demo records</label>
        </div>
        {form.commodity === "basmati" && <p className="market-muted">HS 100630 covers milled rice broadly. Basmati-specific conclusions require a more detailed source.</p>}
      </form>

      {error ? <ErrorBanner error={error} onRetry={() => setReload((n) => n + 1)} /> : null}
      {notice && <p className="market-notice" role="status">{notice}</p>}
      {selected && <div className="market-notice">
        Viewing saved {selected.kind} · {selected.title}{" "}
        <button className="market-link" type="button" onClick={() => setSelected(null)}>Return to current market</button>
      </div>}
      <div className="market-grid">
        <section className="market-panel market-wide">
          <div className="market-section-title"><BarChart3 size={19} aria-hidden="true" /><h2>{t("Trade statistics")}</h2></div>
          <p className="market-muted">{commodityLabel} · {lane} · Published observations</p>
          {loading && !selectedView ? <LoadingSkeleton rows={2} label="Loading market statistics" /> : displayed ? <>
            <Trend rows={displayed.rows} />
            {displayed.rows.length ? <div className="market-table-wrap"><table>
              <caption>Reported values and quantities by source. Import and export reports may differ.</caption>
              <thead><tr><th>Reporting period</th><th>Flow</th><th>Value (USD)</th><th>Quantity</th><th>Source</th></tr></thead>
              <tbody>{displayed.rows.map((row, i) => <tr key={row.id + "-" + i}>
                <td>{row.year}{row.month ? "-" + String(row.month).padStart(2, "0") : " · annual"}</td>
                <td>{country(row.reporter)} → {country(row.partner)}<br /><small>{row.flow} · HS {row.hs_code}</small></td>
                <td>{money(row.value_usd)}</td><td>{row.quantity == null ? "Not available" : row.quantity.toLocaleString() + " " + (row.unit || "(unit unknown)")}</td>
                <td><SourceLink url={row.source_url}>{row.source}</SourceLink>
                  <small>Retrieved {date(row.retrieved_at)} · {row.dataset_id}</small>
                  {row.published_at && <small>Published {date(row.published_at)}</small>}
                  {row.is_demo && <strong className="market-demo">Demo data</strong>}</td>
              </tr>)}</tbody>
            </table></div> : <EmptyState title="No matching statistics" description="No sourced records match this scope. Try broader filters or request a public preview." />}
          </> : null}
          {!selected && <div className="market-preview">
            <label>Preview year<input className="input-dark" type="number" min="1960" max={new Date().getFullYear()}
              value={year} onChange={(e) => setYear(e.target.value)} /></label>
            <button type="button" className="btn-secondary" disabled={busy || !safePreview || !/^\d{4}$/.test(year)}
              onClick={() => void preview()}>Load free UN Comtrade preview</button>
            <small>Public annual exports only. Supported corridors include India and UAE. Availability varies by year.</small>
          </div>}
        </section>

        <section className="market-panel">
          <div className="market-section-title"><ShieldCheck size={19} aria-hidden="true" /><h2>{t("Official requirements")}</h2></div>
          <p className="market-muted">Jurisdiction-specific references for manual review.</p>
          {displayed?.compliance.length ? <ul className="market-reference-list">{displayed.compliance.map((ref) =>
            <li key={ref.title}><strong>{ref.title}</strong><span className="market-tag">{ref.jurisdiction} · Manual review</span>
              <p>{ref.note}</p><SourceLink url={ref.url}>Official source</SourceLink>
              <small>Reference checked {date(ref.checked_at)}{ref.published_at ? " · Published " + date(ref.published_at) : ""}</small>
              {ref.documents?.length ? <fieldset className="market-checklist">
                <legend>Documents to review</legend>
                {ref.documents.map((document) => {
                  const key = marketQuery(displayedScope) + "|" + document;
                  return <label className="market-check" key={key}><input type="checkbox" checked={Boolean(reviewed[key])}
                    onChange={(e) => setReviewed((old) => ({ ...old, [key]: e.target.checked }))} /> {document}</label>;
                })}
                <small>Personal review marks for this session only.</small>
              </fieldset> : null}
            </li>)}</ul> : <p className="market-muted">No scoped references are available. Consult the relevant authorities for both jurisdictions.</p>}
          <p className="market-disclaimer">{displayed?.disclaimer || "Confirm current rules with the relevant authorities and a qualified trade professional."}</p>
        </section>

        <section className="market-panel">
          <div className="market-section-title"><Globe2 size={19} aria-hidden="true" /><h2>Trade lane</h2></div>
          <h3>{lane}</h3><p className="market-muted">{commodityLabel} · HS {displayedScope.hs || "not specified"}</p>
          <dl className="market-lane-details">
            <div><dt>Origin jurisdiction</dt><dd>{country(displayedScope.origin)}</dd></div>
            <div><dt>Destination jurisdiction</dt><dd>{country(displayedScope.destination)}</dd></div>
          </dl>
          <p>Review source coverage and verify shipment-specific requirements before contacting suppliers.</p>
          <div className="market-actions">
            <Link className="btn-secondary" href={supplierHref}>Open supplier search</Link>
            {canBuy && <Link className="btn-primary" href={rfqHref}>Prepare RFQ</Link>}
          </div>
        </section>

        <section className="market-panel market-wide">
          <div className="market-section-title"><BookOpen size={19} aria-hidden="true" /><h2>{t("AI market research")}</h2></div>
          {!selectedView && <>
          <p className="market-muted">ASK uses bounded research jobs. Findings depend on available sources and may be incomplete.</p>
          <form onSubmit={(e) => { e.preventDefault(); void research(question, false); }}>
            <label>Research question<textarea className="input-dark" value={question} maxLength={3200}
              placeholder="What should I verify before exporting Indian basmati rice to the UAE?"
              onChange={(e) => setQuestion(e.target.value)} /></label>
            <AIModelSelector state={aiSelection} />
            <div className="market-actions"><button type="submit" className="btn-primary" disabled={busy || activeResearch || !question.trim() || !aiSelection.ready}>Run research</button></div>
          </form>
          {job && <div className="market-research">
            <AskJobProgress job={job} events={events} />
            {activeResearch && <button className="btn-secondary" type="button" onClick={() => void action(async () => {
              setJob(await askApi.cancelJob(job.id));
            })}>Cancel research</button>}
            {["failed", "cancelled"].includes(job.status) && <button className="btn-secondary" type="button" onClick={() => void action(async () => {
              setJob(await askApi.retryJob(job.id)); setEvents([]); setResults(null);
            })}>Retry research</button>}
            {researchError ? <ErrorBanner error={researchError} onRetry={() => window.location.reload()} /> : null}
            {!matchingResearch && <p className="market-muted">This research belongs to a different market scope.</p>}
            {visibleResults && <>
              <h3>Findings and interpretation</h3>
              {visibleResults.answer ? <AskMessageContent message={{
                id: "market-answer", conversation_id: conversation, role: "assistant",
                content: visibleResults.answer,
                citations_json: citations.map((c) => ({ ...c, retrieved_at: c.retrieved_at || undefined })), created_at: "",
              }} onInspect={() => {}} onDownload={() => {}} /> : <p>No narrative answer was returned.</p>}
              <h3>Evidence</h3>
              {citations.length ? <ul className="market-reference-list">{citations.map((c, i) => <li key={i}>
                <SourceLink url={c.url}>{c.title || c.url || "Source"}</SourceLink>
                <small>{c.source_type === "search_result" ? "Search result only" : c.source_type === "fetched" ? "Fetched page" : "Recorded citation"} · Retrieved {date(c.retrieved_at)}</small>
              </li>)}</ul> : <p className="market-muted">No linked citations were returned. Treat the interpretation as unverified.</p>}
              <h3>Limitations</h3>
              {visibleResults.limitations?.length ? <ul className="market-list">{visibleResults.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
                : <p className="market-muted">No additional limitations were reported by ASK.</p>}
              <h3>Next actions</h3><p>Review the cited authorities and confirm requirements before preparing an RFQ.</p>
              <form onSubmit={(e) => { e.preventDefault(); void research(followup, true); }}>
                <label>Follow-up question<input className="input-dark" value={followup} maxLength={3200}
                  onChange={(e) => setFollowup(e.target.value)} /></label>
                <AIModelSelector state={aiSelection} />
                <button className="btn-secondary" disabled={busy || activeResearch || !followup.trim() || !aiSelection.ready}>Ask follow-up</button>
              </form>
            </>}
          </div>}
          <div className="market-actions"><button type="button" className="btn-primary" disabled={busy || jobPending || !displayed}
            onClick={() => void save("report")}><FileText size={16} aria-hidden="true" /> Save research report</button>
            <Link className="btn-secondary" href="/research-reports">Open Report Builder</Link></div>
          </>}
          {selectedView?.research && <div className="market-research">
            <h3>Saved research interpretation</h3>
            <p className="market-muted">{selectedView.research.goal} · {selectedView.research.provider || "Provider unavailable"}</p>
            <p className="whitespace-pre-wrap">{selectedView.research.answer || "No narrative was returned."}</p>
            <h3>Saved evidence</h3>
            <ul className="market-reference-list">{selectedView.research.citations.map((c, i) => <li key={i}>
              <SourceLink url={c.url}>{c.title}</SourceLink><small>{c.source_type} · Retrieved {date(c.retrieved_at)}</small>
            </li>)}</ul>
            <h3>Limitations</h3>
            {selectedView.research.limitations.length ? <ul className="market-list">{selectedView.research.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
              : <p className="market-muted">No additional limitations were recorded.</p>}
          </div>}
        </section>

        <section className="market-panel market-wide">
          <div className="market-section-title"><FileText size={19} aria-hidden="true" /><h2>Organization library</h2></div>
          {entries.length ? <ul className="market-reference-list">{entries.map((entry) => <li key={entry.id}>
            <strong>{entry.title}</strong><small>{entry.kind} · {date(entry.created_at)}</small>
            <div className="market-actions">
              <button type="button" className="btn-secondary" onClick={() => {
                setSelected(entry.kind === "report" ? entry : null);
                setScope(entry.data.filters); setForm(entry.data.filters);
                window.scrollTo({ top: 0, behavior: "instant" });
              }}>Open</button>
              {entry.kind === "report" && (["pdf", "csv"] as const).map((format) => <button key={format} type="button"
                className="btn-secondary" disabled={busy} onClick={() => void exportSaved(entry, format)}>
                <Download size={15} aria-hidden="true" /> {format.toUpperCase()}</button>)}
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => {
                if (window.confirm("Remove this saved entry from your organization?")) void action(async () => {
                  await apiFetch("/market-workspace/entries/" + entry.id, { method: "DELETE" });
                  if (selected?.id === entry.id) setSelected(null);
                  await refreshEntries(); setNotice("Saved entry removed.");
                });
              }}>Remove</button>
            </div>
          </li>)}</ul> : <p className="market-muted">Saved lanes and reports will appear here for your organization.</p>}
        </section>
      </div>
      <details className="market-panel" open={advanced} onToggle={(e) => setAdvanced(e.currentTarget.open)}>
        <summary>Existing trade tools and matching</summary>
        {advanced && <TradeIntelTools />}
      </details>
    </>}
  </div>;
}
