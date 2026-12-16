"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

type Point = { date: string; count: number };
type Group = { name: string; count: number };
type IntegrationHealth = { slug: string; status: string; count: number; checked_at: string | null };
type Alert = { id: string; component: string; severity: string; summary: string; occurrences: number; acknowledged_at?: string | null };
type Overview = {
  checked_at: string; range: { start: string; end: string };
  totals: Record<string, number | Group[]>; trends: Record<string, Point[]>;
  commodities: Group[]; countries: Group[]; consented_events: Group[]; jobs: Group[];
  usage: { provider: string; metric: string; quantity: string; estimated_usd: string }[];
  health: { checked_at: string; api: string; database: string; storage: string; local_model: string;
    queue: Record<string, number>; integrations: IntegrationHealth[] }; alerts: Alert[];
};
type Row = { id: string; [key: string]: unknown };
type Page = { items: Row[]; total: number; page: number; size: number };
type Tab = "overview" | "users" | "companies" | "jobs" | "alerts" | "audit";
const tabs: [Tab, string][] = [["overview", "Overview"], ["users", "Users"], ["companies", "Companies"],
  ["jobs", "Research jobs"], ["alerts", "Alerts"], ["audit", "Audit history"]];
const base = "/admin/operations";
const stamp = (value: unknown) => typeof value === "string" ? new Date(value).toLocaleString() : "Unavailable";

function Groups({ title, rows }: { title: string; rows: Group[] }) {
  return <section className="panel p-4"><h3 className="font-semibold text-ink">{title}</h3>
    {rows.length ? <ul className="mt-3 space-y-2">{rows.map(r => <li key={r.name} className="flex justify-between gap-3 text-sm">
      <span className="capitalize text-muted">{r.name.replaceAll("_", " ")}</span><strong className="text-ink">{r.count}</strong>
    </li>)}</ul> : <p className="mt-2 text-sm text-muted">No records in this view.</p>}</section>;
}

function Trend({ title, rows }: { title: string; rows: Point[] }) {
  const max = Math.max(1, ...rows.map(r => r.count));
  const total = rows.reduce((sum, r) => sum + r.count, 0);
  return <section className="panel p-4"><h3 className="font-semibold text-ink">{title}</h3>
    <p className="text-sm text-muted">{total} records in the selected period</p>
    {rows.length ? <><div aria-hidden="true" className="mt-3 flex h-20 items-end gap-1 overflow-hidden">
      {rows.map(r => <span key={r.date} className="min-w-[2px] flex-1 rounded-t bg-brand" style={{ height: `${Math.max(3, r.count / max * 100)}%` }} />)}
    </div><details className="mt-2 text-xs text-muted"><summary className="cursor-pointer">Daily values</summary>
      <ul>{rows.map(r => <li key={r.date}>{r.date} · {r.count}</li>)}</ul></details></>
      : <p className="mt-2 text-sm text-muted">No activity recorded.</p>}</section>;
}

