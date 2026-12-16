"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { COMMON_COUNTRIES } from "@/lib/constants";
import type { MarketRow } from "@/lib/market-workspace";

type Commodity = { slug: string; name: string; category: string; varieties: string[]; hs_code: string;
  hs_version: string; classification_status: string; source_url: string; description: string };
type Price = { id: string; commodity_slug: string; country: string; market: string; observed_on: string; price: string;
  currency: string; unit: string; kind: string; source_id: string; source_url: string; dataset_id: string;
  retrieved_at: string; is_demo: boolean; flags: string[]; stale?: boolean };
type Source = { id: string; name: string; url: string; access: string; coverage: string; frequency: string;
  limits: string; terms: string; checked_on: string };
type Alert = { id: string; commodity_slug: string; threshold: string; paused: boolean };
type AlertEvent = { id: string; rule_id: string; change_percent: string; created_at: string; price_id: string };
type Job = { id: string; status: string; attempts: number; result: Record<string, unknown>; paused: boolean;
  repeat_minutes: number | null; completed_at: string | null; next_attempt_at: string };

const safeUrl = (value: string) => {
  try { const url = new URL(value); return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null; }
  catch { return null; }
};
const date = (value: string | null | undefined) => value ? new Date(value).toLocaleDateString() : "Unknown";
function SourceLink({ url, children }: { url: string; children: React.ReactNode }) {
  const href = safeUrl(url);
  return href ? <a className="market-link" href={href} target="_blank" rel="noopener noreferrer">{children}</a> : <span>Link unavailable</span>;
}
function ErrorText({ error }: { error: string }) { return error ? <p role="alert" className="market-disclaimer">{error}</p> : null; }
const message = (e: unknown) => e instanceof Error ? e.message : "The request could not be completed.";

function PriceChart({ rows }: { rows: Price[] }) {
  if (!rows.length) return null;
  const first = rows[0];
  const series = rows.filter(r => r.market === first.market && r.country === first.country && r.currency === first.currency &&
    r.unit === first.unit && r.source_id === first.source_id && r.dataset_id === first.dataset_id && r.kind === first.kind &&
    r.is_demo === first.is_demo).sort((a, b) => a.observed_on.localeCompare(b.observed_on));
  if (series.length < 2) return <p className="market-muted">Two comparable observations are needed to draw a trend.</p>;
  const values = series.map(r => Number(r.price)), min = Math.min(...values), max = Math.max(...values);
  const points = values.map((v, i) => `${12 + i * 276 / (values.length - 1)},${90 - (v - min) * 70 / (max - min || 1)}`).join(" ");
  return <figure className="market-panel"><figcaption>Price trend · {first.market}, {first.country} · {first.currency}/{first.unit}
    {first.is_demo ? " · Demo" : ""}</figcaption><svg viewBox="0 0 300 105" role="img" aria-label={`Price range ${min} to ${max} ${first.currency} per ${first.unit}`}>
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2.5" /></svg>
    <small>{series[0].observed_on} to {series[series.length - 1].observed_on} · {first.kind} · {first.source_id}. Each point is one observation.</small>
  </figure>;
}

function TradeChart({ rows }: { rows: MarketRow[] }) {
  const first = rows.find(r => r.value_usd != null);
  if (!first) return null;
  const series = rows.filter(r => r.value_usd != null && r.source_id === first.source_id && r.dataset_id === first.dataset_id &&
    r.hs_code === first.hs_code && r.reporter === first.reporter && r.partner === first.partner && r.flow === first.flow &&
    r.is_demo === first.is_demo).sort((a, b) => a.year - b.year || (a.month || 0) - (b.month || 0));
  if (series.length < 2) return <p className="market-muted">Two comparable trade observations are needed for a trend.</p>;
  const values = series.map(r => r.value_usd!), min = Math.min(...values), max = Math.max(...values);
  const points = values.map((v, i) => `${12 + i * 276 / (values.length - 1)},${90 - (v - min) * 70 / (max - min || 1)}`).join(" ");
  return <figure className="market-panel"><figcaption>Trade value · {first.reporter} / {first.partner} · {first.flow} · HS {first.hs_code}</figcaption>
    <svg viewBox="0 0 300 105" role="img" aria-label={`Trade value range ${min} to ${max} US dollars`}>
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2.5" /></svg>
    <small>{series[0].year} to {series[series.length - 1].year} · USD · {first.source} · {first.is_demo ? "Demo" : "Reported"}. Points are observations.</small></figure>;
}

