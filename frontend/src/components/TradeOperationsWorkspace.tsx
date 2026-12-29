"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUpRight, ClipboardList, Download, FileText, Ship, Sparkles, TriangleAlert } from "lucide-react";
import { useTradeSubmission } from "@/components/trade/useTradeSubmission";
import { validTradeDecimal } from "@/lib/trade-validation";
import { apiFetch } from "@/lib/api";
import { saveHomeAskDraft } from "@/lib/ask-draft";
import { useAuth } from "@/lib/auth";
import type { OrderOut, PaginatedResponse } from "@/lib/types";

const BASE = "/trade-operations";
const steps = ["planned", "documents_prepared", "dispatched", "in_transit", "arrived", "delivered"];
const kinds = ["commercial_invoice", "packing_list", "certificate_of_origin", "bill_of_lading", "certificate_of_analysis", "phytosanitary", "insurance"];
const label = (s: string) => s.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
const day = (s?: string | null) => s ? s.slice(0, 10) : "Not recorded";
type Shipment = { id: string; order_id: string; commodity: string; quantity: string; unit: string; origin: string; destination: string; transport_mode: string; carrier?: string; reference?: string; incoterm: string; incoterms_edition?: string; named_place?: string; status: string; estimated_departure?: string; estimated_arrival?: string; actual_departure?: string; actual_arrival?: string; overdue?: boolean; is_demo?: boolean };
type Event = { id: string; status: string; source: string; occurred_at: string; recorded_at: string; actor_id: string; note?: string };
type Doc = { id: string; kind: string; version: number; shared: boolean; owner_org_id: string; status: string; review_note?: string };
type Check = { kind: string; requirement: string; source_url?: string | null; reviewed_at?: string | null; note: string };
type Issue = { id: string; kind: string; description: string; status: string; due_date?: string; assignee_id?: string; resolution?: string; history: { status: string; at: string }[] };
type Cost = { id: string; kind: string; amount: string; currency: string; basis: string; unit?: string };
type Detail = Shipment & { events: Event[]; documents: Doc[]; checklist: Check[]; issues: Issue[]; costs: Cost[]; documents_visible: boolean; is_demo: boolean; simulation_enabled: boolean; guidance: { title: string; url: string }[] };
type List = { items: Shipment[]; total: number };
type Overview = { active: number; overdue: number; pending_required_documents: number | null; upcoming: Shipment[]; recent: Event[]; checked_at: string;
  delivery_performance: { with_both_dates: number; arrived_by_estimate: number }; own_cost_totals: { basis: string; currency: string; amount: string }[] };

