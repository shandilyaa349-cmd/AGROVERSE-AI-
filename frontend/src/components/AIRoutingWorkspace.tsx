"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AccountGate } from "@/components/AccountGate";
import { apiFetch } from "@/lib/api";
import type { ProviderList, RoutingPolicy } from "@/components/AIModelSelector";

type Mode = "routing" | "health" | "costs" | "arena";
type Health = { provider: string; enabled: boolean; catalog_status: string; catalog_checked_at: string | null;
  models: number; last_success: string | null; last_latency_ms: number | null;
  recent_errors: { status: string; at: string }[]; rate_limit_events: number };
type Usage = { date: string; provider: string; model: string; type: string; requests: number;
  input_tokens: number | null; output_tokens: number | null; total_tokens: number | null;
  estimated_usd: number | null; actual_usd: number | null; actual_reported_count: number };
type Result = { model: string; status: string; answer?: string; latency_ms: number; tokens?: number;
  usage?: { estimated_cost_usd?: number; actual_cost_usd?: number };
  quality?: { interpretation: string; expected_terms_found: number | null; expected_terms_total: number | null;
    citation_check: { citation_coverage: number | null; review_required: boolean } } };
type Comparison = { id: string; question: string; results: Result[]; status: string; preferred: string | null; saved: boolean };
const routes: [Mode, string, string][] = [
  ["routing", "/settings/ai-routing", "Routing settings"], ["health", "/settings/ai-provider-health", "Provider health"],
  ["costs", "/settings/ai-costs", "Cost controls"], ["arena", "/model-arena", "Model Arena"],
];
const fmt = (date: string | null) => date ? new Date(date).toLocaleString() : "Not recorded";
const usd = (n: number | null | undefined) => n == null ? "Unavailable" : "USD " + n.toFixed(4);
const err = (e: unknown) => e instanceof Error ? e.message : "Request failed.";

