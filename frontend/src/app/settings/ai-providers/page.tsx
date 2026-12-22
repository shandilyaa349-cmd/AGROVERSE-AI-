"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AccountGate } from "@/components/AccountGate";
import { apiFetch } from "@/lib/api";
import type { Provider, ProviderList } from "@/components/AIModelSelector";

function ProviderForm({ provider, onUpdate }: { provider: Provider; onUpdate: (p: Provider) => void }) {
  const [enabled, setEnabled] = useState(provider.enabled);
  const [model, setModel] = useState(provider.model);
  const [url, setUrl] = useState(provider.base_url);
  const [limit, setLimit] = useState(String(provider.daily_limit));
  const [vision, setVision] = useState(provider.reviewed_vision);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function save(remove = false) {
    if (busy || (remove && !window.confirm("Remove the stored credential? Server environment keys are managed separately."))) return;
    setBusy(true); setNotice("");
    try {
      const result = await apiFetch<Provider>("/ai-providers/" + provider.id, { method: "PUT",
        body: JSON.stringify({ enabled, model: model.trim(), base_url: provider.id === "ollama" ? url.trim() : "",
          daily_limit: Number(limit), reviewed_vision: vision, ...(key && !remove ? { api_key: key } : {}), remove_key: remove }) });
      setKey(""); onUpdate(result); setNotice("Settings saved. Test the connection to refresh models.");
    } catch { setNotice("Could not save settings. Check the fields and your permissions."); }
    finally { setBusy(false); }
  }
  async function test() {
    setBusy(true); setNotice("");
    try {
      const result = await apiFetch<Provider>("/ai-providers/" + provider.id + "/test", { method: "POST" });
      onUpdate(result); setNotice("Connection result · " + result.status.replaceAll("_", " "));
    } catch { setNotice("Connection test could not be completed."); }
    finally { setBusy(false); }
  }
  return <section className="account-card ai-provider-card">
    <header><h2>{provider.name}</h2><p>{provider.local ? "Local server" : "Cloud provider"} · {provider.status.replaceAll("_", " ")}</p></header>
    <p>{provider.credential_source === "environment" ? "Credential supplied by server environment"
      : provider.configured ? "Credential or local endpoint configured" : "Credentials not configured"}
      {provider.last_checked_at && <> · Checked {new Date(provider.last_checked_at).toLocaleString()}</>}</p>
    <form onSubmit={e => { e.preventDefault(); void save(); }}>
      <label><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} /> Enable for workspace</label>
      {!provider.local && <label>New API key
        <input type="password" autoComplete="new-password" value={key} onChange={e => setKey(e.target.value)}
          placeholder="Leave blank to keep stored key" /></label>}
      {provider.id === "ollama" && <label>Ollama server URL
        <input type="url" value={url} placeholder="http://127.0.0.1:11434" onChange={e => setUrl(e.target.value)} /></label>}
      {provider.id === "agroverse_native" && <p>Managed by the backend. Enable the local runtime and configure its model on the server first.</p>}
      <label>Default model ID
        <input value={model} maxLength={160} list={"models-" + provider.id} onChange={e => { setModel(e.target.value); setVision(false); }}
          placeholder="Select after testing connection" />
        <datalist id={"models-" + provider.id}>{provider.models.map(m => <option key={m.id} value={m.id} />)}</datalist>
      </label>
      <label><input type="checkbox" checked={vision} onChange={e => setVision(e.target.checked)} />
        I verified that this default model supports image input in the provider documentation.</label>
      <label>Maximum requests per 24 hours
        <input type="number" required min={1} max={1000} value={limit} onChange={e => setLimit(e.target.value)} /></label>
      <div className="ai-provider-actions">
        <button className="btn-primary" disabled={busy}>Save settings</button>
        <button className="btn-secondary" type="button" disabled={busy} onClick={() => void test()}>Test connection</button>
        {!provider.local && <button className="btn-secondary" type="button" disabled={busy} onClick={() => void save(true)}>Remove stored key</button>}
      </div>
    </form>
    {notice && <p role="status">{notice}</p>}
    {provider.models.length > 0 && <details><summary>Discovered models ({provider.models.length})</summary>
      <ul>{provider.models.map(m => <li key={m.id}>{m.id}{m.vision === true ? " · Vision reported" : ""}</li>)}</ul></details>}
  </section>;
}

function ProvidersContent() {
  const [data, setData] = useState<ProviderList | null>(null);
  const [error, setError] = useState("");
  const [usage, setUsage] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    void apiFetch<ProviderList>("/ai-providers").then(v => { if (active) setData(v); })
      .catch(() => { if (active) setError("Unable to load provider settings."); });
    return () => { active = false; };
  }, [attempt]);
  function update(p: Provider) {
    setData(current => current ? { ...current, providers: current.providers.map(v => v.id === p.id ? p : v) } : current);
  }
  return <div className="account-page">
    <header className="account-heading"><div><p className="account-eyebrow">Workspace settings</p>
      <h1>AI providers</h1><p>Manage models and credentials for your organization. Connection tests list models without running inference.</p>
    </div></header>
    <Link className="account-link" href="/settings">Back to settings</Link>
    {error && <p role="alert">{error} <button onClick={() => { setError(""); setAttempt(n => n + 1); }}>Retry</button></p>}
    {!data && !error && <p role="status">Loading providers…</p>}
    {data && !data.can_manage && <p>Only workspace owners and admins can change provider settings.</p>}
    {data?.can_manage && <>
      <p>Cloud inference requires server authorization, a per-request consent and a cost limit. Keys are encrypted in the server Vault.</p>
      {!data.cloud_inference_enabled && <p role="status">Cloud inference is disabled by the server. Catalog tests remain available. See the local provider setup guide before enabling billable requests.</p>}
      <button className="btn-secondary" onClick={() => void apiFetch<{ calls: { provider: string; model: string; count: number; status: string; tokens: number | null; average_latency_ms: number | null; estimated_cost_usd: number | null }[] }>(
        "/ai-providers/usage/summary").then(v => setUsage(v.calls.map(c => c.provider + ":" + c.model + " · " + c.status
          + " · " + c.count + " requests · tokens " + (c.tokens ?? "unreported") + " · avg ms "
          + (c.average_latency_ms ?? "unreported") + " · estimated USD " + (c.estimated_cost_usd ?? "unavailable")).join("\n") || "No recorded requests."))
        .catch(() => setUsage("Usage could not be loaded."))}>View usage</button>
      {usage && <p role="status" className="whitespace-pre-wrap">{usage}</p>}
      {data.providers.map(p => <ProviderForm key={p.id} provider={p} onUpdate={update} />)}
    </>}
  </div>;
}

export default function AIProvidersPage() {
  return <AccountGate returnTo="/settings/ai-providers"><ProvidersContent /></AccountGate>;
}
