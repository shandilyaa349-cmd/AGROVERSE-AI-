"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch, setStoredTokens } from "@/lib/api";
import { WorkspaceIntegrationTools } from "@/components/WorkspaceIntegrationTools";
import { WorkspaceSharedDownload } from "@/components/WorkspaceSharedDownload";

type Overview = { name: string; role: string; permissions: string[]; counts: Record<string, number>; plan: string;
  allowances: Record<string, number>; verification_status: string | null; recent_activity: { action: string; at: string }[] };
type Page<T> = { total: number; items: T[] };
type Member = { id: string; name: string; role: string; primary: boolean; trade_role: string };
type Share = { id: string; title: string; resource_type: string; owner_id: string; collection: string | null };
type Review = { id: string; action: string; target: string; digest: string; summary: Record<string, unknown>; status: string; requested_by: string };
type Invite = { id: string; role: string; expires_at: string; revoked_at: string | null; accepted_at: string | null };
type Audit = { actor_id: string | null; action: string; target: string | null; at: string };
type Integration = { id: string; name: string; enabled: boolean; status: string; last_checked_at: string | null };
type Rules = { rfq_publish: boolean; quote_accept: boolean; billing_plan: boolean };
const tabs = ["Overview", "Team", "Shared resources", "Approvals", "Reports", "Integrations", "Settings", "Audit history"] as const;
type Tab = typeof tabs[number];
const roleNames = ["owner", "admin", "procurement_manager", "supplier_manager", "research_analyst", "finance_viewer", "team_member"];
const pretty = (s: string) => s.replaceAll("_", " ").replace(/^./, x => x.toUpperCase());
const blankRules: Rules = { rfq_publish: false, quote_accept: false, billing_plan: false };

