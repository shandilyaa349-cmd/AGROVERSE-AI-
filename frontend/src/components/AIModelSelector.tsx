"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export type Provider = {
  id: string; name: string; local: boolean; enabled: boolean; model: string; base_url: string;
  daily_limit: number; status: string; configured: boolean; last_checked_at: string | null;
  reviewed_vision: boolean;
  credential_source: string;
  models: { id: string; name: string; vision: boolean | null; tools?: boolean | null; structured?: boolean | null }[];
};
export type ProviderList = { can_manage: boolean; providers: Provider[]; cloud_inference_enabled?: boolean };
export type RoutingPolicy = {
  allowed_providers: string[]; default_model: string; fallbacks: string[]; custom_order: string[];
  local_only: boolean; allow_private_cloud: boolean; comparison_enabled: boolean;
  timeout_seconds: number; retry_limit: number; daily_budget_usd: number; monthly_budget_usd: number;
  per_request_usd: number; daily_requests: number; daily_research_requests: number;
};
export type Destination = { model: string; budget_usd: number };

export function useAISelection() {
  const { org, isAuthenticated } = useAuth();
  const [providers, setProviders] = useState<Provider[]>([]);
  const [selection, setSelection] = useState("");
  const [consent, setConsent] = useState(false);
  const [budget, setBudget] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [policy, setPolicy] = useState<RoutingPolicy | null>(null);
  const [cloudEnabled, setCloudEnabled] = useState(false);
  const [allowFallback, setAllowFallback] = useState(false);
  const [cloudApprovals, setCloudApprovals] = useState<Record<string, string>>({});
  const [dataClass, setDataClass] = useState<"private" | "synthetic">("private");
  const [explanation, setExplanation] = useState("");
  const storageKey = org?.id ? "agroverse:ai-model:" + org.id : "";
  useEffect(() => {
    let active = true;
    if (!isAuthenticated || !storageKey) return;
    queueMicrotask(() => {
      if (!active) return;
      setLoading(true); setError(""); setProviders([]); setConsent(false); setBudget("");
      try { setSelection(sessionStorage.getItem(storageKey) || ""); } catch { setSelection(""); }
      setAllowFallback(false); setCloudApprovals({}); setDataClass("private");
      void Promise.all([apiFetch<ProviderList>("/ai-providers"), apiFetch<{ config: RoutingPolicy }>("/ai-routing/policy")]).then(([data, route]) => {
        if (!Array.isArray(data?.providers) || !route?.config) throw new Error("Invalid provider settings response");
        if (active) { setProviders(data.providers); setPolicy(route.config); setCloudEnabled(data.cloud_inference_enabled === true); }
      }).catch(() => { if (active) setError("AI provider settings could not be loaded."); })
        .finally(() => { if (active) setLoading(false); });
    });
    return () => { active = false; };
  }, [isAuthenticated, storageKey, attempt]);
  const profile = selection.startsWith("profile:") ? selection.slice(8) : "auto";
  const [providerId, ...modelParts] = selection.startsWith("profile:") ? [""] : selection.split("|");
  const model = modelParts.join("|");
  const provider = providers.find(p => p.id === providerId && p.enabled && p.status === "connected"
    && p.models.some(m => m.id === model));
  const invalid = Boolean(selection && !selection.startsWith("profile:") && providers.length && !provider);
  function choose(value: string) {
    setSelection(value); setConsent(false); setBudget(""); setCloudApprovals({});
    try { if (storageKey) sessionStorage.setItem(storageKey, value); } catch { /* storage unavailable */ }
  }
  const vision = Boolean(provider ? provider.models.some(m => m.id === model && m.vision)
    : providers.some(p => p.enabled && p.status === "connected" && p.models.some(m => m.id === p.model && m.vision)));
  const cloudBlocked = Boolean(provider && !provider.local && (!cloudEnabled || !policy || policy.local_only
    || !policy.allowed_providers.includes(provider.id) || (dataClass === "private" && !policy.allow_private_cloud)
    || policy.daily_budget_usd <= 0 || policy.monthly_budget_usd <= 0));
  const ready = !loading && !error && !invalid && !cloudBlocked && (!provider || provider.local || (consent && Number(budget) > 0));
  const destinations: Destination[] = Object.entries(cloudApprovals).filter(([, v]) => Number(v) > 0)
    .map(([model, value]) => ({ model, budget_usd: Number(value) }));
  if (provider && !provider.local && consent && Number(budget) > 0) {
    destinations.push({ model: provider.id + "|" + model, budget_usd: Number(budget) });
  }
  const routing = { profile, allow_fallback: allowFallback, data_class: dataClass, destinations };
  const policyMode = destinations.length ? "cloud_authorized" : "local_only";
  const params: Record<string, unknown> = { routing, policy_mode: policyMode, ...(provider ? {
    selected_provider: provider.id, selected_model: model,
    cloud_consent: !provider.local && consent, cloud_budget_usd: !provider.local ? Number(budget) : 0,
  } : {}) };
  const previewBody = JSON.stringify({ routing, policy_mode: policyMode, primary: provider ? provider.id + "|" + model : null });
  useEffect(() => {
    if (loading || error || !policy) return;
    let active = true;
    const timer = setTimeout(() => {
      void apiFetch<{ reason: string }>("/ai-routing/preview", { method: "POST", body: previewBody })
        .then(result => { if (active) setExplanation(result.reason); }).catch(() => { if (active) setExplanation("Routing preview unavailable."); });
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  }, [previewBody, loading, error, policy]);
  return { providers, selection, choose, provider, vision, consent, setConsent, budget, setBudget, ready, invalid, cloudBlocked,
    params, error, loading, retry: () => setAttempt(n => n + 1), profile, policy, allowFallback, setAllowFallback,
    cloudApprovals, setCloudApprovals, dataClass, setDataClass, explanation };
}

export function AIModelSelector({ state }: { state: ReturnType<typeof useAISelection> }) {
  const [search, setSearch] = useState("");
  return <div className="ai-model-control">
    <label>AI model
      <select value={state.selection} onChange={e => state.choose(e.target.value)} aria-label="AI model">
        <option value="">Auto · local first</option>
        <option value="profile:local_only">Local Only</option>
        <option value="profile:fast">Fast Responses</option>
        <option value="profile:deep">Deep Research</option>
        <option value="profile:document">Document Analysis</option>
        <option value="profile:custom">Custom routing</option>
        {state.providers.filter(p => p.enabled && p.status === "connected").map(p => {
          const matching = p.models.filter(m => !search || m.id === p.model || m.id.toLowerCase().includes(search.toLowerCase()));
          return <optgroup key={p.id} label={p.name + (p.local ? " · Local" : " · Cloud")}>
            {matching.map(m => <option key={m.id} value={p.id + "|" + m.id}>{m.id}{m.vision ? " · Vision" : ""}</option>)}
          </optgroup>;
        })}
        {state.invalid && <option value={state.selection}>Unavailable selection</option>}
      </select>
    </label>
    <label className="ai-model-filter">Filter models
      <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Filter models" />
    </label>
    <Link href="/settings/ai-providers">Manage providers</Link>
    {state.explanation && <p role="status">{state.explanation}</p>}
    {state.policy && <details className="ai-provider-status-list"><summary>Routing and recovery</summary>
      <label><input type="checkbox" checked={state.allowFallback} onChange={e => state.setAllowFallback(e.target.checked)} />
        Allow configured fallback models before any response is streamed</label>
      <label><input type="checkbox" checked={state.dataClass === "synthetic"}
        onChange={e => state.setDataClass(e.target.checked ? "synthetic" : "private")} />
        This request contains only synthetic data</label>
      {state.providers.filter(p => !p.local && p.enabled && p.status === "connected").flatMap(p =>
        p.models.filter(m => m.id === p.model || [...(state.policy?.fallbacks || []),
          ...(state.policy?.custom_order || []), state.policy?.default_model].includes(p.id + "|" + m.id))
          .map(m => ({ p, model: m.id }))).map(({ p, model }) => {
        const key = p.id + "|" + model;
        if (state.provider?.id === p.id && state.provider.model === model) return null;
        return <div key={key}><label><input type="checkbox" checked={key in state.cloudApprovals}
          onChange={e => state.setCloudApprovals(old => {
            const next = { ...old }; if (e.target.checked) next[key] = ""; else delete next[key]; return next;
          })} /> Authorize {p.name} · {model} for this request</label>
          {key in state.cloudApprovals && <label>Maximum USD
            <input type="number" min="0.0001" step="any" value={state.cloudApprovals[key]}
              onChange={e => state.setCloudApprovals(old => ({ ...old, [key]: e.target.value }))} /></label>}</div>;
      })}
      <p>Cloud access also requires workspace policy and server approval. Private documents remain private.</p>
    </details>}
    <details className="ai-provider-status-list"><summary>Provider status</summary>
      <ul>{state.providers.map(p => <li key={p.id}>{p.name} · {p.local ? "Local" : "Cloud"} ·
        {" "}{p.enabled ? p.status.replaceAll("_", " ") : "Disabled"}{!p.configured ? " · Not configured" : ""}</li>)}</ul>
    </details>
    {state.loading && <p role="status">Loading model availability…</p>}
    {state.error && <p role="status">{state.error} <button type="button" onClick={state.retry}>Retry</button></p>}
    {state.invalid && <p role="alert">This model is unavailable. Select Auto or test the provider again.</p>}
    {state.provider && !state.provider.local && <div className="ai-cloud-consent">
      {state.cloudBlocked && <p role="status">Cloud inference is blocked by server or workspace policy. Review <Link href="/settings/ai-routing">AI routing settings</Link> and the local provider setup guide before enabling it.</p>}
      <label><input type="checkbox" checked={state.consent} onChange={e => state.setConsent(e.target.checked)} />
          Allow cloud processing for this request and its authorized context with {state.provider.name}.</label>
      <label>Maximum estimated cost (USD)
        <input type="number" min="0.0001" step="any" value={state.budget} onChange={e => state.setBudget(e.target.value)} />
      </label>
    </div>}
  </div>;
}