function Workspace({ mode }: { mode: Mode }) {
  const [policy, setPolicy] = useState<RoutingPolicy | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [providers, setProviders] = useState<ProviderList | null>(null);
  const [health, setHealth] = useState<Health[]>([]);
  const [usage, setUsage] = useState<Usage[]>([]);
  const [spent, setSpent] = useState<{ daily_usd: number; monthly_usd: number } | null>(null);
  const [days, setDays] = useState(30);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    void Promise.all([apiFetch<{ config: RoutingPolicy; models: string[] }>("/ai-routing/policy"),
      apiFetch<ProviderList>("/ai-providers")]).then(async ([p, list]) => {
      if (!active) return;
      setPolicy(p.config); setModels(p.models); setProviders(list);
      if (!list.can_manage) return;
      if (mode === "health") {
        const h = await apiFetch<{ providers: Health[] }>("/ai-routing/health");
        if (active) setHealth(h.providers);
      }
      if (mode === "costs") {
        const u = await apiFetch<{ rows: Usage[]; budget_usage: NonNullable<typeof spent> }>("/ai-routing/usage?days=" + days);
        if (active) { setUsage(u.rows); setSpent(u.budget_usage); }
      }
    }).catch(e => { if (active) setError(err(e)); });
    return () => { active = false; };
  }, [mode, days, refresh]);
  function change<K extends keyof RoutingPolicy>(key: K, value: RoutingPolicy[K]) {
    setPolicy(p => p ? { ...p, [key]: value } : p); setNotice("");
  }
  async function save() {
    if (!policy || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const normalized = { ...policy, fallbacks: policy.fallbacks.map(s => s.trim()).filter(Boolean),
        custom_order: policy.custom_order.map(s => s.trim()).filter(Boolean) };
      await apiFetch("/ai-routing/policy", { method: "PUT", body: JSON.stringify(normalized) });
      setPolicy(normalized); setNotice("Workspace policy saved.");
    }
    catch (e) { setError(err(e)); } finally { setBusy(false); }
  }
  const title = routes.find(r => r[0] === mode)?.[2];
  return <main className="account-page ai-routing-page">
    <header className="account-heading"><div><p className="account-eyebrow">AI workspace</p><h1>{title}</h1>
      <p>Review model routing, recorded provider activity and workspace limits.</p></div></header>
    <nav className="ai-routing-nav" aria-label="AI workspace">{routes.map(([key, href, label]) =>
      <Link key={key} href={href} aria-current={mode === key ? "page" : undefined}>{label}</Link>)}
      <Link href="/settings/ai-providers">Provider credentials</Link></nav>
    {error && <p role="alert">{error} <button onClick={() => { setError(""); setRefresh(n => n + 1); }}>Reload</button></p>}
    {notice && <p role="status">{notice}</p>}
    {!providers && !error && <p role="status">Loading workspace…</p>}
    {providers && !providers.can_manage && <p>Workspace owners and admins manage these controls.</p>}
    {providers?.can_manage && policy && <>
      {mode === "routing" && <section className="account-card"><h2>Routing policy</h2>
        <p>Cloud destinations require individual request consent. Fallbacks run only when the user opts in.</p>
        <label><input type="checkbox" checked={policy.local_only} onChange={e => change("local_only", e.target.checked)} /> Enforce local only</label>
        <label><input type="checkbox" checked={policy.allow_private_cloud} onChange={e => change("allow_private_cloud", e.target.checked)} /> Permit private data to approved cloud destinations</label>
        <label><input type="checkbox" checked={policy.comparison_enabled} onChange={e => change("comparison_enabled", e.target.checked)} /> Enable model comparisons</label>
        <fieldset><legend>Allowed providers</legend>{providers.providers.map(p => <label key={p.id}>
          <input type="checkbox" checked={policy.allowed_providers.includes(p.id)}
            onChange={e => change("allowed_providers", e.target.checked ? [...policy.allowed_providers, p.id] :
              policy.allowed_providers.filter(id => id !== p.id))} /> {p.name}</label>)}</fieldset>
        <label>Default model<select value={policy.default_model} onChange={e => change("default_model", e.target.value)}>
          <option value="">Local-first automatic</option>{models.map(m => <option key={m}>{m}</option>)}</select></label>
        {(["fallbacks", "custom_order"] as const).map(key => <label key={key}>
          {key === "fallbacks" ? "Approved fallback models" : "Custom routing order"} · one model per line
          <textarea value={policy[key].join("\n")} onChange={e => change(key, e.target.value.split("\n"))} />
        </label>)}
        <label>Request timeout (seconds, cloud capped at 60)<input type="number" min={5} max={300} value={policy.timeout_seconds}
          onChange={e => change("timeout_seconds", Number(e.target.value))} /></label>
        <label>Local retry limit<input type="number" min={0} max={2} value={policy.retry_limit}
          onChange={e => change("retry_limit", Number(e.target.value))} /></label>
        <button className="btn-primary" disabled={busy} onClick={() => void save()}>Save routing policy</button>
      </section>}
      {mode === "health" && <section className="account-card"><h2>Recorded provider health</h2>
        <p>Catalog checks and completed requests are shown separately. Refreshing does not run inference.</p>
        <button className="btn-secondary" onClick={() => setRefresh(n => n + 1)}>Refresh records</button>
        <div className="ai-card-grid">{health.map(h => <article className="account-card" key={h.provider}>
          <h3>{h.provider}</h3><p>{h.enabled ? h.catalog_status : "Disabled"} · {h.models} catalog models</p>
          <p>Catalog checked · {fmt(h.catalog_checked_at)}</p><p>Last successful request · {fmt(h.last_success)}</p>
          <p>Last latency · {h.last_latency_ms == null ? "Not recorded" : h.last_latency_ms + " ms"}</p>
          <p>Rate limits · {h.rate_limit_events}</p>
          {h.recent_errors.map((v, i) => <p key={i}>{v.status} · {fmt(v.at)}</p>)}
        </article>)}</div></section>}
      {mode === "costs" && <section className="account-card"><h2>Workspace budgets</h2>
        <p>Cloud requires positive daily and monthly budgets, server authorization and per-request consent.</p>
        {spent && <p>Reserved or reported · Today {usd(spent.daily_usd)} · This month {usd(spent.monthly_usd)} (UTC)</p>}
        {spent && ((policy.daily_budget_usd > 0 && spent.daily_usd >= policy.daily_budget_usd * 0.8) ||
          (policy.monthly_budget_usd > 0 && spent.monthly_usd >= policy.monthly_budget_usd * 0.8)) &&
          <p role="status">A cloud budget is at least 80% used.</p>}
        {([["daily_budget_usd", "Daily cloud budget (USD)"], ["monthly_budget_usd", "Monthly cloud budget (USD)"],
          ["per_request_usd", "Maximum per request (USD)"], ["daily_requests", "Daily request limit"],
          ["daily_research_requests", "Daily research limit"]] as const).map(([key, label]) => <label key={key}>
          {label}<input type="number" min={key === "per_request_usd" ? 0.0001 : 0} step="any" value={policy[key]}
            onChange={e => change(key, Number(e.target.value))} /></label>)}
        <button className="btn-primary" disabled={busy} onClick={() => void save()}>Save limits</button>
        <h2>Recorded usage</h2><label>Period<select value={days} onChange={e => setDays(Number(e.target.value))}>
          {[7, 30, 90, 365].map(n => <option key={n} value={n}>{n} days</option>)}</select></label>
        <p>Estimated values are conservative reservations. Actual cost appears only when reported by the provider.</p>
        <div className="finder-table-wrap" tabIndex={0}><table><thead><tr>{["Date", "Provider / model", "Type", "Requests", "Input / output tokens", "Estimated", "Actual"].map(t => <th key={t}>{t}</th>)}</tr></thead>
          <tbody>{usage.map((u, i) => <tr key={i}><td>{fmt(u.date)}</td><td>{u.provider} · {u.model}</td><td>{u.type}</td>
            <td>{u.requests}</td><td>{u.input_tokens ?? "—"} / {u.output_tokens ?? "—"}</td><td>{usd(u.estimated_usd)}</td><td>{usd(u.actual_usd)}
              {u.actual_reported_count > 0 && u.actual_reported_count < u.requests && ` (${u.actual_reported_count}/${u.requests} reported)`}</td></tr>)}</tbody></table></div>
        {!usage.length && <p>No recorded usage in this period.</p>}
      </section>}
      {mode === "arena" && <Arena models={models} enabled={policy.comparison_enabled} />}
    </>}
  </main>;
}