export function AdminOperations() {
  const [tab, setTab] = useState<Tab>("overview");
  const [range, setRange] = useState({ start: "", end: "" });
  const [applied, setApplied] = useState("");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [page, setPage] = useState<(Page & { tab: Tab }) | null>(null);
  const [index, setIndex] = useState(1);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [action, setAction] = useState<{ path: string; label: string; active?: boolean } | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const focusHealth = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(`${base}/refresh-alerts`, { method: "POST", signal: controller.signal })
      .then(() => { if (!controller.signal.aborted) setRefresh(v => v + 1); })
      .catch(e => { if (!controller.signal.aborted) setError(e); });
    return () => controller.abort();
  }, []);

  const reload = useCallback(async (signal: AbortSignal) => {
    if (tab === "overview" || tab === "alerts") {
      const data = await apiFetch<Overview>(`${base}/overview${applied}`, { signal });
      if (!signal.aborted) setOverview(data);
    } else {
      const params = new URLSearchParams({ page: String(index), size: "25" });
      if (filter) params.set(tab === "users" ? "q" : tab === "companies" ? "verification" : tab === "jobs" ? "status" : "action", filter);
      const data = await apiFetch<Page>(`${base}/${tab}?${params}`, { signal });
      if (!signal.aborted) setPage({ ...data, tab });
    }
  }, [tab, applied, index, filter]);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(async () => {
      if (controller.signal.aborted) return;
      setLoading(true); setError(null); setPage(null);
      try { await reload(controller.signal); }
      catch (e) { if (!controller.signal.aborted) setError(e); }
      finally { if (!controller.signal.aborted) setLoading(false); }
    });
    return () => controller.abort();
  }, [reload, refresh]);

  const selectTab = (next: Tab) => {
    if (next === tab) return;
    setPage(null); setLoading(true);
    setTab(next); setIndex(1); setFilter(""); setSearch(""); setAction(null); setNotice("");
  };
  useEffect(() => {
    if (tab === "overview" && focusHealth.current && overview && !loading) {
      document.getElementById(focusHealth.current)?.scrollIntoView({ block: "start" });
      focusHealth.current = null;
    }
  }, [tab, overview, loading]);
  const viewAlert = (alert: Alert) => {
    if (alert.component === "queue" || alert.component === "research") {
      const status = alert.component === "queue" ? "queued" : "failed";
      selectTab("jobs"); setFilter(status); setSearch(status);
    } else if (tab === "overview") {
      document.getElementById(alert.component === "integrations" ? "integration-health" : "platform-health")?.scrollIntoView({ block: "start" });
    } else {
      focusHealth.current = alert.component === "integrations" ? "integration-health" : "platform-health"; selectTab("overview");
    }
  };
  const refreshAlerts = async () => {
    if (busy) return;
    setBusy(true); setError(null);
    try {
      await apiFetch(`${base}/refresh-alerts`, { method: "POST" });
      setNotice("Operational alerts refreshed."); setRefresh(v => v + 1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const submitAction = async () => {
    if (!action || reason.trim().length < 3 || busy) return;
    setBusy(true); setError(null);
    try {
      await apiFetch(base + action.path, { method: action.active === undefined ? "POST" : "PATCH",
        body: JSON.stringify({ confirmed: true, reason: reason.trim(), ...(action.active === undefined ? {} : { active: action.active }) }) });
      setNotice("Action recorded in the audit history."); setAction(null); setReason(""); setRefresh(v => v + 1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const beginAction = (value: NonNullable<typeof action>) => { setReason(""); setAction(value); };
  const totals = overview?.totals;
  const alertList = overview?.alerts || [];
  const alerts = <section className="panel p-4"><div className="flex flex-wrap items-center justify-between gap-2">
    <h3 className="font-semibold text-ink">Active operational alerts</h3>
    <button className="btn-secondary px-3 py-2 text-sm" disabled={busy} onClick={() => void refreshAlerts()}>Refresh alerts</button>
  </div><p className="mt-1 text-xs text-muted">Refresh evaluates current queue, integration and local service conditions.</p>
    {alertList.length ? <ul className="mt-3 space-y-3">{alertList.map(a => <li key={a.id} className="rounded-lg border border-line p-3">
      <p className="font-medium text-ink">{a.summary}</p><p className="text-xs text-muted">{a.severity} · {a.component} · {a.occurrences} observed</p>
      <div className="mt-2 flex flex-wrap gap-3 text-sm">
        <button className="text-brand underline" onClick={() => viewAlert(a)}>View details</button>
        {a.acknowledged_at ? <span className="text-muted">Acknowledged {stamp(a.acknowledged_at)}</span> :
          <button className="btn-secondary px-3 py-1" onClick={() => beginAction({ path: `/alerts/${a.id}/acknowledge`, label: "Acknowledge alert" })}>Acknowledge</button>}
      </div></li>)}</ul> : <p className="mt-3 text-sm text-muted">No active alerts in the last evaluation.</p>}
  </section>;

  return <section className="mt-6 space-y-4" aria-label="Platform operations">
    <header><p className="text-xs font-semibold uppercase tracking-wide text-brand">Platform operations</p>
      <h2 className="mt-1 text-2xl font-semibold text-ink">Admin overview</h2>
      <p className="text-sm text-muted">Marketplace activity, service health and administrative controls.</p></header>
    <nav aria-label="Admin operations sections" className="flex flex-wrap gap-2">{tabs.map(([key, label]) =>
      <button key={key} type="button" aria-current={tab === key ? "page" : undefined} onClick={() => selectTab(key)}
        className={tab === key ? "btn-primary px-3 py-2 text-sm" : "btn-secondary px-3 py-2 text-sm"}>{label}</button>)}</nav>
    {notice && <p role="status" className="text-sm text-brand">{notice}</p>}
    {error ? <ErrorBanner error={error} onRetry={() => setRefresh(v => v + 1)} /> : null}
    {action && <form className="panel space-y-3 p-4" onSubmit={e => { e.preventDefault(); void submitAction(); }}>
      <h3 className="font-semibold text-ink">Confirm {action.label.toLowerCase()}</h3>
      <label className="block text-sm text-muted">Reason for audit history
        <input required minLength={3} maxLength={300} className="input mt-1 w-full" value={reason} onChange={e => setReason(e.target.value)} /></label>
      <div className="flex gap-2"><button className="btn-primary px-4 py-2" disabled={busy || reason.trim().length < 3}>Confirm</button>
        <button type="button" className="btn-secondary px-4 py-2" onClick={() => setAction(null)}>Cancel</button></div></form>}
    {loading ? <LoadingSkeleton rows={2} /> : <>
      {tab === "overview" && overview && <>
        <form className="panel flex flex-wrap items-end gap-3 p-4" onSubmit={e => {
          e.preventDefault(); const p = new URLSearchParams(); if (range.start) p.set("start", range.start); if (range.end) p.set("end", range.end);
          setApplied(p.size ? "?" + p : ""); setRefresh(v => v + 1);
        }}><label className="text-sm text-muted">From (UTC)<input type="date" className="input block" value={range.start} onChange={e => setRange({ ...range, start: e.target.value })} /></label>
          <label className="text-sm text-muted">Through (UTC)<input type="date" className="input block" value={range.end} onChange={e => setRange({ ...range, end: e.target.value })} /></label>
          <button className="btn-primary px-4 py-2 text-sm">Apply range</button>
          <button type="button" className="btn-secondary px-4 py-2 text-sm" onClick={() => { setRange({ start: "", end: "" }); setApplied(""); setRefresh(v => v + 1); }}>Last 30 days</button>
          <p className="text-xs text-muted">Showing {overview.range.start} through {overview.range.end}</p></form>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(totals || {}).filter(([, v]) => typeof v === "number").map(([key, value]) =>
            <div className="panel p-4" key={key}><p className="text-sm capitalize text-muted">{key.replaceAll("_", " ")}</p>
              <p className="text-2xl font-semibold text-ink">{value as number}</p></div>)}
        </div>
        <div className="grid gap-3 md:grid-cols-2">{Object.entries(overview.trends).map(([key, rows]) =>
          <Trend key={key} title={key === "registrations" ? "New registrations" : key.toUpperCase() === "RFQS" ? "RFQs" : key[0].toUpperCase() + key.slice(1)} rows={rows} />)}
          <Groups title="Organization types" rows={Array.isArray(totals?.organizations) ? totals.organizations : []} />
          <Groups title="Commodity listings in range" rows={overview.commodities} />
          <Groups title="Registration countries in range" rows={overview.countries} />
          <Groups title="Consented analytics events" rows={overview.consented_events} />
          <Groups title="Research job status" rows={overview.jobs} />
          <section id="integration-health" className="panel p-4"><h3 className="font-semibold text-ink">Integration status</h3>
            {overview.health.integrations.length ? <ul className="mt-3 space-y-2 text-sm text-muted">{overview.health.integrations.map(i =>
              <li key={`${i.slug}-${i.status}`}><strong className="text-ink">{i.slug}</strong> · {i.status} · {i.count} · Last check {stamp(i.checked_at)}</li>)}</ul>
              : <p className="mt-2 text-sm text-muted">No integration status recorded.</p>}</section>
        </div>
        <section id="platform-health" className="panel p-4"><h3 className="font-semibold text-ink">Platform health</h3>
          <p className="text-xs text-muted">Checked {stamp(overview.health.checked_at)}</p>
          <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">{["api", "database", "storage", "local_model"].map(k =>
            <div key={k} className="flex justify-between gap-2"><dt className="capitalize text-muted">{k.replaceAll("_", " ")}</dt><dd className="text-ink">{overview.health[k as "api"]}</dd></div>)}
            {Object.entries(overview.health.queue).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="capitalize text-muted">{k.replaceAll("_", " ")}</dt><dd>{v}</dd></div>)}</dl>
          <h4 className="mt-4 font-semibold text-ink">Recorded provider usage</h4>
          {overview.usage.length ? <ul className="text-sm text-muted">{overview.usage.map((u, i) => <li key={i}>{u.provider} · {u.metric} · {u.quantity} · estimated ${u.estimated_usd}</li>)}</ul> :
            <p className="text-sm text-muted">No usage recorded in this period.</p>}</section>
        {alerts}
      </>}
      {tab === "alerts" && overview && alerts}
      {(["users", "companies", "jobs", "audit"] as Tab[]).includes(tab) && <>
        <form className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); setFilter(search); setIndex(1); }}>
          <label className="text-sm text-muted">{tab === "users" ? "Name or email" : tab === "companies" ? "Verification status" : tab === "jobs" ? "Job status" : "Exact action"}
            {tab === "companies" || tab === "jobs" ? <select className="input block" value={search} onChange={e => setSearch(e.target.value)}>
              <option value="">All</option>{(tab === "companies" ? ["unverified", "pending", "verified", "rejected", "expired"] : ["queued", "running", "completed", "partial", "failed", "cancelled"]).map(v => <option key={v}>{v}</option>)}</select> :
              <input className="input block" value={search} maxLength={100} onChange={e => setSearch(e.target.value)} />}</label>
          <button className="btn-primary px-4 py-2">Apply filter</button></form>
        {page?.tab === tab && (page.items.length ? <div className="space-y-3">{page.items.map(row => <article className="panel break-words p-4 text-sm" key={row.id}>
          {tab === "users" && <><h3 className="font-semibold text-ink">{String(row.name)} · {row.active ? "Active" : "Inactive"}</h3>
            <p className="text-muted">{String(row.email)} {row.is_demo ? "· Demo" : ""}</p>
            <p className="text-muted">{(row.memberships as { organization: string; role: string; access: string[] }[]).map(m => `${m.organization} (${m.role} · ${m.access.join(", ")})`).join(" | ") || "No memberships"}</p>
            {Boolean(row.can_change) && <button className="btn-secondary mt-2 px-3 py-1" onClick={() => beginAction({ path: `/users/${row.id}`, label: row.active ? "Deactivate account" : "Reactivate account", active: !row.active })}>{row.active ? "Deactivate" : "Reactivate"}</button>}</>}
          {tab === "companies" && <><Link className="font-semibold text-brand underline" href={`/companies/${row.id}`}>{String(row.name)}</Link>
            <p className="text-muted">{String(row.type)} · {String(row.country)} · {String(row.verification)} · {String(row.moderation)}</p>
            <p className="text-xs text-muted">{(row.claims as { scope: string; status: string; checked_at: string }[]).map(c => `${c.scope}: ${c.status} · ${stamp(c.checked_at)}`).join(" | ") || "No reviewed claims"}</p>
            <a href="#moderation" className="text-brand underline">Review queue</a></>}
          {tab === "jobs" && <><h3 className="font-semibold text-ink">{String(row.status)} · {String(row.id)}</h3>
            <p className="text-muted">Provider {String(row.provider)} · Attempts {String(row.attempts)} · {stamp(row.created_at)}</p>
            <p className="text-xs text-muted">{(row.history as { status: string; at: string }[] | undefined)?.map(h => `${h.status} · ${stamp(h.at)}`).join(" | ")}</p>
            {(["retry", "cancel"] as const).filter(a => row[`can_${a}`]).map(a => <button key={a} className="btn-secondary mt-2 mr-2 px-3 py-1 capitalize" onClick={() => beginAction({ path: `/jobs/${row.id}/${a}`, label: `${a} job` })}>{a}</button>)}</>}
          {tab === "audit" && <><h3 className="font-semibold text-ink">{String(row.action)}</h3><p className="text-muted">{String(row.target_type)} · {String(row.target_id || "—")}</p>
            {Boolean(row.decision) && <p className="text-muted">Decision {String(row.decision)}</p>}
            <p className="text-xs text-muted">Actor {String(row.actor || "System")} · {stamp(row.created_at)}</p></>}
        </article>)}</div> : <EmptyState title="No matching records" description="Change the filter or try another page." />)}
        {page?.tab === tab && <div className="flex items-center gap-3 text-sm"><button className="btn-secondary px-3 py-2" disabled={index <= 1} onClick={() => setIndex(v => v - 1)}>Previous</button>
          <span>Page {index} · {page.total} records</span><button className="btn-secondary px-3 py-2" disabled={index * page.size >= page.total} onClick={() => setIndex(v => v + 1)}>Next</button></div>}
      </>}
    </>}
    <a href="#moderation" className="text-sm font-semibold text-brand underline">Open marketplace moderation and verification queue</a>
  </section>;
}
