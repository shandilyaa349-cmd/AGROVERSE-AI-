"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { biApi, defaultFilters, query, widgets, type Artifact, type Dashboard, type Filters,
  type Page, type RecordItem, type Supplier, type Widget } from "@/lib/business-intelligence";

const labels: Record<Widget, string> = { overview: "Overview", procurement: "Procurement trends",
  suppliers: "Supplier performance", lanes: "Trade lanes", documents: "Document reviews",
  research: "Research activity", financial: "Financial activity", alerts: "Operational alerts" };
type Party = { id: string; name: string };
type Parties = { buyers: Party[]; suppliers: Party[] };
const emptyParties: Parties = { buyers: [], suppliers: [] };
const metric = (v: unknown) => v === null || v === undefined ? "—" : String(v);
const message = (e: unknown) => e instanceof Error ? e.message : "The request could not be completed.";

export function BusinessIntelligence() {
  const { user, org } = useAuth();
  return <DashboardContent key={`${user?.id}:${org?.id}`} />;
}

function DashboardContent() {
  const router = useRouter();
  const { user, org } = useAuth();
  const [draft, setDraft] = useState<Filters>(defaultFilters);
  const [filters, setFilters] = useState<Filters>(defaultFilters);
  const [layout, setLayout] = useState<Widget[]>([...widgets]);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ key: string; data: Dashboard; suppliers: Page<Supplier>;
    views: Artifact[]; schedules: Artifact[]; parties: Parties } | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [name, setName] = useState("");
  const [shared, setShared] = useState(false);
  const [cadence, setCadence] = useState<"weekly" | "every_30_days">("weekly");
  const [insight, setInsight] = useState<"procurement" | "suppliers" | "trade_lanes" | "documents">("procurement");
  const [supplierOffset, setSupplierOffset] = useState(0);
  const [kind, setKind] = useState<"rfqs" | "quotations" | "orders" | null>(null);
  const [recordOffset, setRecordOffset] = useState(0);
  const [records, setRecords] = useState<{ key: string; page: Page<RecordItem> } | null>(null);
  const key = query(filters) + ":" + supplierOffset + ":" + revision;
  const recordKey = query(filters) + ":" + kind + ":" + recordOffset + ":" + revision;
  const current = result?.key === key ? result : null;

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    void Promise.all([
      biApi.get<Dashboard>(query(filters), signal),
      biApi.get<Page<Supplier>>("/suppliers" + query(filters, { offset: supplierOffset, limit: 10 }), signal),
      biApi.get<Artifact[]>("/views", signal), biApi.get<Artifact[]>("/schedules", signal),
      biApi.get<Parties>("/parties", signal),
    ]).then(([data, suppliers, views, schedules, parties]) => {
      if (!signal.aborted) { setResult({ key, data, suppliers, views, schedules, parties }); setError(""); }
    }).catch(e => { if (!signal.aborted) setError(message(e)); });
    return () => controller.abort();
  }, [filters, supplierOffset, key]);

  useEffect(() => {
    if (!kind) return;
    const controller = new AbortController();
    void biApi.get<Page<RecordItem>>("/records/" + kind + query(filters, { offset: recordOffset, limit: 10 }), controller.signal)
      .then(page => { if (!controller.signal.aborted) setRecords({ key: recordKey, page }); })
      .catch(e => { if (!controller.signal.aborted) setError(message(e)); });
    return () => controller.abort();
  }, [kind, filters, recordOffset, recordKey]);

  const hasActiveSchedules = result?.schedules.some(s => s.kind === "schedule" && s.status === "active" ||
    s.kind === "run" && ["queued", "running"].includes(s.status)) ?? false;
  const resultKey = result?.key;
  useEffect(() => {
    if (!hasActiveSchedules) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      void biApi.get<Artifact[]>("/schedules", controller.signal).then(schedules => {
        if (!controller.signal.aborted) setResult(old => old && old.key === resultKey ? { ...old, schedules } : old);
      }).catch(e => { if (!controller.signal.aborted) setError(message(e)); });
    }, 60000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [hasActiveSchedules, resultKey]);

  function refresh() { setRevision(r => r + 1); }
  async function action(fn: () => Promise<void>) {
    setError(""); setNotice("");
    try { await fn(); } catch (e) { setError(message(e)); }
  }
  function apply(e: FormEvent) {
    e.preventDefault(); setFilters({ ...draft }); setSupplierOffset(0); setRecordOffset(0); setNotice(""); setError("");
  }
  function field<K extends keyof Filters>(key: K, value: Filters[K]) { setDraft(d => ({ ...d, [key]: value })); }
  function drill(type: "rfqs" | "quotations" | "orders") {
    setKind(type); setRecordOffset(0); document.getElementById("bi-records")?.scrollIntoView({ behavior: "auto" });
  }
  function drillWeek(week: string) {
    const end = new Date(week + "T00:00:00Z");
    end.setUTCDate(end.getUTCDate() + 6);
    const next = { ...filters, start: week > filters.start ? week : filters.start,
      end: end.toISOString().slice(0, 10) < filters.end ? end.toISOString().slice(0, 10) : filters.end };
    setDraft(next); setFilters(next); drill("rfqs");
  }
  function drillSupplier(id: string) {
    const next = { ...filters, supplier: id };
    setDraft(next); setFilters(next); drill("orders");
  }
  function move(index: number, delta: number) {
    setLayout(old => { const next = [...old]; const to = index + delta;
      if (to < 0 || to >= next.length) return old;
      [next[index], next[to]] = [next[to], next[index]]; return next; });
  }
  function applyView(view: Artifact) {
    if (!view.data.filters || !view.data.widgets) return;
    setDraft(view.data.filters); setFilters(view.data.filters); setLayout(view.data.widgets);
    setSupplierOffset(0); setRecordOffset(0); setNotice("Dashboard view loaded.");
  }
  async function download(format: "csv" | "pdf") {
    const blob = await biApi.download("/export" + query(filters, { format }));
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = "agroverse-bi." + format; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function ask() {
    if (!current || !user || !org) return;
    const prompt = "Summarize the recorded procurement metrics for the selected reporting period. " +
      "Link findings to the workspace evidence, explain limitations, and avoid causal claims.";
    try {
      sessionStorage.setItem("agroverse:bi-question", JSON.stringify({ user: user.id, org: org.id, prompt, filters }));
      router.push("/ask?bi=1");
    } catch { setError("Unable to prepare the ASK handoff in this browser."); }
  }
  const parties = current?.parties ?? emptyParties;
  const m = current?.data.metrics;
  const cards: [string, string, string, ("rfqs" | "quotations" | "orders")?][] = [
    ["Active buyers", "active_buyers", "Organizations with RFQ activity"],
    ["Active suppliers", "active_suppliers", "Organizations with quotation activity"],
    ["Active RFQs", "active_rfqs", "Open, quoted or negotiating", "rfqs"],
    ["Pending quotations", "pending_quotations", "Submitted or under review", "quotations"],
    ["Agreed orders", "orders", "Excludes canceled orders", "orders"],
    ["Shipments", "shipments", "Non-canceled shipments on period orders"],
    ["RFQ conversion", "conversion_pct", "RFQs linked to non-canceled orders"],
  ];
  return <div className="bi-shell">
    <header className="bi-header"><div><p className="bi-eyebrow">Workspace analytics</p>
      <h1>Business Intelligence</h1><p>Explore recorded procurement, supplier and trade activity for your organization.</p></div>
      <div className="bi-actions"><button onClick={ask} disabled={!current}>Ask AI about metrics</button>
        <button onClick={() => void action(() => download("csv"))} disabled={!current}>Export CSV</button>
        <button onClick={() => void action(() => download("pdf"))} disabled={!current}>Export PDF</button></div>
    </header>
    <form className="bi-panel bi-filters" onSubmit={apply}>
      <div className="bi-row"><h2>Reporting filters</h2><button type="button" onClick={() => {
        const f = defaultFilters(); setDraft(f); setFilters(f); setSupplierOffset(0); setRecordOffset(0);
      }}>Reset</button></div>
      <div className="bi-fields">
        <label>From (UTC)<input type="date" required value={draft.start} onChange={e => field("start", e.target.value)} /></label>
        <label>To (UTC)<input type="date" required value={draft.end} onChange={e => field("end", e.target.value)} /></label>
        <label>Commodity slug<input placeholder="e.g. rice" value={draft.commodity} onChange={e => field("commodity", e.target.value.trim())} /></label>
        <label>Supplier<select value={draft.supplier ?? ""} onChange={e => field("supplier", e.target.value || null)}>
          <option value="">All suppliers</option>{parties.suppliers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>Buyer<select value={draft.buyer ?? ""} onChange={e => field("buyer", e.target.value || null)}>
          <option value="">All buyers</option>{parties.buyers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>Origin country<input placeholder="Recorded country or code" value={draft.origin} onChange={e => field("origin", e.target.value)} /></label>
        <label>Destination country<input placeholder="Recorded country or code" value={draft.destination} onChange={e => field("destination", e.target.value)} /></label>
        <label>Order status<select value={draft.order_status} onChange={e => field("order_status", e.target.value)}>
          <option value="">All statuses</option>{["agreed", "docs_pending", "in_preparation", "dispatched", "delivered", "cancelled"].map(s => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</select></label>
        <label>RFQ status<select value={draft.rfq_status} onChange={e => field("rfq_status", e.target.value)}>
          <option value="">All statuses</option>{["open", "quoted", "negotiating", "awarded", "closed", "cancelled"].map(s => <option key={s} value={s}>{s}</option>)}</select></label>
      </div>
      <div className="bi-row"><label className="bi-check"><input type="checkbox" checked={draft.include_demo} onChange={e => field("include_demo", e.target.checked)} /> Include synthetic records</label>
        <button className="bi-primary" type="submit">Apply filters</button></div>
    </form>
    {error && <div className="bi-error" role="alert">{error} <button onClick={refresh}>Retry</button></div>}
    {notice && <p role="status">{notice}</p>}
    {!current && !error && <p role="status">Loading authorized analytics…</p>}
    {current && m && <>
      <p className="bi-muted">Generated {new Date(current.data.generated_at).toLocaleString()} · {filters.start} to {filters.end} UTC
        {filters.include_demo && " · Synthetic records included"}</p>
      {layout.map(w => <section key={w} className="bi-panel bi-section"><h2>{labels[w]}</h2>
        {w === "overview" && <div className="bi-cards">{cards.map(([title, k, sub, link]) =>
          <div className="bi-kpi" key={k}><span>{title}</span><strong>{metric(m[k])}{k === "conversion_pct" && m[k] != null ? "%" : ""}</strong>
            <small>{sub}</small>{link && <button onClick={() => drill(link)}>View records</button>}</div>)}</div>}
        {w === "procurement" && <>
          <p>RFQs created by UTC week. Quantities retain their recorded units.</p>
          {current.data.trend.length ? <div className="bi-chart" aria-label="Weekly RFQ counts">{current.data.trend.map(t =>
            <button key={t.week} onClick={() => drillWeek(t.week)} aria-label={`Week of ${t.week}, ${t.rfqs} RFQs. View records.`}>
              <span>{t.week}</span><meter min={0} max={Math.max(...current.data.trend.map(x => x.rfqs), 1)} value={t.rfqs} /><b>{t.rfqs}</b>
            </button>)}</div> : <p>No RFQs in this period.</p>}
          <p>Mean first quotation response · {metric(m.response_hours)} hours · {metric(m.response_observations)} observations</p>
          <p>Largest supplier share by order count · {metric(m.largest_supplier_pct)}{m.largest_supplier_pct != null && "%"}</p>
          {current.data.volume.length ? <div className="bi-table"><table><thead><tr><th>Commodity</th><th>Quantity</th><th>Unit</th><th>Orders</th></tr></thead>
            <tbody>{current.data.volume.map(v => <tr key={v.commodity + v.unit}><td>{v.commodity}</td><td>{v.quantity}</td><td>{v.unit}</td><td>{v.observations}</td></tr>)}</tbody></table></div> : <p>No recorded order quantities.</p>}
          <div className="bi-actions">{(["rfqs", "quotations", "orders"] as const).map(k => <button key={k} onClick={() => drill(k)}>View {k}</button>)}</div>
        </>}
        {w === "suppliers" && <>
          <p>Delivery uses shipments with both arrival dates. Small samples require review.</p>
          {current.suppliers.items.length ? <div className="bi-table"><table><thead><tr><th>Supplier</th><th>Response hours</th><th>Accepted quotes</th><th>Delivered orders</th><th>On time</th><th>Documents verified</th><th>Quantity issues</th></tr></thead>
            <tbody>{current.suppliers.items.map(s => <tr key={s.id}><td><button onClick={() => drillSupplier(s.id)}>{s.name}</button><br /><small>{s.verification_status ?? "Status unavailable"}</small></td><td>{metric(s.response_hours)} (n={s.response_observations})</td>
              <td>{s.accepted_quotations}/{s.quotation_observations}</td><td>{s.delivered_orders}/{s.orders}</td>
              <td>{metric(s.on_time_pct)}{s.on_time_pct != null ? "%" : ""} (n={s.delivery_observations})</td>
              <td>{metric(s.verified_documents)}/{metric(s.document_observations)}</td><td>{s.recorded_quantity_issues}</td></tr>)}</tbody></table></div> : <p>No supplier observations.</p>}
          <div className="bi-actions"><button disabled={!supplierOffset} onClick={() => setSupplierOffset(Math.max(0, supplierOffset - 10))}>Previous</button>
            <button disabled={supplierOffset + 10 >= current.suppliers.total} onClick={() => setSupplierOffset(supplierOffset + 10)}>Next</button></div>
        </>}
        {w === "lanes" && <>
          <p>External trade observations are separate from marketplace orders. Choose a commodity and country to load recorded sources.</p>
          {current.data.external_trade.length ? current.data.external_trade.map((v, i) => <p key={i}>
            {v.reporter} / {v.partner} · {v.flow} · {v.year}{v.month ? "-" + v.month : ""} · {metric(v.value_usd)} USD · {metric(v.quantity)} {v.unit}
            {v.is_demo && " · Synthetic"}{v.is_estimate && " · Estimate"} · retrieved {new Date(v.retrieved_at).toLocaleDateString()} ·
            {v.source_url ? <a href={v.source_url} target="_blank" rel="noreferrer">{v.source}</a> : v.source}</p>) : <p>No matching external observations available.</p>}
          <Link href="/trade-intelligence">Open Trade Intelligence</Link>
        </>}
        {w === "documents" && <p>{m.document_observations == null ? "Document analytics require permission." :
          `${metric(m.verified_documents)} of ${metric(m.document_observations)} order checklist entries verified.`}</p>}
        {w === "research" && <p>{m.research ? Object.entries(m.research).map(([s, n]) => `${s}: ${n}`).join(" · ") || "No research jobs in period." : "Research analytics require permission."}</p>}
        {w === "financial" && <><p>Agreed order values are recorded commitments. Currencies remain separate.</p>
          {Object.entries(current.data.financial).map(([k, rows]) => <div key={k}><h3>{k.replaceAll("_", " ")}</h3>
            {rows === null ? <p>Financial permission required.</p> : rows.length ? rows.map((r, i) => <p key={i}>
              {r.commodity && r.commodity + " · "}{r.currency} {r.amount ?? r.estimated ?? (r.amount_minor + " minor units")} · n={r.observations}
              {r.simulated !== undefined && (r.simulated ? " · Simulated" : " · Recorded invoice")}{r.basis && " · " + r.basis}</p>) : <p>No recorded observations.</p>}</div>)}</>}
        {w === "alerts" && <>{current.data.alerts.length ? current.data.alerts.map(a => <div className="bi-row" key={a.key}>
          <Link href={a.url}>{a.rule}</Link><button disabled={a.acknowledged} onClick={() => void action(async () => {
            await biApi.send("/alerts/ack", "POST", { key: a.key, filters }); refresh(); setNotice("Alert acknowledged.");
          })}>{a.acknowledged ? "Acknowledged" : "Acknowledge"}</button></div>) : <p>No alerts from the current rules.</p>}</>}
      </section>)}
      {kind && <section className="bi-panel bi-section" id="bi-records"><div className="bi-row"><h2>Supporting {kind}</h2>
        <button onClick={() => setKind(null)}>Close</button></div>
        {records?.key !== recordKey ? <p role="status">Loading records…</p> : records.page.items.length ?
          records.page.items.map(r => <p key={r.id}><Link href={r.url}>{r.title}</Link> · {r.status} · {r.created_at.slice(0, 10)}</p>) : <p>No matching records.</p>}
        <div className="bi-actions"><button disabled={!recordOffset} onClick={() => setRecordOffset(Math.max(0, recordOffset - 10))}>Previous</button>
          <button disabled={!records || records.key !== recordKey || recordOffset + 10 >= records.page.total} onClick={() => setRecordOffset(recordOffset + 10)}>Next</button></div>
      </section>}
      <details className="bi-panel bi-section"><summary>Customize and save dashboard</summary>
        <div className="bi-stack">{[...layout, ...widgets.filter(w => !layout.includes(w))].map(w => {
          const index = layout.indexOf(w); return <div className="bi-row" key={w}><label className="bi-check">
            <input type="checkbox" checked={index >= 0} onChange={() => setLayout(old => index >= 0 ? old.filter(x => x !== w) : [...old, w])} />{labels[w]}</label>
            {index >= 0 && <div className="bi-actions"><button disabled={index === 0} onClick={() => move(index, -1)}>Up</button>
              <button disabled={index === layout.length - 1} onClick={() => move(index, 1)}>Down</button></div>}</div>;
        })}</div>
        <div className="bi-fields"><label>View name<input value={name} maxLength={160} onChange={e => setName(e.target.value)} /></label>
          <label className="bi-check"><input type="checkbox" checked={shared} onChange={e => setShared(e.target.checked)} /> Share layout with organization</label></div>
        <button disabled={name.trim().length < 2 || !layout.length} onClick={() => void action(async () => {
          await biApi.send("/views", "POST", { name, visibility: shared ? "organization" : "private", filters, widgets: layout });
          setName(""); refresh(); setNotice("Dashboard view saved.");
        })}>Save new view</button>
        {current.views.map(v => <div className="bi-row" key={v.id}><button onClick={() => applyView(v)}>{v.name} · {v.visibility}</button>
          {v.can_edit && <button onClick={() => { if (window.confirm("Delete this saved view?")) void action(async () => {
            await biApi.send("/views/" + v.id, "DELETE"); refresh(); setNotice("View deleted.");
          }); }}>Delete</button>}</div>)}
      </details>
      <section className="bi-panel bi-section"><h2>Scheduled insights</h2><p>Local summaries use a rolling period and remain in this workspace.</p>
        <div className="bi-fields"><label>Summary type<select value={insight} onChange={e => setInsight(e.target.value as typeof insight)}>
          <option value="procurement">Procurement</option><option value="suppliers">Supplier review</option>
          <option value="trade_lanes">Trade lanes</option><option value="documents">Outstanding documents</option></select></label>
          <label>Frequency<select value={cadence} onChange={e => setCadence(e.target.value as typeof cadence)}>
            <option value="weekly">Weekly</option><option value="every_30_days">Every 30 days</option></select></label></div>
        <button onClick={() => void action(async () => {
          await biApi.send("/schedules", "POST", { name: labels[insight === "documents" ? "documents" : insight === "suppliers" ? "suppliers" : insight === "trade_lanes" ? "lanes" : "procurement"],
            cadence, insight, window_days: Math.min(367, Math.max(1, Math.round((Date.parse(filters.end) - Date.parse(filters.start)) / 86400000) + 1)), filters });
          refresh(); setNotice("Local summary schedule created.");
        })}>Schedule current filters</button>
        {current.schedules.map(s => <div className="bi-row" key={s.id}><span>{s.name} · {s.status}
          {s.kind === "run" && s.data.generated_at && " · " + new Date(s.data.generated_at).toLocaleString()}
          {s.kind === "schedule" && s.next_at && " · Next " + new Date(s.next_at).toLocaleString()}
          {s.data.last_error && " · " + s.data.last_error}</span>
          {s.kind === "run" ? <div className="bi-actions">
            {s.status === "completed" && <details><summary>Summary</summary>
              {s.data.generated_at && <p>Generated {new Date(s.data.generated_at).toLocaleString()}</p>}
              <pre>{JSON.stringify(s.data.insight === "suppliers" ? s.data.suppliers :
                s.data.insight === "trade_lanes" ? s.data.external_trade : s.data.metrics, null, 2)}</pre></details>}
            {["queued", "running", "failed", "cancelled"].includes(s.status) && <button onClick={() => void action(async () => {
              const operation = ["queued", "running"].includes(s.status) ? "cancel" : "retry";
              await biApi.send("/runs/" + s.id + "/" + operation, "POST"); refresh();
              setNotice(operation === "cancel" ? "Cancellation requested." : "Summary queued for retry.");
            })}>{["queued", "running"].includes(s.status) ? "Cancel" : "Retry"}</button>}
          </div> :
            <div className="bi-actions"><button onClick={() => void action(async () => {
              await biApi.send("/schedules/" + s.id, "PATCH", { status: s.status === "active" ? "paused" : "active" }); refresh();
            })}>{s.status === "active" ? "Pause" : "Resume"}</button><button onClick={() => {
              if (window.confirm("Delete this schedule?")) void action(async () => { await biApi.send("/schedules/" + s.id, "DELETE"); refresh(); });
            }}>Delete</button></div>}</div>)}
      </section>
      <section className="bi-panel bi-section"><h2>Research report</h2><button onClick={() => void action(async () => {
        const r = await biApi.send<{ id: string }>("/reports", "POST", { title: "Business intelligence summary", filters });
        router.push("/research-reports/" + r.id);
      })}>Save report draft</button></section>
      <details className="bi-panel bi-section"><summary>Metric definitions and limitations</summary>
        {Object.entries(current.data.definitions).map(([k, v]) => <p key={k}><b>{k.replaceAll("_", " ")}</b> · {v}</p>)}
        <p>Missing observations display as —. Dates use UTC. Counts reflect recorded data and do not establish causation.</p>
      </details>
    </>}
  </div>;
}