function Arena({ models, enabled }: { models: string[]; enabled: boolean }) {
  const [fixture, setFixture] = useState("rice");
  const [question, setQuestion] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [budgets, setBudgets] = useState<Record<string, string>>({});
  const [approved, setApproved] = useState(false);
  const [preview, setPreview] = useState<{ model: string; local: boolean; estimated_max_usd: number | null }[] | null>(null);
  const [result, setResult] = useState<Comparison | null>(null);
  const [saved, setSaved] = useState<Comparison[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestKey, setRequestKey] = useState("");
  function reset() { setPreview(null); setApproved(false); setResult(null); setRequestKey(""); }
  function body() {
    return { request_key: requestKey || crypto.randomUUID(), fixture: fixture || null, question,
      models: selected, destinations: Object.fromEntries(Object.entries(budgets).map(([k, v]) => [k, Number(v)])) };
  }
  async function inspect() {
    setBusy(true); setError("");
    try {
      const payload = body();
      const response = await apiFetch<{ models: NonNullable<typeof preview> }>("/ai-routing/comparisons/preview",
        { method: "POST", body: JSON.stringify(payload) });
      setRequestKey(payload.request_key); setPreview(response.models); setApproved(false);
    } catch (e) { setError(err(e)); } finally { setBusy(false); }
  }
  async function run() {
    if (!approved || !requestKey) return;
    setBusy(true); setError("");
    try {
      setResult(await apiFetch<Comparison>("/ai-routing/comparisons", { method: "POST",
        body: JSON.stringify({ ...body(), approved: true }) }));
      setApproved(false);
    } catch (e) { setError(err(e) + " Retry uses the same request ID."); } finally { setBusy(false); }
  }
  async function save(preferred: string | null) {
    if (!result) return;
    try {
      const updated = await apiFetch<Comparison>("/ai-routing/comparisons/" + result.id,
        { method: "PUT", body: JSON.stringify({ preferred }) });
      setResult(updated); setSaved(old => [updated, ...old.filter(r => r.id !== updated.id)]);
    } catch (e) { setError(err(e)); }
  }
  async function remove() {
    if (!result || !window.confirm("Delete this private comparison?")) return;
    try {
      await apiFetch<void>("/ai-routing/comparisons/" + result.id, { method: "DELETE" });
      setSaved(old => old.filter(r => r.id !== result.id)); reset();
    } catch (e) { setError(err(e)); }
  }
  return <section className="account-card"><h2>Compare model responses</h2>
    <p>Comparisons are stored privately for the requesting admin. Cloud requests may incur charges.</p>
    {!enabled && <p>Enable comparisons in routing settings to continue.</p>}
    {error && <p role="alert">{error}</p>}
    <fieldset disabled={!enabled || busy}><legend>Test question</legend>
      <label>Fixture<select value={fixture} onChange={e => { setFixture(e.target.value); reset(); }}>
        <option value="rice">Synthetic basmati buyers</option><option value="turmeric">Synthetic turmeric comparison</option>
        <option value="document">Synthetic document</option><option value="rfq">Synthetic RFQ</option>
        <option value="shipment">Synthetic shipment</option><option value="">Custom private question</option></select></label>
      {!fixture && <label>Private question<textarea maxLength={4000} value={question}
        onChange={e => { setQuestion(e.target.value); reset(); }} /></label>}
      <fieldset><legend>Select two to four models</legend>{models.map(key => <label key={key}>
        <input type="checkbox" checked={selected.includes(key)} disabled={!selected.includes(key) && selected.length >= 4}
          onChange={e => { setSelected(old => e.target.checked ? [...old, key] : old.filter(m => m !== key)); reset(); }} /> {key}</label>)}</fieldset>
      {selected.filter(m => !m.startsWith("ollama|")).map(key => <label key={key}>Authorize maximum USD for {key}
        <input type="number" min="0.0001" step="any" value={budgets[key] || ""}
          onChange={e => { setBudgets(old => ({ ...old, [key]: e.target.value })); reset(); }} /></label>)}
      <button className="btn-secondary" disabled={selected.length < 2} onClick={() => void inspect()}>Review estimate</button>
    </fieldset>
    {preview && <div><h3>Request estimate</h3>{preview.map(p => <p key={p.model}>{p.model} · {p.local ? "Local" : usd(p.estimated_max_usd)}</p>)}
      <label><input type="checkbox" checked={approved} onChange={e => setApproved(e.target.checked)} />
        Approve sending this question to every selected model and storing results</label>
      <button className="btn-primary" disabled={!approved || busy || Boolean(result)} onClick={() => void run()}>Run comparison</button></div>}
    {result && <div><h3>Results · {result.status}</h3><div className="ai-card-grid">{result.results.map(r =>
      <article className="account-card" key={r.model}><h4>{r.model}</h4><p>{r.status} · {r.latency_ms} ms</p>
        <p>Tokens · {r.tokens ?? "Unavailable"} · Estimated · {usd(r.usage?.estimated_cost_usd)}</p>
        <p>Actual · {usd(r.usage?.actual_cost_usd)}</p><p className="whitespace-pre-wrap">{r.answer || "No response"}</p>
        {r.quality && <><p>{r.quality.interpretation} Citation review {r.quality.citation_check.review_required ? "needed" : "complete"}.</p>
          <p>Citation coverage · {r.quality.citation_check.citation_coverage == null ? "Unavailable" :
            Math.round(r.quality.citation_check.citation_coverage * 100) + "%"}</p>
          {r.quality.expected_terms_total != null && <p>Expected terms · {r.quality.expected_terms_found}/{r.quality.expected_terms_total}</p>}
          <p>Tool permission evaluation · Not run</p></>}
        {r.status === "completed" && <button className="btn-secondary" onClick={() => void save(r.model)}>
          {result.preferred === r.model ? "Preferred answer" : "Prefer and save"}</button>}</article>)}</div>
      <button className="btn-secondary" onClick={() => void save(result.preferred)}>Save comparison</button>
      <button className="btn-secondary" disabled={result.status === "running"} onClick={() => void remove()}>Delete comparison</button></div>}
    <button className="btn-secondary" onClick={() => void apiFetch<Comparison[]>("/ai-routing/comparisons")
      .then(setSaved).catch(e => setError(err(e)))}>Load saved comparisons</button>
    {saved.map(r => <button className="btn-secondary" key={r.id} onClick={() => { setResult(r); setPreview(null); }}>
      {r.question}</button>)}
  </section>;
}

export function AIRoutingWorkspace({ mode }: { mode: Mode }) {
  return <AccountGate returnTo={routes.find(r => r[0] === mode)?.[1] || "/settings"}><Workspace mode={mode} /></AccountGate>;
}
