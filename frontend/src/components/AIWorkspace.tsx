"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, BookOpen, Bot, CalendarClock, FileText, History, LayoutDashboard, Menu, PanelLeftClose, PanelLeftOpen, Settings, Workflow, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { ASK_API_BASE } from "@/lib/ask-api";
import { saveHomeAskDraft } from "@/lib/ask-draft";
import { saveWorkspaceRfqFields } from "@/lib/trade-draft";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";

type Kind = "agent" | "workflow" | "template";
type Tab = "overview" | "agents" | "workflows" | "templates" | "history" | "reports" | "settings";
type Config = { description: string; instructions: string; inputs: string[]; steps: string[];
  allowed_tools: string[]; max_seconds: number; profile: string; model: string; defaults?: Record<string, string> };
type Definition = { ref: string; kind: Kind; name: string; status: string; visibility: string;
  version: number; builtin: boolean; favorite?: boolean; config: Config };
type Source = { title?: string; url?: string; retrieved_at?: string };
type Step = { kind: string; status: string; error?: string; approval_id?: string; events?: { type: string; at: string }[];
  output?: { answer?: string; sources?: Source[]; provider?: string; limitations?: string[];
    document_citations?: Record<string, unknown>[]; draft_fields?: Record<string, unknown> } };
type Run = { id: string; name: string; status: string; steps: Step[]; created_at: string;
  updated_at: string; inputs: Record<string, string | string[]>; saved: boolean; report?: { generated_at: string } | null;
  ref: string; visibility: string; is_owner: boolean };
type Schedule = { id: string; definition_id: string; status: string; next_at: string; interval_minutes: number | null; last_error: string | null };
type Overview = { conversations: { id: string; title: string; updated_at: string }[]; runs: Run[]; shared_reports: Run[];
  recent_jobs: { id: string; status: string; provider: string | null }[] };
type Editor = { ref?: string; version?: number; kind: Kind; name: string; status: string; visibility: string; config: Config };

const tabs: { id: Tab; label: string; icon: typeof Bot }[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard }, { id: "agents", label: "Agents", icon: Bot },
  { id: "workflows", label: "Workflows", icon: Workflow }, { id: "templates", label: "Templates", icon: BookOpen },
  { id: "history", label: "Task history", icon: History }, { id: "reports", label: "Reports", icon: FileText },
  { id: "settings", label: "Schedules", icon: Settings },
];
const tools: Record<string, string> = { commodity: "research", trade: "research", buyers: "research", suppliers: "research",
  compare: "marketplace", compare_available: "marketplace", quotations: "quotes", document: "documents", shipment: "shipments", rfq_draft: "draft", report: "report", review: "review" };
const permissions: Record<string, string> = { research: "research.run", marketplace: "marketplace.read",
  quotes: "quote.read", documents: "documents.read", shipments: "order.read", draft: "rfq.write",
  report: "research.read", review: "approvals.request" };
const outputs: Record<string, string> = { commodity: "Commodity evidence and gaps", trade: "Sourced trade findings",
  buyers: "Potential buyer leads", suppliers: "Supplier findings", compare: "Selected listing comparison",
  compare_available: "Available listing comparison", quotations: "Recorded quotation comparison",
  document: "Answers with document citations", shipment: "Recorded shipment summary",
  rfq_draft: "Unpublished RFQ fields", report: "Research report", review: "Review request" };
const emptyConfig: Config = { description: "", instructions: "", inputs: ["commodity", "origin", "destination"],
  steps: ["trade", "report"], allowed_tools: ["research", "report"], max_seconds: 60, profile: "local_only", model: "" };
const label = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const date = (s?: string) => s && !Number.isNaN(Date.parse(s)) ? new Date(s).toLocaleString() : "Unavailable";
const errorText = (e: unknown) => e instanceof Error ? e.message : "The workspace request failed.";
const safeUrl = (s?: string) => { if (s && /^\/(products|rfqs)\/[a-f0-9-]+$/.test(s)) return s;
  try { const u = new URL(s || ""); return ["https:", "http:"].includes(u.protocol) && !u.username && !u.password ? u.href : ""; } catch { return ""; } };
