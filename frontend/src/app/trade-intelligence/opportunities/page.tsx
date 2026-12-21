"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";
import { apiFetch } from "@/lib/api";
import { askApi } from "@/lib/ask-api";
import type { AskJob } from "@/lib/ask-types";
import { useAuth } from "@/lib/auth";
import { safeMarketUrl, type MarketEntry, type MarketResearch, type MarketReference } from "@/lib/market-workspace";
import { saveWorkspaceRfqFields } from "@/lib/trade-draft";
import "./opportunities.css";

const TradeMap = dynamic(() => import("@/components/TradeOpportunityMap"), { ssr: false,
  loading: () => <p>Loading map…</p> });
const weights = { demand: 35, growth: 25, relationship: 20, freshness: 10, suppliers: 5, access: 5 };
const initial = { hs: "100630", origin: "IN", markets: ["AE", "GB"], year: new Date().getFullYear() - 1,
  include_demo: false, weights };
type Scope = typeof initial;
type Row = { id: string; reporter: string; partner: string; flow: string; year: number; value_usd: number | null;
  quantity: number | null; unit: string | null; source: string; source_id: string; source_url: string;
  dataset_id: string; retrieved_at: string; published_at?: string | null; hs_version: string | null; is_demo: boolean; is_estimate: boolean | null };
type Market = { country: string; score: number | null; factors: Record<string, number | null>;
  missing: string[]; observation: Row | null; previous: Row | null; reasons: string[]; guidance: MarketReference[];
  access?: Access | null };
type Access = { market: string; constraint_level: string; source_url: string; note: string; reviewed_on: string; current: boolean };
type Comparison = { markets: Market[]; year: number | null; cohort: { source_id: string; dataset_id: string;
  hs_version: string; is_demo: boolean } | null; limitations: string[] };
type Monitor = { id: string; hs: string; market: string; year: number; status: string; interval_hours: number;
  refresh_public: boolean; next_at: string; last_checked: string | null; last_error: string | null };