function message(e: unknown) { return e instanceof Error ? e.message : "The request could not be completed."; }
function val(f: FormData, k: string) { return String(f.get(k) ?? "").trim(); }
function optional(f: FormData, k: string) { return val(f, k) || null; }
function Field({ name, title, type = "text", required = false, placeholder, min, maxLength }: { name: string; title: string; type?: string; required?: boolean; placeholder?: string; min?: string; maxLength?: number }) {
  return <label className="grid gap-1 text-sm font-medium">{title}<input className="input" name={name} type={type} required={required} placeholder={placeholder} min={min} step={type === "number" ? "any" : undefined} maxLength={maxLength} /></label>;
}
function Select({ name, title, options }: { name: string; title: string; options: string[] }) {
  return <label className="grid gap-1 text-sm font-medium">{title}<select className="input" name={name}>{options.map(x => <option key={x} value={x}>{label(x)}</option>)}</select></label>;
}
function Badge({ children }: { children: React.ReactNode }) { return <span className="inline-flex rounded-full border border-brand/20 bg-brand/5 px-3 py-1 text-xs font-semibold text-brand">{children}</span>; }
async function download(path: string, filename: string) {
  const blob = await apiFetch<Blob>(path, { responseType: "blob" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function TradeOperationsWorkspace() {
  const router = useRouter(); const params = useSearchParams(); const id = params.get("shipment");
  const [filters, setFilters] = useState({ commodity: "", country: "", status: "" });
  const [filterDraft, setFilterDraft] = useState(filters);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [overviewError, setOverviewError] = useState("");
  const [reportDates, setReportDates] = useState({ start: "", end: "" });
  const [offset, setOffset] = useState(0); const [list, setList] = useState<List | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null); const [orders, setOrders] = useState<OrderOut[]>([]);
  const [creating, setCreating] = useState(false); const { busy, run } = useTradeSubmission();
  const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const [loading, setLoading] = useState(true);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [revision, setRevision] = useState(0);
  const query = new URLSearchParams({ offset: String(offset), limit: "30" });
  Object.entries(filters).forEach(([k, v]) => { if (v) query.set(k, v); });
  const queryString = query.toString();

  useEffect(() => {
    if (id) return;
    let active = true;
    void apiFetch<Overview>(BASE + "/overview").then(r => { if (active) { setOverview(r); setOverviewError(""); } })
      .catch(e => { if (active) setOverviewError(message(e)); });
    return () => { active = false; };
  }, [id, revision]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(async () => {
      if (!active) return;
      setLoading(true); setError(""); setDetail(null);
      try {
        const data = id ? await apiFetch<Detail>(BASE + "/shipments/" + encodeURIComponent(id)) : await apiFetch<List>(BASE + "/shipments?" + queryString);
        if (active) { if (id) setDetail(data as Detail); else setList(data as List); }
      } catch (e) { if (active) setError(message(e)); }
      finally { if (active) setLoading(false); }
    });
    return () => { active = false; };
  }, [id, queryString, revision]);
  const refresh = () => setRevision(v => v + 1);
  async function action(fn: () => Promise<unknown>, success: string, reload = true) {
    await run(async () => {
      setError(""); setNotice("");
      try {
        await fn(); setNotice(success);
        if (reload) { setLoading(true); refresh(); }
      } catch (e) { setError(message(e)); }
    });
  }
  async function startCreate() {
    setCreating(true); setError(""); setNotice("");
    try {
      const result = await apiFetch<PaginatedResponse<OrderOut> | OrderOut[]>("/orders");
      setOrders((Array.isArray(result) ? result : result.items).filter(o => ["agreed", "docs_pending", "in_preparation", "dispatched"].includes(o.status)));
    } catch (e) { setError(message(e)); }
  }
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget);
    if (!validTradeDecimal(val(f, "quantity"), 3, 11) || val(f, "origin").length < 2 || val(f, "destination").length < 2 ||
      (val(f, "estimated_departure") && val(f, "estimated_arrival") && val(f, "estimated_arrival") < val(f, "estimated_departure"))) {
      setError("Enter a positive quantity, origin and destination, and ensure arrival follows departure."); return;
    }
    await action(async () => {
      const row = await apiFetch<Detail>(BASE + "/shipments", { method: "POST", body: JSON.stringify({
        order_id: val(f, "order_id"), quantity: val(f, "quantity"), origin: val(f, "origin"), destination: val(f, "destination"),
        transport_mode: val(f, "transport_mode"), carrier: optional(f, "carrier"), reference: optional(f, "reference"),
        incoterms_edition: optional(f, "incoterms_edition"), named_place: optional(f, "named_place"),
        estimated_departure: optional(f, "estimated_departure"), estimated_arrival: optional(f, "estimated_arrival")
      }) });
      setCreating(false); router.push(BASE + "?shipment=" + row.id);
    }, "Shipment created.");
  }
  async function post(path: string, body: unknown, success: string, method = "POST") {
    await action(() => apiFetch(BASE + "/shipments/" + id + path, { method, body: JSON.stringify(body) }), success);
  }
  const exportReport = () => {
    const q = new URLSearchParams();
    Object.entries({ ...filters, ...reportDates }).forEach(([k, v]) => { if (v) q.set(k, v); });
    void action(() => download(BASE + "/report?" + q, "trade-operations.csv"), "Report downloaded.", false);
  };
  return <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 lg:py-10">
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="mb-2 text-xs font-bold uppercase tracking-widest text-brand">Trade workspace</p>
        <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">Trade operations</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted">Manage recorded shipments, trade documents and exceptions for your agreed orders.</p></div>
      {!id && <div className="flex flex-wrap gap-2"><button className="btn-secondary" disabled={busy} onClick={exportReport}><Download size={16} /> Export CSV</button>
        <button className="btn-primary" disabled={busy} onClick={() => void startCreate()}><Ship size={16} /> Create shipment</button></div>}
    </header>
    <div className="rounded-xl border border-brand/20 bg-brand/5 p-3 text-sm text-muted"><strong className="text-ink">Manual operations.</strong> Updates are entered by participants. Live carrier tracking, customs filing and payments are not connected.</div>
    {error && <div role="alert" className="rounded-lg border border-danger-line bg-danger-surface p-3 text-sm text-danger">{error} <button className="underline" onClick={refresh}>Retry</button></div>}
    {notice && <p role="status" className="text-sm text-brand">{notice}</p>}
    {creating && !id && <section className="panel space-y-4 p-5"><div className="flex justify-between gap-3"><h2 className="text-xl font-semibold">Plan a shipment</h2><button className="btn-secondary" onClick={() => setCreating(false)}>Close</button></div>
      <form onSubmit={create} className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-1 text-sm font-medium sm:col-span-2">Agreed order<select name="order_id" className="input" required defaultValue=""><option value="" disabled>Select an order</option>{orders.map(o => <option key={o.id} value={o.id}>{o.order_number} · {o.product_title} · {o.quantity} {o.unit}</option>)}</select></label>
        {!orders.length && <p className="text-sm text-muted sm:col-span-2">No eligible orders loaded. <Link className="underline" href="/orders">Review agreed orders</Link></p>}
        <Field name="quantity" title="Quantity in order unit" type="number" min="0.001" required />
        <Field name="origin" title="Origin country" placeholder="IN" maxLength={80} required /><Field name="destination" title="Destination country" placeholder="AE" maxLength={80} required />
        <Select name="transport_mode" title="Transport mode" options={["sea", "air", "road", "rail", "multimodal", "other"]} />
        <Field name="carrier" title="Carrier (optional)" maxLength={160} /><Field name="reference" title="Shipment reference (optional)" maxLength={100} />
        <Field name="estimated_departure" title="Estimated departure" type="date" /><Field name="estimated_arrival" title="Estimated arrival" type="date" />
        <label className="grid gap-1 text-sm font-medium">Incoterms edition<select name="incoterms_edition" className="input"><option value="">Not recorded</option>{["2020", "2010", "2000"].map(x => <option key={x}>{x}</option>)}</select></label>
        <Field name="named_place" title="Named place" maxLength={160} />
        <div className="sm:col-span-2"><button className="btn-primary" disabled={busy || !orders.length}>Save shipment</button></div>
      </form></section>}
    {loading ? <p role="status" className="panel p-6 text-muted">Loading trade operations…</p> : id ? <>
      <button className="btn-secondary" onClick={() => { setNotice(""); router.push(BASE); }}><ArrowLeft size={16} /> All shipments</button>
      {detail && <ShipmentDetail key={detail.id + ":" + revision} d={detail} busy={busy} post={post} action={action} />}
    </> : <>
      {overviewError && <p role="alert" className="text-sm text-danger">Overview unavailable · {overviewError} <button className="underline" onClick={refresh}>Retry</button></p>}
      {overview && <section className="space-y-4" aria-label="Operations overview">
        <div className="grid gap-3 sm:grid-cols-3">{[["Active shipments", overview.active], ["Overdue arrivals", overview.overdue], ["Required documents pending", overview.pending_required_documents]].map(([title, value]) =>
          <div key={title} className="panel p-4"><p className="text-sm text-muted">{title}</p><p className="mt-1 text-3xl font-semibold text-ink">{value ?? "Restricted"}</p></div>)}</div>
        <div className="panel space-y-2 p-4"><h2 className="font-semibold">Upcoming arrivals</h2>
          {overview.upcoming.length ? overview.upcoming.map(s => <Link className="block text-sm text-brand underline" key={s.id} href={BASE + "?shipment=" + s.id}>{s.commodity} · {s.origin} → {s.destination} · {day(s.estimated_arrival)}</Link>) : <p className="text-sm text-muted">No future arrivals recorded.</p>}
          <p className="text-xs text-muted">Checked {day(overview.checked_at)} · Estimates are manually recorded.</p></div>
        <div className="grid gap-3 sm:grid-cols-2"><div className="panel p-4"><h2 className="font-semibold">Delivery performance</h2>
          <p className="text-sm text-muted">{overview.delivery_performance?.with_both_dates ? `${overview.delivery_performance.arrived_by_estimate} of ${overview.delivery_performance.with_both_dates} delivered shipments arrived by the estimate.` : "No delivered shipments with both arrival dates recorded."}</p></div>
          <div className="panel p-4"><h2 className="font-semibold">Your recorded costs</h2>{overview.own_cost_totals?.length ? overview.own_cost_totals.map(c => <p key={c.basis + c.currency} className="text-sm text-muted">{label(c.basis)} · {c.amount} {c.currency}</p>) : <p className="text-sm text-muted">No costs recorded.</p>}</div></div>
      </section>}
      <section className="panel space-y-4 p-5" aria-label="Shipment filters">
        <form className="grid gap-3 sm:grid-cols-3" onSubmit={e => { e.preventDefault(); setFilters(filterDraft); setOffset(0); }}>
          <label className="grid gap-1 text-sm font-medium">Commodity<input className="input" value={filterDraft.commodity} onChange={e => setFilterDraft(f => ({ ...f, commodity: e.target.value }))} placeholder="Rice" /></label>
          <label className="grid gap-1 text-sm font-medium">Country<input className="input" value={filterDraft.country} onChange={e => setFilterDraft(f => ({ ...f, country: e.target.value }))} placeholder="IN or AE" /></label>
          <label className="grid gap-1 text-sm font-medium">Status<select className="input" value={filterDraft.status} onChange={e => setFilterDraft(f => ({ ...f, status: e.target.value }))}><option value="">All statuses</option>{[...steps, "cancelled"].map(s => <option key={s} value={s}>{label(s)}</option>)}</select></label>
          <div className="flex gap-2 sm:col-span-3"><button className="btn-primary">Apply filters</button><button type="button" className="btn-secondary" onClick={() => { const empty = { commodity: "", country: "", status: "" }; setFilters(empty); setFilterDraft(empty); setOffset(0); }}>Reset</button></div>
        </form>
        <details><summary className="cursor-pointer text-sm text-brand">CSV report date range</summary><div className="mt-3 grid gap-3 sm:grid-cols-2">{(["start", "end"] as const).map(k => <label key={k} className="grid gap-1 text-sm">{label(k)} creation date<input className="input" type="date" value={reportDates[k]} onChange={e => setReportDates(d => ({ ...d, [k]: e.target.value }))} /></label>)}</div></details>
      </section>
      <section className="space-y-3"><div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-xl font-semibold">Shipment register</h2><span className="text-sm text-muted">{list?.total ?? 0} matching records</span></div>
        {!list?.items.length && <div className="panel p-6 text-sm text-muted">No shipments match. Create one from an agreed order or adjust your filters.</div>}
        {list?.items.map(s => <Link key={s.id} href={BASE + "?shipment=" + s.id} className="panel block space-y-3 p-5 transition hover:border-brand">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-lg font-semibold">{s.commodity}</h3><div className="flex gap-2">{s.is_demo && <Badge>Demo data</Badge>}<Badge>{label(s.status)}</Badge></div></div>
          <p className="text-sm text-muted">{s.origin} → {s.destination} · {s.quantity} {s.unit} · {label(s.transport_mode)}</p>
          <p className="text-sm">Estimated arrival {day(s.estimated_arrival)} {s.overdue && <span className="font-semibold text-danger">· Overdue</span>}</p>
        </Link>)}
        <div className="flex gap-2"><button className="btn-secondary" disabled={!offset} onClick={() => setOffset(o => Math.max(0, o - 30))}>Previous</button>
          <button className="btn-secondary" disabled={!list || offset + 30 >= list.total} onClick={() => setOffset(o => o + 30)}>Next</button></div>
      </section>
      {!!overview?.recent.length && <section className="panel space-y-2 p-4"><h2 className="font-semibold">Recent recorded updates</h2>{overview.recent.map(e => <p key={e.id} className="text-sm text-muted">{label(e.status)} · {label(e.source)} · {day(e.occurred_at)}</p>)}</section>}
    </>}
    {!id && <section className="panel space-y-3 p-5"><h2 className="font-semibold">Trade alerts</h2>
      {enabled === null ? <button className="btn-secondary" onClick={() => void action(async () => { const r = await apiFetch<{ enabled: boolean }>(BASE + "/notification-preference"); setEnabled(r.enabled); }, "Alert preference loaded.", false)}>Manage preferences</button> :
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={enabled} disabled={busy} onChange={e => { const next = e.target.checked; void action(async () => { await apiFetch(BASE + "/notification-preference", { method: "PUT", body: JSON.stringify({ enabled: next }) }); setEnabled(next); }, "Preference saved.", false); }} /> Receive in-app shipment alerts</label>}
    </section>}
  </div>;
}