const key = () => globalThis.crypto.randomUUID();

function newEditor(kind: Kind = "agent"): Editor {
  return { kind, name: "", status: "draft", visibility: "private", config: { ...emptyConfig } };
}

export function AIWorkspace() {
  const [tab, setTab] = useState<Tab>("overview");
  const [menu, setMenu] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [definitions, setDefinitions] = useState<Definition[]>([]);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [selected, setSelected] = useState<Definition | null>(null);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [webConsent, setWebConsent] = useState(false);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [history, setHistory] = useState<{ version: number; revisions: { version: number; name: string; at: string }[] } | null>(null);
  const [taskId, setTaskId] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<Kind | "all">("all");
  const [favorites, setFavorites] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [scheduleAt, setScheduleAt] = useState("");
  const [interval, setInterval] = useState("");
  const [scheduleRef, setScheduleRef] = useState("");
  const [retryId, setRetryId] = useState("");
  const [loaded, setLoaded] = useState(false);
  const initialized = useRef(false);
  const [inputNames, setInputNames] = useState("");
  const selection = useAISelection();

  const refresh = useCallback(async () => {
    const [o, d, s] = await Promise.all([
      apiFetch<Overview>("/ai-workspace/overview"), apiFetch<Definition[]>("/ai-workspace/definitions"),
      apiFetch<Schedule[]>("/ai-workspace/schedules"),
    ]);
    setOverview(o); setDefinitions(d); setSchedules(s); setLoaded(true);
    return d;
  }, []);
  useEffect(() => {
    let live = true;
    queueMicrotask(() => { if (!live) return; void refresh().then(items => {
      if (!live || initialized.current) return;
      initialized.current = true;
      const p = new URLSearchParams(window.location.search);
      const requested = items.find(d => d.ref === p.get("agent"));
      const requestedTab = p.get("tab");
      if (requested) { setSelected(requested); setTab("agents");
        setInputs({ ...requested.config.defaults, ...Object.fromEntries(requested.config.inputs.filter(k => p.has(k)).map(k => [k, p.get(k) || ""])) }); }
      else if (tabs.some(t => t.id === requestedTab)) setTab(requestedTab as Tab);
    }).catch(e => { if (live) { setError(errorText(e)); setLoaded(true); } }); });
    return () => { live = false; };
  }, [refresh]);
  const active = overview?.runs.some(r => ["queued", "running", "waiting"].includes(r.status));
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => { void refresh().catch(e => setError(errorText(e))); }, 5000);
    return () => window.clearInterval(timer);
  }, [active, refresh]);

  async function action(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await fn(); await refresh(); } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  function navigate(t: Tab) {
    setTab(t); setMenu(false); setSelected(null); setEditor(null); setHistory(null); setTaskId(""); setRetryId("");
    setSearch(""); setFavorites(false); setCategory("all"); setError(""); setNotice("");
  }
  function pick(d: Definition) {
    setSelected(d); setInputs(d.config.defaults || {}); setWebConsent(false); setEditor(null); setTaskId(""); setRetryId("");
    selection.choose(d.config.model || "profile:" + d.config.profile);
    setError(""); setNotice("");
  }
  function runSelection() {
    const p = selection.params;
    const routing = p.routing as { allow_fallback: boolean; destinations: { model: string; budget_usd: number }[] };
    return { model: selection.provider ? selection.provider.id + "|" + selection.selection.split("|").slice(1).join("|") : "",
      profile: selection.profile === "auto" && !routing.destinations.length ? "local_only" : selection.profile,
      cloud_consent: routing.destinations.length > 0, cloud_budget_usd: Number(p.cloud_budget_usd || 0),
      allow_fallback: routing.allow_fallback, destinations: routing.destinations, web_consent: webConsent };
  }
  function start() {
    if (!selected || !selection.ready) return;
    const data = Object.fromEntries(selected.config.inputs.map(k => [k, k.endsWith("_ids")
      ? (inputs[k] || "").split(",").map(v => v.trim()).filter(Boolean) : (inputs[k] || "").trim()]));
    void action(async () => {
      const r = await apiFetch<Run>("/ai-workspace/runs", { method: "POST", headers: { "Idempotency-Key": key() },
        body: JSON.stringify({ ref: selected.ref, inputs: data, selection: runSelection() }) });
      setSelected(null); setTab("history"); setTaskId(r.id); setNotice("Task queued. Progress comes from the durable worker.");
    });
  }
  function edit(d?: Definition, clone = false) {
    setHistory(null); setSelected(null);
    setInputNames((d?.config.inputs || emptyConfig.inputs).join(", "));
    setEditor(d ? { ref: d.builtin || clone ? undefined : d.ref, version: d.builtin || clone ? undefined : d.version,
      kind: d.kind, name: clone ? d.name + " copy" : d.name, status: d.builtin || clone ? "draft" : d.status,
      visibility: d.builtin || clone ? "private" : d.visibility, config: { ...d.config } } : newEditor(
      tab === "workflows" ? "workflow" : tab === "templates" ? "template" : "agent"));
  }
  function saveEditor() {
    if (!editor) return;
    const { ref, version, ...body } = editor;
    const config = { ...body.config, allowed_tools: [...new Set(body.config.steps.map(s => tools[s]).filter(Boolean))] };
    void action(async () => {
      await apiFetch("/ai-workspace/definitions" + (ref ? "/" + ref : ""), {
        method: ref ? "PUT" : "POST", body: JSON.stringify({ ...body, config, ...(version ? { version } : {}) }),
      });
      setEditor(null); setNotice("Definition saved.");
    });
  }
  function changeConfig(patch: Partial<Config>) {
    setEditor(old => old ? { ...old, config: { ...old.config, ...patch } } : old);
  }
  function toggleFavorite(d: Definition) {
    void action(async () => { await apiFetch("/ai-workspace/favorites/" + encodeURIComponent(d.ref), { method: "PUT" }); });
  }
  function runAction(r: Run, op: "cancel" | "save-report" | "retry") {
    if (op === "cancel" && !window.confirm("Cancel this task?")) return;
    if (op === "retry" && !selection.ready) return;
    void action(async () => {
      const result = await apiFetch<Run>("/ai-workspace/runs/" + r.id + "/" + op, { method: "POST",
        ...(op === "retry" ? { headers: { "Idempotency-Key": key() }, body: JSON.stringify(runSelection()) } : {}) });
      if (op === "retry") { setTaskId(result.id); setRetryId(""); }
      setNotice(op === "save-report" ? "Report saved to your private workspace." : op === "cancel" ? "Task cancelled." : "Retry queued.");
    });
  }
  function shareReport(r: Run, share = true) {
    if (!window.confirm(share ? "Share this report and its inputs with authorized members of this organization?"
      : "Remove organization access to this report?")) return;
    void action(async () => {
      await apiFetch("/ai-workspace/runs/" + r.id + "/save-report", { method: "POST",
        body: JSON.stringify({ share_with_organization: share }) });
      setNotice(share ? "Report shared with the organization." : "Report is private.");
    });
  }
  function download(r: Run) {
    void action(async () => {
      const blob = await apiFetch<Blob>("/ai-workspace/runs/" + r.id + "/report", { responseType: "blob" });
      saveBlob(blob, "research-" + r.id + ".md");
    });
  }
  function saveBlob(blob: Blob, name: string) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = name; a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function downloadDocument(c: Record<string, unknown>) {
    if (typeof c.document_id !== "string" || !/^[a-f0-9-]{36}$/i.test(c.document_id)) return;
    const id = c.document_id;
    void action(async () => {
      const blob = await apiFetch<Blob>(ASK_API_BASE + "/documents/" + id + "/download", { responseType: "blob" });
      saveBlob(blob, String(c.title || "document"));
    });
  }
  function createSchedule() {
    if (!scheduleRef || !scheduleAt || !selection.ready) return;
    const d = definitions.find(x => x.ref === scheduleRef);
    if (!d) return;
    const data = Object.fromEntries(d.config.inputs.map(k => [k, k.endsWith("_ids")
      ? (inputs[k] || "").split(",").map(v => v.trim()).filter(Boolean) : (inputs[k] || "").trim()]));
    void action(async () => {
      await apiFetch("/ai-workspace/schedules", { method: "POST", body: JSON.stringify({
        definition_id: scheduleRef, inputs: data, next_at: new Date(scheduleAt).toISOString(),
        interval_minutes: interval ? Number(interval) : null, web_consent: webConsent,
      }) });
      setNotice("Local-only schedule saved."); setScheduleRef(""); setInputs({}); setWebConsent(false);
    });
  }
  function prepareSchedule(d: Definition) {
    if (!d.builtin) { setScheduleRef(d.ref); setSelected(null); setTab("settings"); setWebConsent(false); return; }
    void action(async () => {
      const saved = await apiFetch<Definition>("/ai-workspace/definitions", { method: "POST",
        body: JSON.stringify({ kind: d.kind, name: d.name + " schedule", status: "saved", visibility: "private", config: d.config }) });
      setScheduleRef(saved.ref); setSelected(null); setTab("settings"); setWebConsent(false);
      setNotice("Definition saved. Choose a start time to schedule it.");
    });
  }
  const renderInputs = (fields: string[]) => <div className="aw-fields">{fields.map(k =>
    <label key={k}>{label(k)} <span className="aw-muted">*</span><input required maxLength={1000} value={inputs[k] || ""}
      placeholder={k.endsWith("_ids") ? "Record IDs, comma separated" : k === "shipment_id" ? "Shipment ID" : label(k)}
      onChange={e => setInputs(old => ({ ...old, [k]: e.target.value }))} /></label>)}</div>;
  const renderConsent = () => <label className="aw-check"><input type="checkbox" checked={webConsent}
    onChange={e => setWebConsent(e.target.checked)} /> Allow public web research using the commodity, origin, destination and quantity fields.</label>;
  const list = definitions.filter(d => (tab === "overview" ? d.kind === "agent" && d.builtin :
    tab === "agents" ? d.kind === "agent" : tab === "workflows" ? d.kind === "workflow" : d.kind === "template") &&
    (!favorites || d.favorite) && (category === "all" || d.kind === category) &&
    (d.name + " " + d.config.description).toLowerCase().includes(search.toLowerCase()));
  const tasks = overview?.runs || [];
  const shared = overview?.shared_reports || [];
  const current = [...tasks, ...shared].find(r => r.id === taskId);

  function cards(items: Definition[]) {
    return <div className="aw-grid">{items.map(d => <article className="aw-card" key={d.ref}>
      <div className="aw-row"><span className="aw-tag">{label(d.kind)} · v{d.version}</span>
        <button type="button" aria-label={(d.favorite ? "Remove favorite " : "Favorite ") + d.name}
          onClick={() => toggleFavorite(d)} disabled={busy}>{d.favorite ? "★" : "☆"}</button></div>
      <h3>{d.name}</h3><p>{d.config.description || "Custom workspace definition."}</p>
      <p className="aw-muted">{d.config.steps.map(label).join(" → ")}</p>
      <details><summary>Inputs and permissions</summary>
        <p>Inputs · {d.config.inputs.map(label).join(", ") || "None"}</p>
        <p>Allowed tools · {d.config.allowed_tools.map(label).join(", ")}</p>
        <p>Permissions · {d.config.allowed_tools.map(t => permissions[t] || t).join(", ")}</p>
        <p>Expected output · {d.config.steps.map(s => outputs[s] || label(s)).join("; ")}</p>
        <p>Capabilities · Text generation where available and authorized {d.config.allowed_tools.map(label).join(", ")} tools</p>
        <p>Step limit · {d.config.max_seconds} seconds. Research steps use up to 10 records and 5 page fetches.</p>
      </details>
      <div className="aw-actions"><button type="button" className="aw-primary" disabled={d.status !== "saved"} onClick={() => pick(d)}>Run</button>
        <button type="button" onClick={() => edit(d, d.builtin)}> {d.builtin ? "Customize" : "Edit / copy"}</button>
        {!d.builtin && <button type="button" onClick={() => edit(d, true)}>Copy</button>}</div>
    </article>)}</div>;
  }
  function taskList(items: Run[]) {
    return items.length ? <div className="aw-stack">{items.map(r => <button className="aw-task" type="button" key={r.id}
      onClick={() => { setTaskId(r.id); setSelected(null); setEditor(null); setTab("history"); }}>
      <strong>{r.name}</strong><span className="aw-tag">{r.status === "waiting" ? "Waiting for approval" : label(r.status)}</span>
      <small>{date(r.updated_at)}</small></button>)}</div> : <p className="aw-muted">No tasks yet. Run an agent to start research.</p>;
  }
  return <div className={"aw-shell" + (collapsed ? " aw-collapsed" : "")}>
    <button className="aw-mobile-toggle" type="button" aria-expanded={menu} onClick={() => { setMenu(!menu); setCollapsed(false); }}><Menu size={20} aria-hidden="true" /> Workspace navigation</button>
    <aside className={"aw-sidebar " + (menu ? "aw-open" : "")} aria-label="AI Workspace navigation">
      <div className="aw-brand"><Bot size={20} aria-hidden="true" /> {!collapsed && <span>AI Workspace</span>}</div>
      <button className="aw-collapse" type="button" aria-label={collapsed ? "Expand workspace sidebar" : "Collapse workspace sidebar"}
        aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={20} aria-hidden="true" /> : <PanelLeftClose size={20} aria-hidden="true" />}</button>
      <nav>{tabs.map(({ id, label: name, icon: Icon }) => <button key={id} type="button"
        aria-label={name} title={name} aria-current={tab === id ? "page" : undefined} onClick={() => navigate(id)}><Icon size={16} strokeWidth={tab === id ? 2.25 : 1.75} aria-hidden="true" /> {!collapsed && name}</button>)}</nav>
      {!collapsed && <><Link href="/ask" className="inline-flex items-center gap-1">Open ASK AI <ArrowUpRight size={14} aria-hidden="true" /></Link><Link href="/approvals" className="inline-flex items-center gap-1">Approval center <ArrowUpRight size={14} aria-hidden="true" /></Link></>}
    </aside>
    <div className="aw-main">
      <header className="aw-header"><p className="aw-eyebrow">AGROVERSE AI · Research workspace</p>
        <h1>{tabs.find(t => t.id === tab)?.label}</h1><p>Run evidence-backed agricultural research with your organization’s approved tools.</p></header>
      {error && <div role="alert" className="aw-error">{error} <button type="button" onClick={() => void refresh().catch(e => setError(errorText(e)))}>Retry</button></div>}
      {notice && <p role="status" className="aw-notice">{notice}</p>}
      {!loaded && <p role="status">Loading workspace…</p>}
      {selected && <section className="aw-panel"><div className="aw-row"><h2>Run {selected.name}</h2>
        <button type="button" aria-label="Close run form" onClick={() => setSelected(null)}><X size={18} /></button></div>
        <form onSubmit={e => { e.preventDefault(); start(); }}>{renderInputs(selected.config.inputs)}
          {renderConsent()}<details><summary>Model and routing · {selection.provider ? selection.selection : label(selection.profile)}</summary><AIModelSelector state={selection} /></details>
          <p className="aw-muted">Document, listing and shipment steps stay local. Drafts never publish automatically.</p>
          <div className="aw-actions"><button className="aw-primary" disabled={busy || !selection.ready} type="submit">Start workflow</button>
            <button type="button" disabled={busy} onClick={() => prepareSchedule(selected)}>Prepare schedule</button></div>
        </form></section>}
      {editor && <section className="aw-panel"><div className="aw-row"><h2>{editor.ref ? "Edit definition" : "Create definition"}</h2>
        <button type="button" onClick={() => setEditor(null)} aria-label="Close editor"><X size={18} /></button></div>
        <form onSubmit={e => { e.preventDefault(); saveEditor(); }}>
          <div className="aw-fields"><label>Name<input required minLength={2} maxLength={160} value={editor.name}
            onChange={e => setEditor({ ...editor, name: e.target.value })} /></label>
            <label>Type<select value={editor.kind} disabled={Boolean(editor.ref)} onChange={e => setEditor({ ...editor, kind: e.target.value as Kind })}>
              <option value="agent">Agent</option><option value="workflow">Workflow</option><option value="template">Template</option></select></label>
            <label>Status<select value={editor.status} onChange={e => setEditor({ ...editor, status: e.target.value })}>
              <option value="draft">Draft</option><option value="saved">Saved</option><option value="disabled">Disabled</option></select></label>
            <label>Visibility<select value={editor.visibility} onChange={e => setEditor({ ...editor, visibility: e.target.value })}>
              <option value="private">Private</option><option value="organization">Organization</option></select></label></div>
          <label>Description<input maxLength={500} value={editor.config.description} onChange={e => changeConfig({ description: e.target.value })} /></label>
          <label>Reusable instructions<textarea maxLength={1200} value={editor.config.instructions} onChange={e => changeConfig({ instructions: e.target.value })} /></label>
          <label>Input fields (comma separated)<input value={inputNames} onChange={e => {
            const fields = e.target.value.split(",").map(x => x.trim()).filter(Boolean);
            setInputNames(e.target.value); changeConfig({ inputs: fields,
              defaults: Object.fromEntries(Object.entries(editor.config.defaults || {}).filter(([k]) => fields.includes(k))) });
          }} /></label>
          {editor.config.inputs.filter(k => !k.endsWith("_id") && !k.endsWith("_ids")).map(k => <label key={k}>
            Default {label(k)} (optional)<input maxLength={1000} value={editor.config.defaults?.[k] || ""}
              onChange={e => changeConfig({ defaults: { ...editor.config.defaults, [k]: e.target.value } })} /></label>)}
          <fieldset><legend>Ordered steps</legend>{editor.config.steps.map((s, i) => <div className="aw-row" key={i}>
            <select aria-label={"Step " + (i + 1)} value={s} onChange={e => changeConfig({ steps: editor.config.steps.map((x, j) => j === i ? e.target.value : x) })}>
              {Object.keys(tools).map(k => <option key={k} value={k}>{label(k)}</option>)}</select>
            <button type="button" disabled={i === 0} onClick={() => { const steps = [...editor.config.steps]; [steps[i - 1], steps[i]] = [steps[i], steps[i - 1]]; changeConfig({ steps }); }}>Move up</button>
            <button type="button" disabled={editor.config.steps.length <= 1} onClick={() => changeConfig({ steps: editor.config.steps.filter((_, j) => j !== i) })}>Remove</button>
          </div>)}
            <button type="button" disabled={editor.config.steps.length >= 8} onClick={() => changeConfig({ steps: [...editor.config.steps, "report"] })}>Add step</button></fieldset>
          <div className="aw-fields"><label>Step time limit (seconds)<input type="number" min={5} max={120} required value={editor.config.max_seconds}
            onChange={e => changeConfig({ max_seconds: Number(e.target.value) })} /></label>
            <label>Default routing<select value={editor.config.profile} onChange={e => changeConfig({ profile: e.target.value })}>
              {["local_only", "auto", "fast", "deep", "document", "custom"].map(p => <option key={p} value={p}>{label(p)}</option>)}</select></label>
            <label>Default model (optional)<select value={editor.config.model}
              onChange={e => changeConfig({ model: e.target.value })}>
              <option value="">Use routing profile</option>
              {editor.config.model && !selection.providers.some(p => p.enabled && p.status === "connected" && p.models.some(m => p.id + "|" + m.id === editor.config.model)) &&
                <option value={editor.config.model}>{editor.config.model} · unavailable</option>}
              {selection.providers.filter(p => p.enabled && p.status === "connected").flatMap(p =>
                p.models.map(m => <option key={p.id + "|" + m.id} value={p.id + "|" + m.id}>{p.name} · {m.id}</option>))}
            </select></label></div>
          <p className="aw-muted">Allowed tools are derived from the selected steps. The server validates permissions before execution.</p>
          <div className="aw-actions"><button className="aw-primary" disabled={busy}>Save definition</button>
            {editor.ref && <button type="button" onClick={() => void apiFetch<{ version: number; revisions: { version: number; name: string; at: string }[] }>(
              "/ai-workspace/definitions/" + editor.ref + "/history").then(setHistory).catch(e => setError(errorText(e)))}>Version history</button>}</div>
          {history && <ul>{history.revisions.map(v => <li key={v.version}>v{v.version} · {v.name} · {date(v.at)}</li>)}</ul>}
        </form></section>}
      {tab === "overview" && <>
        <div className="aw-actions"><Link className="aw-primary" href="/ask">Start ASK research</Link>
          <button type="button" onClick={() => navigate("workflows")}>Browse workflows</button></div>
        <section><h2>Recent tasks</h2>{taskList(tasks.slice(0, 5))}</section>
        <section><h2>Research agents</h2>{cards(list)}</section>
        <section><h2>Recent conversations</h2>{overview?.conversations.length ? <div className="aw-stack">{overview.conversations.map(c =>
          <Link key={c.id} className="aw-task" href={"/ask?conv=" + c.id}><strong>{c.title}</strong><small>{date(c.updated_at)}</small></Link>)}</div>
          : <p className="aw-muted">No conversations yet.</p>}</section>
        <section><h2>Recent provider activity</h2>{overview?.recent_jobs.length ? overview.recent_jobs.map(j =>
          <p key={j.id}>{label(j.status)} · {j.provider || "Provider not recorded"}</p>) : <p className="aw-muted">No research jobs recorded.</p>}</section>
      </>}
      {["agents", "workflows", "templates"].includes(tab) && !selected && !editor && <>
        <div className="aw-row"><label>Search {tab}<input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search name or description" /></label>
          <button type="button" className="aw-primary" onClick={() => edit()}>Create new</button></div>
        <label className="aw-check"><input type="checkbox" checked={favorites} onChange={e => setFavorites(e.target.checked)} /> Favorites only</label>
        {list.length ? cards(list) : <p className="aw-muted">No matching definitions.</p>}
      </>}
      {tab === "history" && <><section><h2>Task history</h2>{taskList(tasks)}</section>
        {current && <section className="aw-panel"><h2>{current.name}</h2><p className="aw-tag">{current.status === "waiting" ? "Waiting for approval" : label(current.status)}</p>
          <ol className="aw-steps">{current.steps.map((s, i) => <li key={i}><strong>{label(s.kind)}</strong> · {label(s.status)}
            {Boolean(s.events?.length) && <details><summary>Research events</summary><ul>{s.events?.map((event, j) =>
              <li key={j}>{label(event.type)} · {date(event.at)}</li>)}</ul></details>}
            {s.error && <p role="alert">{s.error}</p>}{s.approval_id && <p><Link href="/approvals">Review in approval center</Link></p>}
            {s.output?.provider && <p className="aw-muted">Actual provider: {s.output.provider}</p>}
            {s.output?.answer && <pre className="aw-answer">{s.output.answer}</pre>}
            {s.output?.draft_fields && <><pre className="aw-answer">{JSON.stringify(s.output.draft_fields, null, 2)}</pre>
              <Link href="/rfqs?compose=1&from_ask=1" onClick={() => saveWorkspaceRfqFields(s.output?.draft_fields || {})}>Open RFQ composer</Link></>}
            {s.output?.sources?.map((source, j) => <p key={j}>{safeUrl(source.url)
              ? <a href={safeUrl(source.url)} target="_blank" rel="noopener noreferrer">{source.title || "Source"}</a>
              : source.title || "Source link unavailable"} · {date(source.retrieved_at)}</p>)}
            {s.output?.document_citations?.map((c, j) => <details key={j}><summary>{String(c.title || "Document evidence")}</summary>
              <p>{String(c.excerpt || "No excerpt available.")}</p><p>Page {String(c.page_number || "unavailable")} · {date(String(c.retrieved_at || ""))}</p>
              <button type="button" disabled={busy} onClick={() => downloadDocument(c)}>Download authorized document</button></details>)}
            {s.output?.limitations?.map((v, j) => <p className="aw-muted" key={j}>{v}</p>)}</li>)}</ol>
          <div className="aw-actions">{["queued", "running", "waiting"].includes(current.status) &&
            <button disabled={busy} onClick={() => runAction(current, "cancel")}>Cancel task</button>}
            {current.status === "completed" && <>{current.is_owner && <button disabled={busy || current.saved} onClick={() => runAction(current, "save-report")}>
              {current.saved ? "Report saved" : "Save report"}</button>}
              {current.is_owner && current.visibility !== "organization" && <button disabled={busy} onClick={() => shareReport(current)}>Share with organization</button>}
              {current.is_owner && current.visibility === "organization" && <button disabled={busy} onClick={() => shareReport(current, false)}>Make private</button>}
              <button onClick={() => download(current)}>Download Markdown</button>
              <Link href="/ask" onClick={() => saveHomeAskDraft(("Follow up on " + current.name + ". What evidence is missing?\n" +
                current.steps.map(s => s.output?.answer || "").filter(Boolean).join("\n").slice(0, 2500)))}>Ask a follow-up</Link></>}
            {["failed", "cancelled"].includes(current.status) && <button onClick={() => setRetryId(current.id)}>Retry task</button>}</div>
          {retryId === current.id && <div><AIModelSelector state={selection} />{renderConsent()}
            <button disabled={busy || !selection.ready} onClick={() => runAction(current, "retry")}>Confirm retry</button></div>}
        </section>}</>}
      {tab === "reports" && <section><h2>Saved reports</h2>{tasks.some(r => r.saved) || shared.length ? taskList([...tasks.filter(r => r.saved), ...shared]) :
        <p className="aw-muted">Save a completed task’s report to see it here.</p>}</section>}
      {tab === "settings" && <section className="aw-panel"><h2><CalendarClock size={20} /> Scheduled research</h2>
        <p>Schedules use saved local-only definitions. Clone and save a built-in definition first.</p>
        <form onSubmit={e => { e.preventDefault(); createSchedule(); }}>
          <label>Saved definition<select required value={scheduleRef} onChange={e => {
            setScheduleRef(e.target.value); setInputs(definitions.find(d => d.ref === e.target.value)?.config.defaults || {});
          }}>
            <option value="">Select a definition</option>{definitions.filter(d => !d.builtin && d.status === "saved").map(d =>
              <option key={d.ref} value={d.ref}>{d.name} · v{d.version}</option>)}</select></label>
          {scheduleRef && renderInputs(definitions.find(d => d.ref === scheduleRef)?.config.inputs || [])}
          <div className="aw-fields"><label>Start time<input required type="datetime-local" value={scheduleAt} onChange={e => setScheduleAt(e.target.value)} /></label>
            <label>Repeat every minutes (blank for once)<input type="number" min={60} max={525600} value={interval} onChange={e => setInterval(e.target.value)} /></label></div>
          {renderConsent()}<button className="aw-primary" disabled={busy || !scheduleRef}>Save schedule</button>
        </form>
        <h3>Schedules</h3>{schedules.length ? schedules.map(s => <article className="aw-task" key={s.id}>
          <strong>{definitions.find(d => d.ref === s.definition_id)?.name || "Saved definition"}</strong>
          <span>{label(s.status)} · {date(s.next_at)}</span>{s.last_error && <p role="alert">{s.last_error}</p>}
          <div className="aw-actions">{s.status !== "finished" && <button disabled={busy} onClick={() => void action(async () => {
            await apiFetch("/ai-workspace/schedules/" + s.id, { method: "PATCH", body: JSON.stringify({ status: s.status === "active" ? "paused" : "active" }) });
          })}>{s.status === "active" ? "Pause" : "Resume"}</button>}
            <button disabled={busy} onClick={() => { if (window.confirm("Delete this schedule?")) void action(async () => {
              await apiFetch("/ai-workspace/schedules/" + s.id, { method: "DELETE" });
            }); }}>Delete</button></div></article>) : <p className="aw-muted">No schedules configured.</p>}
      </section>}
    </div>
  </div>;
}