export function EnterpriseWorkspace() {
  const [overview, setOverview] = useState<Overview | null>(null), [tab, setTab] = useState<Tab>("Overview");
  const [error, setError] = useState(""), [notice, setNotice] = useState(""), [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0), [offset, setOffset] = useState(0), [search, setSearch] = useState("");
  const [members, setMembers] = useState<Page<Member>>({ total: 0, items: [] });
  const [invites, setInvites] = useState<Invite[]>([]), [shares, setShares] = useState<Page<Share>>({ total: 0, items: [] });
  const [reviews, setReviews] = useState<Review[]>([]), [audit, setAudit] = useState<Page<Audit>>({ total: 0, items: [] });
  const [integrations, setIntegrations] = useState<Integration[]>([]), [rules, setRules] = useState<Rules>(blankRules);
  const [roleMatrix, setRoleMatrix] = useState<Record<string, string[]>>({});
  const [knowledge, setKnowledge] = useState(true), [email, setEmail] = useState(""), [role, setRole] = useState("team_member");
  const [trade, setTrade] = useState("buyer"), [token, setToken] = useState(""), [acceptToken, setAcceptToken] = useState("");
  const [action, setAction] = useState("rfq_publish"), [target, setTarget] = useState("");
  const [detail, setDetail] = useState<Record<string, unknown> | null>(null);
  const [start, setStart] = useState(""), [end, setEnd] = useState(""), [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const can = (permission: string) => Boolean(overview && (overview.permissions.includes("*") || overview.permissions.includes(permission)));

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(async () => {
      const data = await apiFetch<Overview>("/workspace");
      if (!active) return;
      setOverview(data);
      const allowed = (p: string) => data.permissions.includes("*") || data.permissions.includes(p);
      if (tab === "Team" && allowed("team.manage")) {
        const [m, i] = await Promise.all([apiFetch<Page<Member>>(`/workspace/team?offset=${offset}&search=${encodeURIComponent(search)}`), apiFetch<Invite[]>("/workspace/invitations")]);
        if (active) { setMembers(m); setInvites(i); }
      } else if (tab === "Shared resources" && allowed("shares.read")) {
        const data = await apiFetch<Page<Share>>(`/workspace/shares?offset=${offset}`); if (active) setShares(data);
      } else if (tab === "Approvals" && allowed("approvals.decide")) {
        const data = await apiFetch<Review[]>("/workspace/approvals"); if (active) setReviews(data);
      } else if (tab === "Audit history" && allowed("audit.read")) {
        const data = await apiFetch<Page<Audit>>(`/workspace/audit?offset=${offset}&action=${encodeURIComponent(search)}`); if (active) setAudit(data);
      } else if (tab === "Integrations" && allowed("integrations.manage")) {
        const data = await apiFetch<Integration[]>("/workspace/integrations"); if (active) setIntegrations(data);
      } else if (tab === "Settings" && allowed("workspace.manage")) {
        const [data, matrix] = await Promise.all([apiFetch<{ approval_rules: Partial<Rules>; ai_settings: { shared_knowledge_enabled?: boolean } }>("/workspace/settings"), apiFetch<Record<string, string[]>>("/workspace/roles")]);
        if (active) { setRules({ ...blankRules, ...data.approval_rules }); setKnowledge(data.ai_settings.shared_knowledge_enabled !== false); setRoleMatrix(matrix); }
      }
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Workspace unavailable."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [tab, offset, search, version]);

  function select(t: Tab) { setTab(t); setOffset(0); setSearch(""); setError(""); setNotice(""); setDetail(null); setLoading(true); }
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Action failed."); }
    finally { setBusy(false); }
  }
  async function send(path: string, method: string, body?: unknown) {
    await apiFetch(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    setNotice("Workspace updated."); setVersion(v => v + 1);
  }
  async function downloadReport() {
    const blob = await apiFetch<Blob>(`/workspace/report?format=csv&start=${encodeURIComponent(new Date(start).toISOString())}&end=${encodeURIComponent(new Date(end).toISOString())}`, { responseType: "blob" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = "workspace-report.csv"; a.click(); URL.revokeObjectURL(url);
  }
  const pages = tab === "Team" ? members.total : tab === "Shared resources" ? shares.total : audit.total;
  const visibleTabs = tabs.filter(t => t === "Team" ? can("team.manage") : t === "Integrations" ? can("integrations.manage") :
    t === "Settings" ? can("workspace.manage") : t === "Audit history" || t === "Reports" ? can("audit.read") :
    t === "Approvals" ? can("approvals.decide") || can("approvals.request") || can("billing.manage") : true);
  return <div className="enterprise-shell">
    <aside className="enterprise-nav"><p className="account-eyebrow">Organization workspace</p><strong>{overview?.name || "Workspace"}</strong>
      <nav aria-label="Workspace sections">{visibleTabs.map(t => <button key={t} type="button" aria-current={tab === t ? "page" : undefined} onClick={() => select(t)}>{t}</button>)}</nav>
      {can("billing.read") && <Link className="account-link" href="/settings/billing">Billing settings</Link>}
      <Link className="account-link" href="/settings#organization">Company profile</Link>
    </aside>
    <main className="enterprise-content"><header><p className="account-eyebrow">Enterprise workspace</p><h1>{tab}</h1>
      {can("workspace.manage") && <Link className="btn-secondary" href="/developers">Developer portal</Link>}</header>
      {error && <p role="alert">{error} <button className="btn-secondary" onClick={() => { setError(""); setVersion(v => v + 1); }}>Retry</button></p>}
      {notice && <p role="status" className="account-notice">{notice}</p>}
      {loading && !overview && <p role="status">Loading workspace…</p>}
      {overview && tab === "Overview" && <><section className="account-card"><h2>{overview.name}</h2>
        <p>Role · {pretty(overview.role)} · Plan · {pretty(overview.plan)}</p>
        <p>Company verification · {overview.verification_status ? pretty(overview.verification_status) : "Unavailable"}</p>
        <div className="enterprise-stats">{Object.entries(overview.counts).map(([k, v]) => <div key={k}><strong>{v}</strong><span>{pretty(k)}</span></div>)}</div>
        <p>Allowances · {overview.allowances.seats} seats · {overview.allowances.research} research runs/month</p></section>
        {can("audit.read") && <section className="account-card"><h2>Recent workspace activity</h2>
          {!overview.recent_activity.length ? <p>No workspace events yet.</p> : overview.recent_activity.map((event, index) =>
            <div className="enterprise-row" key={`${event.at}-${index}`}><strong>{pretty(event.action.replace("workspace.", ""))}</strong><span>{new Date(event.at).toLocaleString()}</span></div>)}</section>}
        <section className="account-card"><h2>Join another workspace</h2><p>Enter a one-time invitation token shared manually by an authorized member.</p>
          <form onSubmit={e => { e.preventDefault(); void run(async () => {
            const s = await apiFetch<{ access_token: string; refresh_token: string }>("/workspace/invitations/accept", { method: "POST", body: JSON.stringify({ token: acceptToken }) });
            setStoredTokens(s.access_token, s.refresh_token); window.location.replace("/workspace");
          }); }}><label>Invitation token<input type="password" required value={acceptToken} onChange={e => setAcceptToken(e.target.value)} autoComplete="off" /></label>
            <button className="btn-primary" disabled={busy}>Accept invitation</button></form>
          <Link className="account-link" href="/settings/billing">Switch authorized organizations</Link></section></>}
      {tab === "Team" && can("team.manage") && <><section className="account-card"><h2>Invite a member</h2>
        <form onSubmit={e => { e.preventDefault(); void run(async () => {
          const r = await apiFetch<{ token: string }>("/workspace/invitations", { method: "POST", body: JSON.stringify({ email, role, trade_role: trade }) });
          setToken(r.token); setEmail(""); setVersion(v => v + 1);
        }); }}><label>Email<input type="email" required value={email} onChange={e => setEmail(e.target.value)} /></label>
          <label>Workspace role<select value={role} onChange={e => setRole(e.target.value)}>{roleNames.map(r => <option key={r} value={r}>{pretty(r)}</option>)}</select></label>
          <label>Trade identity<select value={trade} onChange={e => setTrade(e.target.value)}><option value="buyer">Buyer</option><option value="supplier">Supplier</option></select></label>
          <button className="btn-primary" disabled={busy}>Create invitation</button></form>
        {token && <p role="status">Copy this one-time token to the intended member manually. No email was sent.<input readOnly value={token} aria-label="One-time invitation token" onFocus={e => e.target.select()} /></p>}</section>
        <section className="account-card"><h2>Members</h2><label>Search members<input value={search} onChange={e => { setSearch(e.target.value); setOffset(0); }} /></label>
          {members.items.map(m => <div className="enterprise-row" key={m.id}><strong>{m.name}</strong><span>{pretty(m.role)} · {m.trade_role}{m.primary ? " · Primary" : ""}</span>
            {!m.primary && <><select aria-label={`Role for ${m.name}`} value={m.role} disabled={busy} onChange={e => { const r = e.target.value; if (window.confirm(`Change ${m.name}'s role?`)) void run(() => send(`/workspace/team/${m.id}`, "PATCH", { role: r })); }}>{roleNames.map(r => <option key={r} value={r}>{pretty(r)}</option>)}</select>
            <button className="btn-secondary" disabled={busy} onClick={() => { if (window.confirm("Remove this member?")) void run(() => send(`/workspace/team/${m.id}`, "DELETE")); }}>Remove</button></>}</div>)}
        </section><section className="account-card"><h2>Invitations</h2>{!invites.length && <p>No invitations.</p>}{invites.map(i => <div className="enterprise-row" key={i.id}>
          {pretty(i.role)} · {i.revoked_at ? "Revoked" : i.accepted_at ? "Accepted" : `Expires ${new Date(i.expires_at).toLocaleDateString()}`}
          {!i.revoked_at && !i.accepted_at && <button className="btn-secondary" disabled={busy} onClick={() => void run(() => send(`/workspace/invitations/${i.id}/revoke`, "POST"))}>Revoke</button>}</div>)}</section></>}
      {tab === "Shared resources" && <section className="account-card"><h2>Organization library</h2><p>Share items from Shortlist or ASK. Personal conversations stay private.</p>
        <Link className="account-link" href="/shortlist">Open shortlist</Link> · <Link className="account-link" href="/ask">Open ASK</Link>
        {!shares.items.length && <p>No shared resources.</p>}{shares.items.map(s => <div className="enterprise-row" key={s.id}><strong>{s.title}</strong><span>{pretty(s.resource_type)} · Organization access</span>
          <button className="btn-secondary" onClick={() => void run(async () => setDetail(await apiFetch<Record<string, unknown>>(`/workspace/shares/${s.id}`)))}>View</button>
          {s.resource_type === "trade_document" && <WorkspaceSharedDownload id={s.id} title={s.title} />}
          {can("shares.write") && <button className="btn-secondary" onClick={() => { if (window.confirm("Remove organization sharing?")) void run(() => send(`/workspace/shares/${s.id}`, "DELETE")); }}>Unshare</button>}</div>)}
        {detail && <pre className="enterprise-detail">{JSON.stringify(detail, null, 2)}</pre>}</section>}
      {tab === "Approvals" && <><section className="account-card"><h2>Request a review</h2><p>Enter an RFQ draft ID, quotation ID, plan such as pro_buyer:monthly:INR, trial plan such as pro_buyer, or renewal for cancellation.</p>
        <form onSubmit={e => { e.preventDefault(); void run(async () => { await send("/workspace/approvals", "POST", { action, target }); setTarget(""); }); }}>
          <label>Action<select value={action} onChange={e => setAction(e.target.value)}>{["rfq_publish", "quote_accept", "billing_plan", "billing_trial", "billing_cancel"].map(a => <option key={a} value={a}>{pretty(a)}</option>)}</select></label>
          <label>Target<input required value={target} onChange={e => setTarget(e.target.value)} /></label><button className="btn-primary" disabled={busy}>Request review</button></form></section>
        {can("approvals.decide") && <section className="account-card"><h2>Review queue</h2>{!reviews.length && <p>No reviews.</p>}{reviews.map(r => <div className="enterprise-row" key={r.id}>
          <strong>{pretty(r.action)} · {r.status}</strong><pre className="enterprise-detail">{JSON.stringify(r.summary, null, 2)}</pre>
          {r.status === "pending" && ["approved", "rejected"].map(d => <button key={d} className="btn-secondary" onClick={() => { if (window.confirm(`${pretty(d)} this exact action?`)) void run(() => send(`/workspace/approvals/${r.id}/decision`, "POST", { decision: d, digest: r.digest, confirmed: true })); }}>{pretty(d)}</button>)}</div>)}</section>}</>}
      {tab === "Reports" && <section className="account-card"><h2>Activity report</h2><form onSubmit={e => { e.preventDefault(); void run(async () => {
        const params = new URLSearchParams({ start: new Date(start).toISOString(), end: new Date(end).toISOString() });
        setReport(await apiFetch<Record<string, unknown>>(`/workspace/report?${params}`));
      }); }}><label>Start date<input type="date" required value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>End date, exclusive<input type="date" required value={end} onChange={e => setEnd(e.target.value)} /></label>
        <button className="btn-primary" disabled={busy}>Generate</button><button type="button" className="btn-secondary" disabled={busy || !start || !end} onClick={() => void run(downloadReport)}>Export CSV</button></form>
        {report && <pre className="enterprise-detail">{JSON.stringify(report, null, 2)}</pre>}</section>}
      {tab === "Integrations" && can("integrations.manage") && <section className="account-card"><h2>Connection status</h2><p>External tools require existing platform review and per-call approval.</p>
        {!integrations.length && <p>No connections configured.</p>}{integrations.map(i => <div className="enterprise-row" key={i.id}><strong>{i.name}</strong><span>{i.status} · Last checked {i.last_checked_at || "never"}</span>
          <WorkspaceIntegrationTools id={i.id} />
          {i.enabled && <button className="btn-secondary" onClick={() => { if (window.confirm("Revoke this integration and its stored credentials?")) void run(() => send(`/workspace/integrations/${i.id}/revoke`, "POST")); }}>Revoke</button>}</div>)}</section>}
      {tab === "Settings" && can("workspace.manage") && <><section className="account-card"><h2>Approval rules</h2><form onSubmit={e => { e.preventDefault(); void run(() => send("/workspace/settings/approval-rules", "PUT", rules)); }}>
        {(Object.keys(rules) as (keyof Rules)[]).map(k => <label key={k}><input type="checkbox" checked={rules[k]} onChange={e => setRules({ ...rules, [k]: e.target.checked })} /> Require review for {pretty(k)}</label>)}
        <button className="btn-primary" disabled={busy}>Save rules</button></form></section>
        <section className="account-card"><h2>Roles and permissions</h2>{Object.entries(roleMatrix).map(([name, permissions]) => <details key={name}><summary>{pretty(name)}</summary><p>{permissions.includes("*") ? "All workspace permissions" : permissions.map(pretty).join(" · ")}</p></details>)}</section>
        <section className="account-card"><h2>Shared AI knowledge</h2><label><input type="checkbox" checked={knowledge} onChange={e => setKnowledge(e.target.checked)} /> Allow shared documents in research</label>
          <button className="btn-secondary" disabled={busy} onClick={() => void run(() => send("/workspace/settings/ai", "PUT", { shared_knowledge_enabled: knowledge }))}>Save AI settings</button></section>
        <section className="account-card"><h2>Single sign-on</h2><p>SSO is disabled. Existing secure sign-in remains available. An identity provider must be configured and verified before activation.</p>
          <Link className="account-link" href="/settings">Account security settings</Link></section></>}
      {tab === "Audit history" && can("audit.read") && <section className="account-card"><h2>Workspace audit events</h2><label>Filter by action<input value={search} onChange={e => { setSearch(e.target.value); setOffset(0); }} /></label>
        {!audit.items.length && <p>No matching events.</p>}{audit.items.map((a, i) => <div className="enterprise-row" key={`${a.at}-${i}`}><strong>{a.action}</strong><span>{new Date(a.at).toLocaleString()} · Actor {a.actor_id || "system"}</span></div>)}</section>}
      {["Team", "Shared resources", "Audit history"].includes(tab) && pages > 25 && <nav aria-label="Results pages" className="enterprise-row">
        <button className="btn-secondary" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button>
        <span>{offset + 1}–{Math.min(offset + 25, pages)} of {pages}</span><button className="btn-secondary" disabled={offset + 25 >= pages} onClick={() => setOffset(offset + 25)}>Next</button></nav>}
    </main>
  </div>;
}
