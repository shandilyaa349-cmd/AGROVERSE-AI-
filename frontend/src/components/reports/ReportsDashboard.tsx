"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FileText, Plus, Search } from "lucide-react";
import { reportsApi, type ReportList, type SourceKind, type Template } from "@/lib/research-reports";
import { askApi } from "@/lib/ask-api";
import type { AskJob } from "@/lib/ask-types";

const kinds: Array<[SourceKind, string]> = [["ask", "ASK research"], ["market", "Trade Intelligence report"],
  ["suppliers", "Supplier listings"], ["shipment", "Shipment record"]];
const errorText = (e: unknown) => e instanceof Error ? e.message : "Request failed. Try again.";
const date = (s: string) => new Date(s).toLocaleDateString();

function CreateReport({ initialKind, initialId, close }: { initialKind: SourceKind | ""; initialId: string; close: () => void }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [title, setTitle] = useState("");
  const [template, setTemplate] = useState("market");
  const [commodity, setCommodity] = useState("");
  const [country, setCountry] = useState("");
  const [kind, setKind] = useState<SourceKind | "">(initialKind);
  const [selected, setSelected] = useState<string[]>(initialId ? [initialId] : []);
  const [query, setQuery] = useState("");
  const [sources, setSources] = useState<Array<{ id: string; title: string }>>([]);
  const [sourceOffset, setSourceOffset] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  useEffect(() => { void reportsApi.templates().then(setTemplates).catch(e => setError(errorText(e))); }, []);
  useEffect(() => {
    if (!kind) return;
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      void reportsApi.sources(kind, query, sourceOffset).then(items => { if (active) setSources(items); })
        .catch(e => { if (active) { setSources([]); setError(errorText(e)); } })
        .finally(() => { if (active) setLoading(false); });
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [kind, query, sourceOffset]);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (kind && !selected.length) { setError("Select a source or choose a blank draft."); return; }
    setBusy(true); setError("");
    try {
      const result = await reportsApi.create({ title, template, commodity, country,
        ...(kind ? { source: { kind, ids: selected } } : {}) });
      router.push("/research-reports/" + result.id);
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  return <dialog ref={dialog} className="report-dialog" onCancel={e => { e.preventDefault(); if (!busy) close(); }}>
    <form onSubmit={create}>
      <header><h2>Create research report</h2><button type="button" onClick={close} disabled={busy}>Close</button></header>
      <p>Start a private draft from recorded evidence or a blank template.</p>
      <label>Report title<input required minLength={3} maxLength={200} value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Template<select value={template} onChange={e => setTemplate(e.target.value)}>
        {templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
      </select></label>
      <div className="report-fields"><label>Commodity<input maxLength={100} value={commodity} onChange={e => setCommodity(e.target.value)} /></label>
        <label>Country<input maxLength={100} value={country} onChange={e => setCountry(e.target.value)} /></label></div>
      <label>Source<select value={kind} onChange={e => {
        setKind(e.target.value as SourceKind | ""); setSelected([]); setQuery(""); setSourceOffset(0); setSources([]); setError("");
      }}><option value="">Blank draft</option>{kinds.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></label>
      {kind && <fieldset><legend>Select {kind === "suppliers" ? "up to four listings" : "one record"}</legend>
        <label>Search source records<input value={query} onChange={e => { setQuery(e.target.value); setSourceOffset(0); }} /></label>
        {selected.length > 0 && <p role="status">{selected.length} selected <button type="button" onClick={() => setSelected([])}>Clear</button></p>}
        {loading ? <p role="status">Loading sources…</p> : sources.length ? <div className="report-source-options">
          {sources.map(s => <label key={s.id}><input type={kind === "suppliers" ? "checkbox" : "radio"} name="source"
            checked={selected.includes(s.id)} onChange={e => setSelected(prev => kind !== "suppliers" ? [s.id] :
              e.target.checked ? [...prev, s.id].slice(0, 4) : prev.filter(id => id !== s.id))} />{s.title}</label>)}
        </div> : <p>No matching source records.</p>}
        <div className="report-actions"><button type="button" disabled={!sourceOffset} onClick={() => setSourceOffset(Math.max(0, sourceOffset-50))}>Previous</button>
          <button type="button" disabled={sources.length < 50} onClick={() => setSourceOffset(sourceOffset+50)}>Next</button></div>
      </fieldset>}
      {error && <p role="alert" className="report-error">{error}</p>}
      <button className="report-primary" disabled={busy || !templates.length}>{busy ? "Creating…" : "Create draft"}</button>
    </form>
  </dialog>;
}

export function ReportsDashboard() {
  const params = useSearchParams();
  const initialKind = kinds.some(([k]) => k === params.get("kind")) ? params.get("kind") as SourceKind :
    params.get("job") ? "ask" : "";
  const initialId = params.get("id") || params.get("job") || "";
  const [creating, setCreating] = useState(Boolean(initialKind && initialId));
  const [q, setQ] = useState("");
  const [commodity, setCommodity] = useState("");
  const [country, setCountry] = useState("");
  const [status, setStatus] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<ReportList | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [jobs, setJobs] = useState<AskJob[]>([]);
  const [jobError, setJobError] = useState("");
  const [jobRefresh, setJobRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    void askApi.listJobs().then(items => {
      if (active) { setJobs(items.slice(0, 8)); setJobError(""); }
    }).catch(e => { if (active) setJobError(errorText(e)); });
    return () => { active = false; };
  }, [jobRefresh]);
  useEffect(() => {
    if (!jobs.some(j => j.status === "queued" || j.status === "running")) return;
    const timer = window.setInterval(() => setJobRefresh(v => v+1), 10000);
    return () => window.clearInterval(timer);
  }, [jobs]);
  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      const p = new URLSearchParams({ q, commodity, country, offset: String(offset), limit: "20" });
      if (status) p.set("status", status);
      if (since) p.set("since", since + "T00:00:00Z");
      if (until) p.set("until", until + "T23:59:59Z");
      void reportsApi.list(p).then(r => { if (active) { setData(r); setError(""); } })
        .catch(e => { if (active) setError(errorText(e)); });
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [q, commodity, country, status, since, until, offset, retry]);
  function resetPage() { setOffset(0); }
  return <main className="reports-page">
    <header className="reports-heading"><div><p className="report-eyebrow">Trade intelligence</p>
      <h1>Research Reports</h1><p>Organize, review and export evidence-backed agricultural research.</p>
      <Link href="/ask?mode=research" className="report-back">Start AI research in ASK →</Link></div>
      <button className="report-primary" onClick={() => setCreating(true)}><Plus size={18} /> New report</button></header>
    <section className="report-panel" aria-label="Report library">
      <div className="report-filters">
        <label><span><Search size={16} /> Search reports</span><input value={q} onChange={e => { setQ(e.target.value); resetPage(); }} /></label>
        <label>Commodity<input value={commodity} onChange={e => { setCommodity(e.target.value); resetPage(); }} /></label>
        <label>Country<input value={country} onChange={e => { setCountry(e.target.value); resetPage(); }} /></label>
        <label>Status<select value={status} onChange={e => { setStatus(e.target.value); resetPage(); }}>
          <option value="">All statuses</option><option value="draft">Draft</option><option value="finalized">Finalized</option></select></label>
        <label>Updated from<input type="date" value={since} onChange={e => { setSince(e.target.value); resetPage(); }} /></label>
        <label>Updated through<input type="date" value={until} onChange={e => { setUntil(e.target.value); resetPage(); }} /></label>
      </div>
      {error ? <p role="alert" className="report-error">{error} <button onClick={() => setRetry(retry+1)}>Retry</button></p> :
        !data ? <p role="status">Loading reports…</p> : !data.items.length ? <p>No reports match these filters. Create a draft to get started.</p> :
          <ul className="report-list">{data.items.map(r => <li key={r.id}><FileText size={22} aria-hidden="true" />
            <div><Link href={"/research-reports/" + r.id}>{r.title}</Link><p>{[r.commodity, r.country].filter(Boolean).join(" · ") || "Scope not set"} · {r.owner || "Owner unavailable"}</p></div>
            <span className="report-badge">{r.status}</span><small>Updated {date(r.updated_at)}</small></li>)}</ul>}
      {data && <div className="report-actions"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset-20))}>Previous</button>
        <span>{data.total} reports</span><button disabled={offset+20 >= data.total} onClick={() => setOffset(offset+20)}>Next</button></div>}
    </section>
    <section className="report-panel report-activity" aria-label="Recent ASK research">
      <h2>Recent ASK research</h2>
      {jobError ? <p role="alert">{jobError} <button onClick={() => setJobRefresh(v => v+1)}>Retry</button></p> :
        !jobs.length ? <p>No recent research jobs to show.</p> : <ul className="report-list">{jobs.map(j => <li key={j.id}>
          <div><strong>Research {j.id.slice(0, 8)}</strong><p>{j.provider_used || "Runtime pending"}</p></div>
          <span className="report-badge">{j.status}</span>
          {(j.status === "completed" || j.status === "partial") && <Link href={"/research-reports?job=" + j.id}>Build draft</Link>}
          {j.conversation_id && <Link href={"/ask?conv=" + j.conversation_id}>Open conversation</Link>}
          {j.status === "failed" && <small>{j.error_message || "Research failed. Retry in ASK."}</small>}
        </li>)}</ul>}
      <button onClick={() => setJobRefresh(v => v+1)}>Refresh research status</button>
    </section>
    {creating && <CreateReport initialKind={initialKind} initialId={initialId} close={() => setCreating(false)} />}
  </main>;
}