export function AgriDataWorkspace() {
  const { isAuthenticated, loading: authLoading, role } = useAuth();
  const [search, setSearch] = useState("basmati");
  const [catalog, setCatalog] = useState<Commodity[]>([]);
  const [selected, setSelected] = useState("basmati-rice");
  const [origin, setOrigin] = useState("IN"), [destination, setDestination] = useState("AE");
  const [start, setStart] = useState(""), [end, setEnd] = useState("");
  const [demo, setDemo] = useState(false), [offset, setOffset] = useState(0);
  const [prices, setPrices] = useState<Price[]>([]), [trade, setTrade] = useState<MarketRow[]>([]);
  const [more, setMore] = useState(false), [total, setTotal] = useState(0);
  const [sources, setSources] = useState<Source[]>([]), [alerts, setAlerts] = useState<Alert[]>([]);
  const [events, setEvents] = useState<AlertEvent[]>([]), [jobs, setJobs] = useState<Job[]>([]);
  const [flags, setFlags] = useState<Price[]>([]), [threshold, setThreshold] = useState("10");
  const [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [reload, setReload] = useState(0);
  const [records, setRecords] = useState("[]"), [rights, setRights] = useState(false);
  const [privateImport, setPrivateImport] = useState(true), [ogdUrl, setOgdUrl] = useState("");
  const [terms, setTerms] = useState(""), [repeat, setRepeat] = useState(false);
  const [year, setYear] = useState(String(new Date().getFullYear() - 1));
  const [broad, setBroad] = useState(false);
  const [tradeExport, setTradeExport] = useState(false);
  const [faoItem, setFaoItem] = useState(""), [faoRecords, setFaoRecords] = useState("[]");
  const [faoMapped, setFaoMapped] = useState(false), [faoDemo, setFaoDemo] = useState(true);
  const [selectedItem, setSelectedItem] = useState<Commodity | null>(null);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      apiFetch<{ items: Commodity[]; total: number }>("/agri-data/catalog?q=" + encodeURIComponent(search), { auth: false })
        .then(r => { if (active) setCatalog(r.items); }).catch(e => { if (active) setError(message(e)); });
    }, 180);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search]);
  useEffect(() => {
    let active = true;
    apiFetch<{ items: Commodity[] }>("/agri-data/catalog?q=" + encodeURIComponent(selected), { auth: false })
      .then(r => { if (active) setSelectedItem(r.items.find(c => c.slug === selected) || null); }).catch(() => {});
    // Slug searches may contain hyphens, so the selected item is also set directly on selection.
    return () => { active = false; };
  }, [selected]);
  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    const p = new URLSearchParams({ commodity: selected, demo: String(demo), offset: String(offset), limit: "50" });
    if (origin) p.set("origin", origin);
    if (destination) p.set("destination", destination);
    if (start) p.set("year_from", start.slice(0, 4));
    if (end) p.set("year_to", end.slice(0, 4));
    const pp = new URLSearchParams({ commodity: selected, demo: String(demo), offset: String(offset), limit: "50" });
    if (origin) pp.set("country", origin);
    if (start) pp.set("start", start);
    if (end) pp.set("end", end);
    const timer = window.setTimeout(() => {
      setLoading(true); setError("");
      Promise.all([
        apiFetch<{ items: Price[]; total: number }>("/agri-data/prices?" + pp),
        apiFetch<{ items: MarketRow[]; has_more: boolean }>("/agri-data/trade?" + p),
        apiFetch<{ rules: Alert[]; events: AlertEvent[] }>("/agri-data/alerts"),
        apiFetch<Source[]>("/agri-data/sources", { auth: false }),
        ...(role === "admin" ? [apiFetch<Job[]>("/agri-data/admin/imports"), apiFetch<{ items: Price[] }>("/agri-data/admin/quality")] : []),
      ]).then(([pr, tr, al, so, jo, qu]) => {
        if (!active) return;
        const price = pr as { items: Price[]; total: number }, flow = tr as { items: MarketRow[]; has_more: boolean };
        const alert = al as { rules: Alert[]; events: AlertEvent[] };
        setPrices(price.items); setTotal(price.total); setTrade(flow.items); setMore(flow.has_more);
        setAlerts(alert.rules); setEvents(alert.events); setSources(so as Source[]);
        setJobs((jo as Job[] | undefined) || []); setFlags((qu as { items: Price[] } | undefined)?.items || []);
      }).catch(e => { if (active) setError(message(e)); }).finally(() => { if (active) setLoading(false); });
    }, 160);
    return () => { active = false; window.clearTimeout(timer); };
  }, [isAuthenticated, role, selected, origin, destination, start, end, demo, offset, reload]);

  async function act(work: () => Promise<unknown>, success: string) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await work(); setNotice(success); setReload(n => n + 1); }
    catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const post = (path: string, body: unknown, method = "POST") => apiFetch(path, { method, body: JSON.stringify(body) });
  const reset = () => setOffset(0);
  const ask = () => {
    const question = `Summarize available sourced trade and price observations for ${selectedItem?.name || selected}, origin ${origin || "all"}, destination ${destination || "all"}. Include dates, units and limitations.`;
    try { sessionStorage.setItem("agroverse:home-ask-draft", question); } catch { /* Storage unavailable. */ }
  };
  const saveLane = () => act(() => post("/market-workspace/entries", { kind: "lane", title: `${selectedItem?.name || selected} · ${origin || "all"} to ${destination || "all"}`,
    scope: { commodity: "", hs: selectedItem?.hs_code || "", origin, destination, include_demo: demo } }), "Trade lane saved to your organization.");
  const saveReport = () => act(() => post("/market-workspace/entries", { kind: "report", title: `${selectedItem?.name || selected} market evidence`,
    price_commodity: selected, scope: { commodity: "", hs: selectedItem?.hs_code || "", origin, destination, include_demo: demo } }),
    "Evidence report saved. Open the trade intelligence library to export it.");
  async function exportPrices() {
    await act(async () => {
      const blob = await apiFetch<Blob>("/agri-data/prices/export?" + new URLSearchParams({ commodity: selected, country: origin, demo: String(demo) }), { responseType: "blob" });
      const url = URL.createObjectURL(blob), a = document.createElement("a"); a.href = url; a.download = "market-prices.csv"; a.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, "Export prepared for records with permitted reuse.");
  }
  return <div className="market-page">
    <header className="market-hero"><div className="market-eyebrow">Agricultural data</div><h1>Market data workspace</h1>
      <p>Explore commodity classifications, reported trade and market prices with source dates and limitations.</p>
      <Link className="market-link" href="/trade-intelligence">Return to trade intelligence</Link></header>
    {authLoading ? <p role="status">Checking your session…</p> : !isAuthenticated ? <Link className="btn-primary" href="/auth/login?next=%2Ftrade-intelligence">Sign in to open the workspace</Link> : <>
      <ErrorText error={error} />{notice && <p role="status" className="market-notice">{notice}</p>}
      <section className="market-panel"><h2>Commodity catalog</h2>
        <label>Search commodity or HS code<input className="input-dark" value={search} onChange={e => setSearch(e.target.value)} /></label>
        <div className="market-actions">{catalog.map(c => <button className="btn-secondary" aria-pressed={selected === c.slug} key={c.slug}
          onClick={() => { setSelected(c.slug); setSelectedItem(c); reset(); }}>{c.name} · {c.hs_code}</button>)}</div>
        {!catalog.length && <p>No matching commodities.</p>}
        {selectedItem && <p>{selectedItem.name} · {selectedItem.category} · HS {selectedItem.hs_code} ({selectedItem.hs_version}) · {selectedItem.classification_status === "review" ? "Classification needs review" : "Heading reference"}. {selectedItem.varieties.join(", ")} <SourceLink url={selectedItem.source_url}>Classification reference</SourceLink></p>}
      </section>
      <section className="market-panel"><h2>Market filters</h2><div className="market-filters">
        {([["Origin / price country", origin, setOrigin], ["Destination", destination, setDestination]] as const).map(([label, value, setter]) =>
          <label key={label}>{label}<select className="input-dark" value={value} onChange={e => { setter(e.target.value); reset(); }}>
            <option value="">All countries</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select></label>)}
        <label>From<input className="input-dark" type="date" value={start} onChange={e => { setStart(e.target.value); reset(); }} /></label>
        <label>To<input className="input-dark" type="date" value={end} onChange={e => { setEnd(e.target.value); reset(); }} /></label>
      </div><label className="market-check"><input type="checkbox" checked={demo} onChange={e => { setDemo(e.target.checked); reset(); }} /> Include labeled demo data</label>
      <div className="market-actions"><button className="btn-secondary" disabled={busy} onClick={() => void saveLane()}>Save trade lane</button>
        <button className="btn-secondary" disabled={busy || !selectedItem} onClick={() => void saveReport()}>Save evidence report</button>
        <Link className="btn-primary" href="/ask?mode=research" onClick={ask}>Prepare ASK research</Link></div></section>
      {loading ? <p role="status">Loading observations…</p> : <>
        <section className="market-panel"><h2>Trade observations</h2><p>Country-reported figures may differ from partner reports. HS codes can cover more than the selected variety.</p>
          <TradeChart rows={trade} />
          {trade.length ? <div className="market-table-wrap"><table><caption>Reported trade by period and source</caption><thead><tr><th>Period</th><th>Reporter / partner</th><th>Value</th><th>Quantity</th><th>Source</th></tr></thead>
          <tbody>{trade.map(r => <tr key={r.id}><td>{r.year}{r.month ? `-${r.month}` : ""}</td><td>{r.reporter} / {r.partner} · {r.flow} · HS {r.hs_code}</td>
            <td>{r.value_usd == null ? "Unavailable" : `USD ${r.value_usd.toLocaleString()}`}</td><td>{r.quantity ?? "Unavailable"} {r.unit}</td>
            <td><SourceLink url={r.source_url}>{r.source}</SourceLink><small>Retrieved {date(r.retrieved_at)} · {r.dataset_id}{r.is_demo ? " · Demo" : ""}</small></td></tr>)}</tbody></table></div>
            : <p>No matching trade observations. An authorized administrator can import a public preview.</p>}</section>
        <section className="market-panel"><h2>Market prices</h2><p>Prices retain their original currency and unit. Trends compare one source and market at a time.</p>
          <PriceChart rows={prices} />{prices.length ? <div className="market-table-wrap"><table><caption>Price observations</caption><thead><tr><th>Market</th><th>Observed</th><th>Price</th><th>Source</th></tr></thead>
          <tbody>{prices.map(r => <tr key={r.id}><td>{r.market}, {r.country}</td><td>{r.observed_on}</td><td>{r.currency} {r.price}/{r.unit} · {r.kind}</td>
            <td><SourceLink url={r.source_url}>{r.source_id}</SourceLink><small>Retrieved {date(r.retrieved_at)} · {r.dataset_id}</small>
            <small>{[...(r.flags || []), ...(r.stale ? ["stale"] : []), ...(r.is_demo ? ["demo"] : [])].join(" · ")}</small></td></tr>)}</tbody></table></div> : <p>No matching price observations.</p>}
          <div className="market-actions"><button className="btn-secondary" disabled={busy} onClick={() => void exportPrices()}>Export permitted prices</button>
            <button className="btn-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button>
            <button className="btn-secondary" disabled={!more && offset + 50 >= total} onClick={() => setOffset(offset + 50)}>Next</button></div>
        </section>
      </>}
      <section className="market-panel"><h2>Price alerts</h2><p>Alerts compare the latest two reported observations in each matching series. Events appear here after imports.</p>
        <div className="market-actions"><label>Change threshold (%)<input className="input-dark" type="number" min="0.01" max="1000" step="0.01" value={threshold} onChange={e => setThreshold(e.target.value)} /></label>
          <button className="btn-secondary" disabled={busy} onClick={() => void act(() => post("/agri-data/alerts", { commodity_slug: selected, threshold }), "Alert created.")}>Create alert</button></div>
        {alerts.map(a => <div className="market-actions" key={a.id}><span>{a.commodity_slug} · {a.threshold}% · {a.paused ? "Paused" : "Active"}</span>
          <button className="btn-secondary" disabled={busy} onClick={() => void act(() => post("/agri-data/alerts/" + a.id, { paused: !a.paused }, "PATCH"), "Alert updated.")}>{a.paused ? "Resume" : "Pause"}</button>
          <button className="btn-secondary" disabled={busy} onClick={() => { if (window.confirm("Delete this alert and its events?")) void act(() => apiFetch("/agri-data/alerts/" + a.id, { method: "DELETE" }), "Alert deleted."); }}>Delete</button></div>)}
        {events.map(e => <p key={e.id}>Change {e.change_percent}% · {date(e.created_at)} · observation {e.price_id}</p>)}
      </section>
      <section className="market-panel"><h2>Source registry</h2>{sources.map(s => <details key={s.id}><summary>{s.name} · {s.access}</summary>
        <p>{s.coverage} · {s.frequency}. Limits {s.limits}. {s.terms}</p><SourceLink url={s.url}>Official source</SourceLink><small> Access reviewed {s.checked_on}</small></details>)}</section>
      {role === "admin" && <section className="market-panel"><h2>Data administration</h2><p>Review rights before importing. Private imports remain in your organization.</p>
        <label>Price records (JSON array)<textarea className="input-dark" rows={5} value={records} onChange={e => setRecords(e.target.value)} /></label>
        <label className="market-check"><input type="checkbox" checked={privateImport} onChange={e => setPrivateImport(e.target.checked)} /> Private import</label>
        <label className="market-check"><input type="checkbox" checked={rights} onChange={e => setRights(e.target.checked)} /> I reviewed source rights and permitted reuse</label>
        <div className="market-actions"><button className="btn-secondary" disabled={!rights || busy} onClick={() => void act(async () => {
          const parsed: unknown = JSON.parse(records); return post("/agri-data/admin/imports", { records: parsed, private: privateImport, rights_reviewed: rights });
        }, "Price import queued.")}>Queue price import</button></div>
        <label>AGMARKNET resource source URL<input className="input-dark" value={ogdUrl} onChange={e => setOgdUrl(e.target.value)} /></label>
        <label>License terms<input className="input-dark" value={terms} onChange={e => setTerms(e.target.value)} /></label>
        <label className="market-check"><input type="checkbox" checked={repeat} onChange={e => setRepeat(e.target.checked)} /> Repeat daily</label>
        <button className="btn-secondary" disabled={!rights || busy} onClick={() => void act(() => post("/agri-data/admin/agmarknet", {
          commodity_slug: selected, source_url: ogdUrl, license_terms: terms, rights_reviewed: rights, private: privateImport,
          repeat_minutes: repeat ? 1440 : null }), "AGMARKNET import queued.")}>Queue configured AGMARKNET import</button>
        <label>Comtrade year<input className="input-dark" type="number" value={year} onChange={e => setYear(e.target.value)} /></label>
        <label className="market-check"><input type="checkbox" checked={broad} onChange={e => setBroad(e.target.checked)} /> Acknowledge broader HS classification if applicable</label>
        <label className="market-check"><input type="checkbox" checked={tradeExport} onChange={e => setTradeExport(e.target.checked)} /> Source terms permit report redistribution for these trade imports</label>
        {(["export", "import"] as const).map(flow => <button className="btn-secondary" key={flow} disabled={!rights || busy || !origin || !destination}
          onClick={() => void act(() => post("/agri-data/admin/comtrade", { commodity_slug: selected,
            reporter: flow === "export" ? origin : destination, partner: flow === "export" ? destination : origin,
            year: Number(year), flow, rights_reviewed: rights, broad_code_acknowledged: broad, export_allowed: tradeExport }), "Comtrade import queued.")}>Queue Comtrade {flow}</button>)}
        <h3>FAOSTAT trade matrix import</h3><p>Paste reviewed TM records for one item. Confirm the item-to-HS mapping before importing.</p>
        <label>FAOSTAT item code<input className="input-dark" value={faoItem} onChange={e => setFaoItem(e.target.value)} /></label>
        <label>TM records (JSON array)<textarea className="input-dark" rows={4} value={faoRecords} onChange={e => setFaoRecords(e.target.value)} /></label>
        <label className="market-check"><input type="checkbox" checked={faoMapped} onChange={e => setFaoMapped(e.target.checked)} /> Item-to-HS mapping reviewed</label>
        <label className="market-check"><input type="checkbox" checked={faoDemo} onChange={e => setFaoDemo(e.target.checked)} /> Demo data</label>
        <button className="btn-secondary" disabled={!rights || !faoMapped || busy} onClick={() => void act(() => post("/agri-data/admin/faostat-matrix", {
          commodity_slug: selected, item_code: faoItem, records: JSON.parse(faoRecords), rights_reviewed: rights,
          mapping_reviewed: faoMapped, is_demo: faoDemo, export_allowed: tradeExport }), "FAOSTAT import queued.")}>Queue FAOSTAT import</button>
        <h3>Import jobs</h3>{jobs.length ? jobs.map(j => <div key={j.id}><p>{j.status} · attempts {j.attempts} · last completed {date(j.completed_at)} · {JSON.stringify(j.result)}</p>
          {j.status === "failed" && <button className="btn-secondary" disabled={busy} onClick={() => void act(() => post("/agri-data/admin/imports/" + j.id + "/retry", {}), "Import queued for retry.")}>Retry import</button>}
          {j.repeat_minutes && <button className="btn-secondary" disabled={busy} onClick={() => void act(() => post("/agri-data/admin/imports/" + j.id, { paused: !j.paused }, "PATCH"), "Schedule updated.")}>{j.paused ? "Resume" : "Pause"} schedule</button>}</div>) : <p>No import jobs.</p>}
        <h3>Quality review</h3>{flags.length ? flags.map(f => <div key={f.id}><p>{f.market} · {f.observed_on} · {f.flags.join(", ")}</p>
          <button className="btn-secondary" disabled={busy} onClick={() => {
            const note = window.prompt("Review reason"); if (note && note.length >= 5) void act(() => post("/agri-data/admin/prices/" + f.id + "/review", { decision: "accepted", note }), "Review saved.");
          }}>Accept reviewed observation</button>
          <button className="btn-secondary" disabled={busy} onClick={() => {
            const note = window.prompt("Reason correction is needed"); if (note && note.length >= 5) void act(() => post("/agri-data/admin/prices/" + f.id + "/review", { decision: "needs_correction", note }), "Review saved.");
          }}>Request correction</button></div>) : <p>No pending flagged observations in the recent review window.</p>}
      </section>}
    </>}
  </div>;
}