type Report = { id: string; title: string; created_at: string };
type Country = { code: string; name: string };
const money = (n: number | null | undefined) => n == null ? "Unavailable" :
  new Intl.NumberFormat("en", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(n);
const date = (s?: string | null) => s && !Number.isNaN(Date.parse(s)) ? new Date(s).toLocaleDateString() : "Unavailable";
function Source({ url, children }: { url?: string; children: React.ReactNode }) {
  const href = safeMarketUrl(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> : <span>{children} · link unavailable</span>;
}
function Evidence({ row }: { row: Row }) {
  return <small><Source url={row.source_url}>{row.source}</Source> · {row.year} · retrieved {date(row.retrieved_at)}
    {row.hs_version && " · " + row.hs_version}{row.is_demo && " · Synthetic sample"}
    {row.published_at && " · Published " + date(row.published_at)}
    {row.is_estimate == null && " · Estimate status not supplied"}</small>;
}

export default function OpportunityPage() {
  const { isAuthenticated, loading: authLoading, org } = useAuth();
  const ai = useAISelection();
  const [form, setForm] = useState<Scope>(initial);
  const [applied, setApplied] = useState<Scope>(initial);
  const [countries, setCountries] = useState<Country[]>([]);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [focus, setFocus] = useState("AE");
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [savedReport, setSavedReport] = useState<{ title: string; comparison: Comparison } | null>(null);
  const [lanes, setLanes] = useState<MarketEntry[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [flow, setFlow] = useState("all");
  const [refreshPartner, setRefreshPartner] = useState(false);
  const [publicMonitor, setPublicMonitor] = useState(false);
  const [intervalHours, setIntervalHours] = useState(168);
  const [canManageAccess, setCanManageAccess] = useState(false);
  const [accessLevel, setAccessLevel] = useState("moderate");
  const [accessUrl, setAccessUrl] = useState("");
  const [accessNote, setAccessNote] = useState("");
  const [accessDate, setAccessDate] = useState(new Date().toISOString().slice(0, 10));
  const [reviewed, setReviewed] = useState(false);
  const [question, setQuestion] = useState("");
  const [conversation, setConversation] = useState("");
  const [researchLane, setResearchLane] = useState<{ hs: string; origin: string; destination: string; include_demo: boolean } | null>(null);
  const [job, setJob] = useState<AskJob | null>(null);
  const [research, setResearch] = useState<MarketResearch | null>(null);
  const [pollRetry, setPollRetry] = useState(0);
  const lock = useRef(false);
  const orgId = org?.id;
  const appliedHs = applied.hs;
  const appliedOrigin = applied.origin;
  useEffect(() => {
    if (!isAuthenticated || !orgId) return;
    let active = true;
    void apiFetch<{ can_manage: boolean }>("/trade-opportunities/access?" + new URLSearchParams({
      hs: appliedHs, origin: appliedOrigin })).then(r => { if (active) setCanManageAccess(r.can_manage); })
      .catch(() => { if (active) setCanManageAccess(false); });
    return () => { active = false; };
  }, [isAuthenticated, orgId, appliedHs, appliedOrigin]);
  const name = (code: string) => countries.find(c => c.code === code)?.name || code;
  const reloadLists = useCallback(async () => {
    const [m, r, entries] = await Promise.all([apiFetch<Monitor[]>("/trade-opportunities/monitors"),
      apiFetch<Report[]>("/trade-opportunities/reports"), apiFetch<MarketEntry[]>("/market-workspace/entries")]);
    setMonitors(m); setReports(r); setLanes(entries.filter(e => e.kind === "lane"));
  }, []);
  const load = useCallback(async (scope: Scope) => {
    const result = await apiFetch<Comparison>("/trade-opportunities/compare", { method: "POST", body: JSON.stringify(scope) });
    setComparison(result); setApplied(scope);
    setReviewed(false); setAccessUrl(""); setAccessNote("");
    const target = result.markets[0]?.country || scope.markets[0] || "";
    setFocus(target);
    if (!target) { setRows([]); return; }
    const params = new URLSearchParams({ hs: scope.hs, year: String(scope.year), origin: scope.origin,
      destination: target, include_demo: String(scope.include_demo) });
    setRows(await apiFetch<Row[]>("/trade-opportunities/observations?" + params));
  }, []);
  useEffect(() => {
    if (!isAuthenticated || !orgId) return;
    let active = true;
    void Promise.all([apiFetch<Country[]>("/trade-opportunities/countries"),
      apiFetch<Comparison>("/trade-opportunities/compare", { method: "POST", body: JSON.stringify(initial) }),
      apiFetch<Monitor[]>("/trade-opportunities/monitors"), apiFetch<Report[]>("/trade-opportunities/reports"),
      apiFetch<MarketEntry[]>("/market-workspace/entries")])
      .then(([c, result, m, r, entries]) => {
        if (!active) return;
        setCountries(c); setComparison(result); setMonitors(m); setReports(r); setLanes(entries.filter(e => e.kind === "lane"));
        return apiFetch<Row[]>("/trade-opportunities/observations?" + new URLSearchParams({
          hs: initial.hs, year: String(initial.year), origin: initial.origin, destination: "AE" }))
          .then(data => { if (active) setRows(data); });
      }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Unable to load workspace."); });
    try {
      const saved = JSON.parse(sessionStorage.getItem("agroverse:opportunity-job:" + orgId) || "null");
      if (saved?.id && saved?.conversation) {
        void askApi.getJob(saved.id).then(j => { if (active) {
          setJob(j); setConversation(saved.conversation); setResearchLane(saved.lane || null);
        } }).catch(() => {});
      }
    } catch { /* optional session storage */ }
    return () => { active = false; };
  }, [isAuthenticated, orgId]);
  const jobId = job?.id;
  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: number;
    const check = async () => {
      try {
        const j = await askApi.getJob(jobId);
        if (!active) return;
        setJob(j);
        if (j.status === "completed" || j.status === "partial") {
          const r = await apiFetch<MarketResearch>("/market-workspace/research/" + j.id);
          if (active) setResearch(r);
        } else if (j.status === "queued" || j.status === "running") {
          timer = window.setTimeout(() => void check(), 2500);
        }
      } catch (e) { if (active) setError(e instanceof Error ? e.message : "Research status unavailable."); }
    };
    timer = window.setTimeout(() => void check(), 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [jobId, pollRetry]);
  async function action(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(""); setNotice("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Request failed. Please retry."); }
    finally { lock.current = false; setBusy(false); }
  }
  function toggleMarket(code: string) {
    setForm(old => ({ ...old, markets: old.markets.includes(code) ? old.markets.filter(c => c !== code)
      : old.markets.length < 4 && code !== old.origin ? [...old.markets, code] : old.markets }));
  }
  function selectFocus(target: string) {
    void action(async () => {
      const params = new URLSearchParams({ hs: applied.hs, year: String(applied.year), origin: applied.origin,
        destination: target, include_demo: String(applied.include_demo) });
      setRows(await apiFetch<Row[]>("/trade-opportunities/observations?" + params));
      setFocus(target);
      setReviewed(false); setAccessUrl(""); setAccessNote("");
    });
  }
  async function refreshData() {
    if (!focus) return;
    await action(async () => {
      const args = { hs: applied.hs, market: focus, year: applied.year };
      const result = await apiFetch<{ count: number }>("/trade-opportunities/refresh", { method: "POST", body: JSON.stringify(args) });
      await apiFetch("/trade-opportunities/refresh", { method: "POST", body: JSON.stringify({ ...args, year: applied.year - 1 }) });
      if (refreshPartner) await apiFetch("/trade-opportunities/refresh", { method: "POST",
        body: JSON.stringify({ ...args, partner: applied.origin }) });
      await load(applied); setNotice("Public preview returned " + result.count + " matching world observations.");
    });
  }
  async function saveReport() {
    await action(async () => {
      await apiFetch("/trade-opportunities/reports", { method: "POST", body: JSON.stringify({
        title: "HS " + applied.hs + " market comparison · " + applied.year, scope: { ...applied,
          markets: comparison?.markets.map(m => m.country) || applied.markets } }) });
      await reloadLists(); setNotice("Research comparison saved to the organization.");
    });
  }
  async function download(report: Report, format: "pdf" | "csv") {
    await action(async () => {
      const blob = await apiFetch<Blob>("/trade-opportunities/reports/" + report.id + "/export?format=" + format,
        { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = "trade-opportunity-" + report.id + "." + format;
      link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    });
  }
  async function monitor() {
    await action(async () => {
      await apiFetch("/trade-opportunities/monitors", { method: "POST", body: JSON.stringify({
        hs: applied.hs, market: focus, year: applied.year, interval_hours: intervalHours,
        refresh_public: publicMonitor, include_demo: applied.include_demo }) });
      await reloadLists(); setNotice("Market monitor scheduled.");
    });
  }
  async function changeMonitor(m: Monitor, remove = false) {
    await action(async () => {
      await apiFetch("/trade-opportunities/monitors/" + m.id + (remove ? "" : "?status=" + (m.status === "active" ? "paused" : "active")),
        { method: remove ? "DELETE" : "PATCH" });
      await reloadLists(); setNotice(remove ? "Monitor deleted." : "Monitor updated.");
    });
  }
  async function ask() {
    if (!question.trim() || !ai.ready || (job && ["queued", "running"].includes(job.status))) return;
    await action(async () => {
      const conv = conversation || (await askApi.createConversation({ title: "Trade opportunity research", default_mode: "research" })).id;
      const result = await askApi.sendMessage(conv, { content: question.trim(), mode: "research", depth: "standard",
        filters: { hs_code: applied.hs, origin_country: applied.origin, country: focus },
        budget: { max_records: 12, max_fetch_urls: 6, max_time_seconds: 90, max_llm_tokens: 800 },
        extra_params: { market_workspace: true, policy_mode: "local_only", ...ai.params,
          trade_opportunity_scope: { hs: applied.hs, origin: applied.origin, market: focus,
            year: applied.year, include_demo: applied.include_demo } } });
      setConversation(conv); setJob(result.job); setResearch(null); setQuestion(""); ai.setConsent(false);
      const lane = { hs: applied.hs, origin: applied.origin, destination: focus, include_demo: applied.include_demo };
      setResearchLane(lane);
      try { sessionStorage.setItem("agroverse:opportunity-job:" + orgId, JSON.stringify({ id: result.job.id, conversation: conv, lane })); }
      catch { /* optional session storage */ }
    });
  }
  async function saveResearch() {
    if (!job || !researchLane) return;
    await action(async () => {
      await apiFetch("/market-workspace/entries", { method: "POST", body: JSON.stringify({
        kind: "report", title: "Trade research · HS " + researchLane.hs + " · " + name(researchLane.destination), job_id: job.id,
        scope: { commodity: "", ...researchLane }
      }) });
      setNotice("ASK research saved to the organization’s market reports.");
    });
  }
  async function saveAccess() {
    if (!focus || !reviewed) return;
    await action(async () => {
      await apiFetch("/trade-opportunities/access", { method: "PUT", body: JSON.stringify({
        hs: applied.hs, origin: applied.origin, market: focus, constraint_level: accessLevel,
        source_url: accessUrl, note: accessNote, reviewed_on: accessDate, reviewed }) });
      setComparison(await apiFetch<Comparison>("/trade-opportunities/compare", {
        method: "POST", body: JSON.stringify({ ...applied, markets: activeMarkets }) }));
      setReviewed(false); setNotice("Market-access review saved.");
    });
  }
  async function removeAccess() {
    if (!focus || !window.confirm("Remove this market-access assessment?")) return;
    await action(async () => {
      await apiFetch("/trade-opportunities/access?" + new URLSearchParams({
        hs: applied.hs, origin: applied.origin, market: focus }), { method: "DELETE" });
      setComparison(await apiFetch<Comparison>("/trade-opportunities/compare", {
        method: "POST", body: JSON.stringify({ ...applied, markets: activeMarkets }) }));
      setReviewed(false); setAccessUrl(""); setAccessNote(""); setNotice("Assessment removed.");
    });
  }
  const market = comparison?.markets.find(m => m.country === focus);
  const activeMarkets = comparison?.markets.map(m => m.country) || [];
  const series = rows.filter(r => !r.is_estimate && r.hs_version && (flow === "all" || r.flow === flow));
  const trends = new Map<string, Row[]>();
  for (const r of series) {
    const key = [r.source_id, r.dataset_id, r.hs_version, r.reporter, r.partner, r.flow, r.is_demo].join("|");
    trends.set(key, [...(trends.get(key) || []), r]);
  }
  if (authLoading) return <main className="op-page"><p role="status">Checking session…</p></main>;
  if (!isAuthenticated) return <main className="op-page"><h1>Global trade opportunities</h1>
    <p>Sign in to access your organization’s research workspace.</p>
    <Link className="btn-primary" href="/auth/login?next=%2Ftrade-intelligence%2Fopportunities">Sign in</Link></main>;

  return <main className="op-page">
    <header className="op-hero"><Link href="/trade-intelligence">← Trade intelligence</Link>
      <p className="op-kicker">AGROVERSE · Market research</p><h1>Global trade opportunities</h1>
      <p>Compare historical agricultural trade evidence, explore lanes and prepare a sourcing decision.</p>
    </header>
    {error && <p className="op-error" role="alert">{error}</p>}
    {notice && <p className="op-notice" role="status">{notice}</p>}
    <form className="op-panel" onSubmit={e => { e.preventDefault(); void action(() => load(form)); }}>
      <h2>Define your market</h2>
      <div className="op-fields">
        <label>Commodity / HS 6-digit
          <input required pattern="[0-9]{6}" maxLength={6} value={form.hs} onChange={e => setForm({ ...form, hs: e.target.value })} />
        </label>
        <label>Commodity shortcut<select value="" onChange={e => setForm({ ...form, hs: e.target.value })}>
          <option value="">Select classification</option><option value="100630">Milled rice</option>
          <option value="091030">Turmeric</option><option value="100199">Wheat</option><option value="100590">Maize</option>
        </select></label>
        <label>Origin<select value={form.origin} onChange={e => setForm({ ...form, origin: e.target.value,
          markets: form.markets.filter(c => c !== e.target.value) })}>
          {(countries.length ? countries : [{ code: "IN", name: "India" }]).map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
        </select></label>
        <label>Reporting year<input type="number" min="1961" max={new Date().getFullYear()} value={form.year}
          onChange={e => setForm({ ...form, year: Number(e.target.value) })} /></label>
      </div>
      {form.hs === "100630" && <p className="op-muted">HS 100630 covers milled rice, including varieties beyond basmati.</p>}
      <fieldset><legend>Compare up to four destination markets</legend>
        <div className="op-fields">{Array.from({ length: 4 }, (_, index) => <label key={index}>Market {index + 1}
          <select value={form.markets[index] || ""} onChange={e => {
            const next = [...form.markets]; next[index] = e.target.value;
            setForm({ ...form, markets: [...new Set(next.filter(Boolean))] });
          }}><option value="">None</option>{countries.filter(c => c.code !== form.origin).map(c =>
            <option key={c.code} value={c.code} disabled={form.markets.includes(c.code) && form.markets[index] !== c.code}>{c.name}</option>)}
          </select></label>)}</div>
      </fieldset>
      <label className="op-inline"><input type="checkbox" checked={form.include_demo}
        onChange={e => setForm({ ...form, include_demo: e.target.checked })} /> Include labeled demo observations</label>
      <details><summary>Scoring priorities</summary><div className="op-fields">
        {Object.entries(form.weights).map(([key, value]) => <label key={key}>{key}
          <input type="number" min="0" max="100" value={value} onChange={e => setForm({ ...form,
            weights: { ...form.weights, [key]: Number(e.target.value) } })} /></label>)}</div>
        <p>Weights apply to known factors. Access requires a current organization review.</p></details>
      <div className="op-actions"><button className="btn-primary" disabled={busy}>Compare markets</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => void action(() => load({ ...form, markets: [] }))}>
          Discover from recorded demand</button></div>
    </form>
    {!comparison ? <p role="status">{error ? "Market evidence could not be loaded. Reload the page to retry." : "Loading market evidence…"}</p> : <>
      <section className="op-panel"><h2>Market comparison</h2>
        <p>HS {applied.hs} · {name(applied.origin)} origin · {comparison.year ? "Comparable year " + comparison.year : "No comparable year"}
          {comparison.cohort && " · " + comparison.cohort.hs_version + (comparison.cohort.is_demo ? " · Synthetic sample" : "")}</p>
        {comparison.markets.length ? <div className="op-table-wrap"><table><thead><tr><th>Market</th><th>World imports</th>
          <th>Year-on-year</th><th>Opportunity score</th><th>Evidence</th></tr></thead><tbody>
          {comparison.markets.map(m => <tr key={m.country}><th scope="row"><button className="op-link" disabled={busy} onClick={() => selectFocus(m.country)}>{name(m.country)}</button></th>
            <td>{money(m.observation?.value_usd)}</td>
            <td>{m.observation?.value_usd != null && m.previous?.value_usd ? ((m.observation.value_usd / m.previous.value_usd - 1) * 100).toFixed(1) + "%" : "Unavailable"}</td>
            <td>{m.score == null ? "Insufficient evidence" : m.score + " / 100"}</td>
            <td>{m.observation ? <Evidence row={m.observation} /> : "No comparable observation"}</td></tr>)}
          </tbody></table></div> : <p>No comparable observations. Select markets and request a public preview or import reviewed data.</p>}
        {comparison.limitations.map(l => <p className="op-muted" key={l}>{l}</p>)}
        {market && <details open><summary>Scoring evidence · {name(focus)}</summary>
          <ul>{market.reasons.map(r => <li key={r}>{r}</li>)}</ul>
          <p>Missing factors: {market.missing.join(", ") || "None"}</p>
          <p>{Object.entries(market.factors).map(([k, v]) => k + ": " + (v == null ? "unknown" : v.toFixed(1))).join(" · ")}</p>
          {market.access && <p><Source url={market.access.source_url}>Access review</Source> · {market.access.constraint_level}
            {" · "}{market.access.reviewed_on} · {market.access.current ? "Current" : "Expired"} · {market.access.note}</p>}
          {market.access && canManageAccess && <button className="op-link" disabled={busy}
            onClick={() => void removeAccess()}>Remove access assessment</button>}
        </details>}
        <div className="op-actions"><button className="btn-secondary" disabled={busy || !comparison.markets.length} onClick={() => void saveReport()}>Save comparison report</button></div>
      </section>
      <section className="op-panel"><h2>Trade-lane explorer</h2>
        <label>Destination<select value={focus} disabled={busy} onChange={e => selectFocus(e.target.value)}>
          {activeMarkets.map(c => <option key={c} value={c}>{name(c)}</option>)}</select></label>
        <div className="op-actions"><button className="btn-secondary" disabled={busy || !focus} onClick={() => void action(async () => {
          await apiFetch("/market-workspace/entries", { method: "POST", body: JSON.stringify({ kind: "lane",
            title: name(applied.origin) + " to " + name(focus) + " · HS " + applied.hs,
            scope: { commodity: "", hs: applied.hs, origin: applied.origin, destination: focus, include_demo: applied.include_demo } }) });
          await reloadLists(); setNotice("Trade lane saved.");
        })}>Save trade lane</button>
          <Link className="btn-secondary" href="/rfqs?compose=1&from_ask=1" onClick={() => saveWorkspaceRfqFields({
            commodity: applied.hs === "100630" ? "Milled rice" : applied.hs === "091030" ? "Turmeric" : "",
            origin: applied.origin, destination: focus, description: "Trade research for HS " + applied.hs + ". Confirm specifications and quantity." })}>Prepare draft RFQ</Link></div>
        <label className="op-inline"><input type="checkbox" checked={refreshPartner} onChange={e => setRefreshPartner(e.target.checked)} />
          Also request bilateral imports from the origin</label>
        <button className="btn-secondary" disabled={busy || !focus} onClick={() => void refreshData()}>Request free Comtrade preview</button>
        <p className="op-muted">This requests public annual data for {name(focus)} and the preceding year in separate requests. Preview coverage may be incomplete.</p>
        <label>Flow<select value={flow} onChange={e => setFlow(e.target.value)}>
          <option value="all">All flows</option><option value="import">Imports</option><option value="export">Exports</option></select></label>
        {trends.size ? [...trends.entries()].map(([key, points]) => <figure key={key} className="op-trend">
          <figcaption>{name(points[0].reporter)} → {points[0].partner === "WLD" ? "World" : name(points[0].partner)} · {points[0].flow} · {points[0].hs_version}</figcaption>
          <ul>{points.sort((a, b) => a.year - b.year).map(p => <li key={p.id}><span>{p.year}</span>
            <span className="op-bar" style={{ width: (100 * (p.value_usd || 0) / Math.max(1, ...points.map(x => x.value_usd || 0))) + "%" }} />
            <span>{money(p.value_usd)} · {p.quantity ?? "—"} {p.unit || ""}</span><Evidence row={p} /></li>)}</ul>
        </figure>) : <p>No matching recorded observations. Missing or estimated classifications are excluded from trends.</p>}
        <h3>Official guidance</h3><p>Review applicability with the relevant authorities.</p>
        {market?.guidance.length ? <ul>{market.guidance.map(g => <li key={g.url}><Source url={g.url}>{g.title}</Source> · manual review · {g.checked_at}</li>)}</ul>
          : <p>No curated guidance for this lane. Consult the destination authority.</p>}
        {canManageAccess && focus && <details><summary>Record a reviewed access assessment</summary>
          <form onSubmit={e => { e.preventDefault(); void saveAccess(); }}>
            <label>Constraint level<select value={accessLevel} onChange={e => setAccessLevel(e.target.value)}>
              <option value="low">Low</option><option value="moderate">Moderate</option><option value="high">High</option>
            </select></label>
            <label>Evidence URL<input type="url" required value={accessUrl} onChange={e => setAccessUrl(e.target.value)} /></label>
            <label>Review notes<textarea required minLength={10} maxLength={500} value={accessNote}
              onChange={e => setAccessNote(e.target.value)} /></label>
            <label>Reviewed on<input type="date" required value={accessDate} max={new Date().toISOString().slice(0, 10)}
              onChange={e => setAccessDate(e.target.value)} /></label>
            <label className="op-inline"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} />
              I reviewed the source for this lane.</label>
            <button className="btn-secondary" disabled={busy || !reviewed}>Save assessment</button>
          </form></details>}
        <p><Link href={"/suppliers?" + new URLSearchParams({ country: applied.origin, hs: applied.hs })}>Explore suppliers</Link> ·
          {" "}<Link href={"/buyers?" + new URLSearchParams({ view: "rfqs", country: focus, hs: applied.hs })}>Review public RFQs</Link></p>
      </section>
      <TradeMap origin={form.origin} markets={form.markets} onChange={toggleMarket} valid={countries.map(c => c.code)} />
      <section className="op-panel"><h2>Ask about this market</h2><AIModelSelector state={ai} />
        <form onSubmit={e => { e.preventDefault(); void ask(); }}><label>Research question
          <textarea value={question} onChange={e => setQuestion(e.target.value)} placeholder="Compare the available evidence and identify gaps…" required /></label>
          <button className="btn-primary" disabled={busy || !ai.ready || Boolean(job && ["queued", "running"].includes(job.status))}>
            {conversation ? "Ask follow-up" : "Start research"}</button></form>
        {job && <p role="status">Research status · {job.status} {job.provider_used && " · " + job.provider_used} {job.error_message}</p>}
        {job && ["queued", "running"].includes(job.status) && <button className="btn-secondary"
          onClick={() => setPollRetry(n => n + 1)}>Refresh research status</button>}
        {research && <><p className="op-answer">{research.answer || "No supported answer was returned."}</p>
          <p>Provider · {research.provider || "Not recorded"}</p>
          <ul>{research.citations.map(c => <li key={c.url}><Source url={c.url}>{c.title}</Source> · {date(c.retrieved_at)}</li>)}</ul>
          {research.limitations.map(l => <p className="op-muted" key={l}>{l}</p>)}
          <button className="btn-secondary" disabled={busy || !researchLane} onClick={() => void saveResearch()}>Save ASK research report</button>
          <Link href="/trade-intelligence">Open saved market reports</Link></>}
      </section>
      <section className="op-panel"><h2>Market monitoring</h2>
        <p>Monitor {name(focus)} for HS {applied.hs}, {applied.year}. Checks use stored observations unless public refresh is enabled.</p>
        <label>Interval<select value={intervalHours} onChange={e => setIntervalHours(Number(e.target.value))}>
          {[24, 168, 720].map(h => <option key={h} value={h}>{h} hours</option>)}</select></label>
        <label className="op-inline"><input type="checkbox" checked={publicMonitor} onChange={e => setPublicMonitor(e.target.checked)} />
          Authorize scheduled free public preview requests</label>
        <button className="btn-secondary" disabled={busy || !focus} onClick={() => void monitor()}>Create monitor</button>
        {monitors.length ? <ul>{monitors.map(m => <li key={m.id}><strong>{name(m.market)} · HS {m.hs} · {m.year}</strong>
          <p>{m.status} · next {date(m.next_at)} · last {date(m.last_checked)} {m.last_error}</p>
          <button className="op-link" disabled={busy} onClick={() => void changeMonitor(m)}>{m.status === "active" ? "Pause" : "Resume"}</button>{" · "}
          <button className="op-link" disabled={busy} onClick={() => { if (window.confirm("Delete this monitor?")) void changeMonitor(m, true); }}>Delete</button>
        </li>)}</ul> : <p>No monitors saved.</p>}
      </section>
      <section className="op-panel"><h2>Saved reports</h2>{reports.length ? <ul>{reports.map(r => <li key={r.id}>
        <button className="op-link" disabled={busy} onClick={() => void action(async () => {
          setSavedReport(await apiFetch<{ title: string; comparison: Comparison }>("/trade-opportunities/reports/" + r.id));
        })}>{r.title}</button> · {date(r.created_at)} {" "}{(["pdf", "csv"] as const).map(f =>
          <button key={f} className="op-link" disabled={busy} onClick={() => void download(r, f)}>{f.toUpperCase()} </button>)}
      </li>)}</ul> : <p>No comparison reports saved.</p>}
        {savedReport && <article><h3>{savedReport.title}</h3>
          <p>Comparable year · {savedReport.comparison.year || "Unavailable"}</p>
          <ul>{savedReport.comparison.markets.map(m => <li key={m.country}>
            <strong>{name(m.country)}</strong> · {money(m.observation?.value_usd)} ·
            {" "}{m.score == null ? "Insufficient evidence" : m.score + " / 100"}
            {m.observation && <Evidence row={m.observation} />}
            <p>Missing factors: {m.missing.join(", ") || "None"}</p></li>)}</ul>
          {savedReport.comparison.limitations.map(l => <p className="op-muted" key={l}>{l}</p>)}
          <button className="op-link" onClick={() => setSavedReport(null)}>Close report</button>
        </article>}
        <p className="op-muted">Exports omit observations and scores when redistribution rights are not recorded.</p>
      </section>
      <section className="op-panel"><h2>Saved trade lanes</h2>{lanes.length ? <ul>{lanes.map(l => <li key={l.id}>
        <button className="op-link" disabled={busy} onClick={() => void action(async () => {
          const s = l.data.filters;
          if (!s.hs || !s.origin || !s.destination) { setError("This lane needs an origin, destination and HS code."); return; }
          const next = { ...form, hs: s.hs, origin: s.origin, markets: [s.destination], include_demo: s.include_demo };
          setForm(next); await load(next);
        })}>{l.title}</button></li>)}</ul> : <p>No saved trade lanes.</p>}</section>
    </>}
  </main>;
}