type Action = (fn: () => Promise<unknown>, success: string, reload?: boolean) => Promise<void>;
type Post = (path: string, body: unknown, success: string, method?: string) => Promise<void>;

function ShipmentDetail({ d, busy, post, action }: { d: Detail; busy: boolean; post: Post; action: Action }) {
  const { org } = useAuth();
  const next = steps[steps.indexOf(d.status) + 1];
  const canAdvance = steps.includes(d.status) && d.status !== "delivered";
  const path = BASE + "/shipments/" + d.id;
  function submit(e: FormEvent<HTMLFormElement>, handler: (f: FormData) => Promise<unknown>) {
    e.preventDefault(); const form = new FormData(e.currentTarget); void handler(form);
  }
  return <div className="space-y-5">
    <section className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-widest text-brand">Shipment record {d.is_demo && "· Demo data"}</p>
        <h2 className="mt-1 text-2xl font-semibold">{d.commodity}</h2></div><Badge>{label(d.status)}</Badge></div>
      <p>{d.quantity} {d.unit} · {d.origin} → {d.destination} · {label(d.transport_mode)}</p>
      <p className="text-sm text-muted">{d.incoterm} {d.incoterms_edition} {d.named_place} · Carrier {d.carrier || "not recorded"} · Reference {d.reference || "not recorded"}</p>
      <div className="grid gap-3 sm:grid-cols-2"><p className="text-sm">Estimated departure {day(d.estimated_departure)}<br />Actual departure {day(d.actual_departure)}</p>
        <p className="text-sm">Estimated arrival {day(d.estimated_arrival)}<br />Actual arrival {day(d.actual_arrival)}</p></div>
      <div className="flex flex-wrap gap-2"><Link className="btn-secondary" href={"/orders/" + d.order_id}>Open order</Link>
        <Link className="btn-secondary" href={"/inquiries?compose=1&order_id=" + d.order_id}>Message counterparty</Link>
        <Link className="btn-primary" href={"/ask?shipment=" + encodeURIComponent(d.id)} onClick={() => saveHomeAskDraft("Summarize this shipment, missing documents and recorded exceptions using the available evidence.")}><Sparkles size={16} /> Ask about shipment</Link>
      </div>
    </section>
    <section id="timeline" className="panel space-y-4 p-5"><h2 className="flex items-center gap-2 text-xl font-semibold"><Ship size={19} /> Shipment timeline</h2>
      <ol className="space-y-3 border-l-2 border-brand/25 pl-4">{d.events.map(e => <li key={e.id} className="text-sm">
        <strong>{label(e.status)}</strong> <Badge>{label(e.source)}</Badge><p className="text-muted">{day(e.occurred_at)} · Recorded by {e.actor_id}</p>{e.note && <p>{e.note}</p>}</li>)}</ol>
      {canAdvance && next && <form className="space-y-3 border-t border-brand/15 pt-4" onSubmit={e => submit(e, f => post("/events", { status: next, note: optional(f, "note"),
        occurred_at: val(f, "occurred_at") ? new Date(val(f, "occurred_at")).toISOString() : null }, "Milestone recorded."))}>
        <p className="text-sm font-medium">Record next milestone · {label(next)}</p><Field name="note" title="Shared milestone note (optional)" maxLength={1000} />
        <Field name="occurred_at" title="Actual time (local, optional)" type="datetime-local" />
        <button className="btn-primary" disabled={busy}>Record milestone</button></form>}
      {["planned", "documents_prepared"].includes(d.status) && <button className="btn-secondary" disabled={busy} onClick={() => {
        if (window.confirm("Cancel this shipment? Its allocation will be released.")) void post("/events", { status: "cancelled" }, "Shipment cancelled.");
      }}>Cancel shipment</button>}
      {d.simulation_enabled && canAdvance && next && <button className="btn-secondary" disabled={busy} onClick={() => void post("/simulated-events",
        { status: next, external_id: "local-" + next, note: "Local demo fixture" }, "Simulated milestone recorded.")}>Simulate next milestone · demo only</button>}
    </section>
    <section className="panel space-y-4 p-5"><h2 className="flex items-center gap-2 text-xl font-semibold"><FileText size={19} /> Trade documents</h2>
      {!d.documents_visible ? <p className="text-sm text-muted">Your role cannot view documents.</p> : <>
        <p className="text-sm text-muted">Files stay private to your organization until explicitly shared with the order counterparty.</p>
        {d.documents.length ? d.documents.map(doc => <div key={doc.id} className="space-y-2 rounded-lg border border-brand/15 p-3 text-sm">
          <strong>{label(doc.kind)} · v{doc.version}</strong> <Badge>{label(doc.status)}</Badge> <Badge>{doc.shared ? "Shared" : "Private"}</Badge>
          {doc.review_note && <p>{doc.review_note}</p>}
          <div className="flex flex-wrap gap-2"><button className="btn-secondary" disabled={busy} onClick={() => void action(() => download(path + "/documents/" + doc.id + "/download", label(doc.kind) + "-v" + doc.version), "Document downloaded.", false)}>Download</button>
            {!doc.shared && doc.owner_org_id === org?.id && <button className="btn-secondary" disabled={busy} onClick={() => {
              if (window.confirm("Share this document with the order counterparty? Sharing cannot be undone.")) void post("/documents/" + doc.id + "/share", { confirmed: true }, "Document shared.");
            }}>Share with counterparty</button>}</div>
          {doc.shared && doc.owner_org_id !== org?.id && doc.status === "uploaded" && <form className="grid gap-2" onSubmit={e => submit(e, f => post("/documents/" + doc.id + "/review", { status: val(f, "status"), note: val(f, "note") }, "Review recorded."))}>
            <p className="text-xs text-muted">Counterparty review only</p><Select name="status" title="Review decision" options={["reviewed", "rejected"]} />
            <Field name="note" title="Review reason" required maxLength={1000} /><button className="btn-secondary" disabled={busy}>Submit review</button></form>}
        </div>) : <p className="text-sm text-muted">No visible documents uploaded.</p>}
        <form className="grid gap-3 border-t border-brand/15 pt-4 sm:grid-cols-2" onSubmit={e => submit(e, f => action(async () => {
          await apiFetch(path + "/documents", { method: "POST", body: f });
        }, "Document uploaded."))}>
          <Select name="kind" title="Document type" options={kinds} />
          <label className="grid gap-1 text-sm font-medium">Private file<input name="file" className="input" type="file" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx,.csv,.txt" required /></label>
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><input name="shared" type="checkbox" value="true" /> Share with the order counterparty on upload</label>
          <div><button className="btn-primary" disabled={busy} onClick={e => {
            const form = e.currentTarget.form;
            if (form?.querySelector<HTMLInputElement>("[name=shared]")?.checked && !window.confirm("Upload and share this file with the order counterparty?")) e.preventDefault();
          }}>Upload document</button></div>
        </form>
      </>}
    </section>
    <section className="panel space-y-4 p-5"><h2 className="flex items-center gap-2 text-xl font-semibold"><ClipboardList size={20} aria-hidden="true" /> Document checklist</h2>
      <p className="text-sm text-muted">Requirements are conditional until reviewed for this lane and commodity. Confirm with a qualified adviser.</p>
      {d.guidance.map(g => <a key={g.url} className="inline-flex items-center gap-1 text-sm text-brand underline" href={g.url} target="_blank" rel="noreferrer">{g.title} <ArrowUpRight size={14} aria-hidden="true" /></a>)}
      <form className="space-y-3" onSubmit={e => submit(e, f => {
        const items = d.checklist.map(c => ({ kind: c.kind, requirement: val(f, "req-" + c.kind), source_url: optional(f, "url-" + c.kind),
          reviewed_at: optional(f, "date-" + c.kind), note: val(f, "note-" + c.kind) }));
        return post("/checklist", items, "Checklist updated.", "PUT");
      })}>
        {d.checklist.map(c => <details key={c.kind} className="rounded-lg border border-brand/15 p-3">
          <summary className="cursor-pointer text-sm font-medium">{label(c.kind)} · {label(c.requirement)} · {d.documents_visible ? (d.documents.some(doc => doc.kind === c.kind && ["uploaded", "reviewed"].includes(doc.status)) ? "Upload available" : "No visible upload") : "Restricted"}</summary>
          <div className="mt-3 grid gap-2 sm:grid-cols-2"><label className="grid gap-1 text-sm">Requirement<select className="input" name={"req-" + c.kind} defaultValue={c.requirement}>
            {["required", "conditional", "optional"].map(r => <option key={r}>{r}</option>)}</select></label>
            <label className="grid gap-1 text-sm">Official source URL<input className="input" name={"url-" + c.kind} type="url" defaultValue={c.source_url || ""} /></label>
            <label className="grid gap-1 text-sm">Reviewed date<input className="input" name={"date-" + c.kind} type="date" defaultValue={c.reviewed_at || ""} /></label>
            <label className="grid gap-1 text-sm">Review note<input className="input" name={"note-" + c.kind} defaultValue={c.note} maxLength={500} /></label>
          </div></details>)}
        <button className="btn-secondary" disabled={busy}>Save checklist</button>
      </form>
      <button className="btn-secondary" disabled={busy} onClick={() => {
        if (window.confirm("Save the recorded checklist as your organization's template for this commodity category and trade lane? Save edits first."))
          void action(() => apiFetch(path + "/checklist-template", { method: "PUT" }), "Lane template saved.");
      }}>Save recorded checklist as lane template</button>
    </section>
    <section className="panel space-y-4 p-5"><h2 className="flex items-center gap-2 text-xl font-semibold"><TriangleAlert size={19} /> Internal exceptions</h2>
      <p className="text-sm text-muted">Issue descriptions and resolution notes are visible only to your organization.</p>
      {d.issues.map(i => <div key={i.id} className="space-y-2 rounded-lg border border-brand/15 p-3 text-sm"><strong>{label(i.kind)}</strong> <Badge>{label(i.status)}</Badge>
        <p>{i.description}</p><p className="text-muted">Due {day(i.due_date)} · Assignee {i.assignee_id || "not assigned"}</p>
        <p className="text-muted">{i.history.map(h => label(h.status) + " · " + day(h.at)).join(" → ")}</p>
        {i.resolution && <p>Resolution · {i.resolution}</p>}
        {i.status !== "resolved" && <form className="grid gap-2" onSubmit={e => submit(e, f => post("/issues/" + i.id, { status: "resolved", resolution: val(f, "resolution") }, "Issue resolved.", "PATCH"))}>
          <Field name="resolution" title="Resolution notes" required maxLength={1000} /><button className="btn-secondary" disabled={busy}>Resolve issue</button></form>}
      </div>)}
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={e => submit(e, f => post("/issues", { kind: val(f, "kind"), description: val(f, "description"),
        due_date: optional(f, "due_date"), assignee_id: optional(f, "assignee_id") }, "Issue recorded."))}>
        <Select name="kind" title="Issue type" options={["delay", "missing_document", "quantity", "other"]} />
        <Field name="description" title="Description" required maxLength={1000} /><Field name="due_date" title="Due date" type="date" />
        <Field name="assignee_id" title="Team member ID (optional)" /><div><button className="btn-primary" disabled={busy}>Report issue</button></div>
      </form>
    </section>
    <section className="panel space-y-4 p-5"><h2 className="text-xl font-semibold">Recorded logistics costs</h2>
      <p className="text-sm text-muted">Private to your organization. No payments are initiated.</p>
      {d.costs.map(c => <p key={c.id} className="text-sm">{label(c.kind)} · {c.amount} {c.currency} {c.unit && "/ " + c.unit} · <Badge>{label(c.basis)}</Badge></p>)}
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={e => submit(e, f => post("/costs", { kind: val(f, "kind"), amount: val(f, "amount"),
        currency: val(f, "currency"), basis: val(f, "basis"), unit: optional(f, "unit") }, "Cost recorded."))}>
        <Select name="kind" title="Cost type" options={["freight", "insurance", "handling", "other"]} />
        <Field name="amount" title="Amount" type="number" min="0" required />
        <label className="grid gap-1 text-sm">Currency<select className="input" name="currency">{["INR", "USD", "AED", "EUR", "GBP"].map(c => <option key={c}>{c}</option>)}</select></label>
        <Select name="basis" title="Basis" options={["estimated", "actual"]} /><Field name="unit" title="Unit (optional)" maxLength={30} />
        <div><button className="btn-primary" disabled={busy}>Record cost</button></div>
      </form>
    </section>
  </div>;
}

