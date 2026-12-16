"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { apiFetch } from "@/lib/api";
import { formatDate, statusLabel, topicLabel, type HelpArticle, type Priority, type SupportTicket, type TicketDetail } from "@/lib/support";
import { downloadSupportAttachment } from "@/components/SupportDesk";

type Analytics = { total: number; open: number; overdue: number; categories: Record<string, number>;
  response_hours: number | null; resolution_hours: number | null; rating_count: number; rating_average: number | null;
  article_votes: { helpful: number; unhelpful: number } };
type Staff = { id: string; name: string };
const statuses = ["open", "in_progress", "waiting_customer", "resolved", "closed"];
const priorities = ["low", "normal", "high", "urgent"];
const categories = ["Getting Started", "Buyer Guide", "Supplier Guide", "ASK AI", "RFQs and Quotations",
  "Orders and Milestones", "Company Verification", "Account and Privacy", "Troubleshooting"];

function TicketReview({ id, staff, changed }: { id: string; staff: Staff[]; changed: () => void }) {
  const [row, setRow] = useState<TicketDetail | null>(null);
  const [status, setStatus] = useState("open");
  const [priority, setPriority] = useState<Priority>("normal");
  const [assignee, setAssignee] = useState("");
  const [reply, setReply] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    apiFetch<TicketDetail>("/admin/support/requests/" + id).then(r => {
      if (active) { setRow(r); setStatus(r.status); setPriority(r.priority); setAssignee(r.assigned_to || ""); }
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load ticket."); });
    return () => { active = false; };
  }, [id, reload]);
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (busy) return;
    setBusy(true); setError("");
    try {
      await apiFetch("/admin/support/requests/" + id, { method: "PATCH", body: JSON.stringify({
        status, priority, assigned_to: assignee || null, ...(reply.trim() ? { reply: reply.trim() } : {}),
        ...(note.trim() ? { internal_note: note.trim() } : {}),
      }) });
      setReply(""); setNote(""); setReload(n => n + 1); changed();
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save review."); }
    finally { setBusy(false); }
  }
  return <section className="support-thread"><h2>Ticket review</h2>
    {error && <p role="alert">{error}</p>}
    {!row ? <p role="status">Loading ticket…</p> : <>
      <h3>{row.subject}</h3><p>{topicLabel(row.topic)} · {formatDate(row.created_at)}</p>
      {row.feedback_type && <p>{statusLabel(row.feedback_type)} {row.rating ? " · " + row.rating + "/5" : ""}</p>}
      <div className="support-answer"><strong>Customer</strong><p className="whitespace-pre-wrap">{row.message}</p></div>
      {row.messages.map(m => <div key={m.id} className="support-answer">
        <strong>{m.internal ? "Internal note" : m.staff ? "Support reply" : "Customer"} · {formatDate(m.created_at)}</strong>
        <p className="whitespace-pre-wrap">{m.body}</p></div>)}
      {row.attachments.map(a => <button key={a.id} className="support-link" onClick={async () => {
        try { await downloadSupportAttachment("/admin/support/requests/" + id + "/attachments/" + a.id, a.filename); }
        catch (e) { setError(e instanceof Error ? e.message : "Download failed."); }
      }}>{a.filename}</button>)}
      <form className="support-form" onSubmit={save}>
        <div className="support-filters">
          <label>Status<select className="input-dark" value={status} onChange={e => setStatus(e.target.value)}>
            {statuses.map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}</select></label>
          <label>Priority<select className="input-dark" value={priority} onChange={e => setPriority(e.target.value as Priority)}>
            {priorities.map(p => <option key={p} value={p}>{statusLabel(p)}</option>)}</select></label>
          <label>Assigned to<select className="input-dark" value={assignee} onChange={e => setAssignee(e.target.value)}>
            <option value="">Unassigned</option>{staff.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        </div>
        <label>Reply visible to customer<textarea className="input-dark" maxLength={3000} value={reply} onChange={e => setReply(e.target.value)} /></label>
        <label>Internal note, staff only<textarea className="input-dark" maxLength={3000} value={note} onChange={e => setNote(e.target.value)} /></label>
        <button className="btn-primary justify-self-start" disabled={busy}>{busy ? "Saving…" : "Save review"}</button>
      </form>
    </>}
  </section>;
}

function KnowledgeEditor() {
  const [articles, setArticles] = useState<HelpArticle[]>([]);
  const [form, setForm] = useState<HelpArticle>({ slug: "", title: "", category: categories[0], body: "", state: "draft",
    audience: "public", revision: 0, updated_at: "" });
  const [history, setHistory] = useState<{ revision: number; created_at: string }[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    apiFetch<HelpArticle[]>("/admin/support/articles").then(a => { if (active) setArticles(a); })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load articles."); });
    return () => { active = false; };
  }, [reload]);
  async function select(slug: string) {
    const a = articles.find(item => item.slug === slug);
    setForm(a || { slug: "", title: "", category: categories[0], body: "", state: "draft", audience: "public", revision: 0, updated_at: "" });
    setHistory([]); setNotice(""); setError("");
    if (a) {
      try { setHistory(await apiFetch("/admin/support/articles/" + slug + "/revisions")); }
      catch (e) { setError(e instanceof Error ? e.message : "Could not load revisions."); }
    }
  }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const { slug, title, category, body, state, audience } = form;
      const saved = await apiFetch<HelpArticle>("/admin/support/articles/" + slug, {
        method: "PUT", body: JSON.stringify({ slug, title, category, body, state, audience }),
      });
      setForm(saved); setReload(n => n + 1); setNotice("Article revision saved.");
      setHistory(await apiFetch("/admin/support/articles/" + slug + "/revisions"));
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save article."); }
    finally { setBusy(false); }
  }
  return <section className="support-thread"><h2>Knowledge base</h2>
    <label>Select article<select className="input-dark" value={form.revision ? form.slug : ""} onChange={e => void select(e.target.value)}>
      <option value="">New article</option>{articles.map(a => <option key={a.slug} value={a.slug}>{a.title} · {a.state}</option>)}
    </select></label>
    <form className="support-form" onSubmit={save}>
      <label>Slug<input className="input-dark" required pattern="[a-z0-9]+(-[a-z0-9]+)*" readOnly={form.revision > 0}
        value={form.slug} onChange={e => setForm({ ...form, slug: e.target.value })} /></label>
      <label>Title<input className="input-dark" required minLength={3} maxLength={180} value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} /></label>
      <div className="support-filters">
        <label>Category<select className="input-dark" value={form.category} onChange={e => setForm({ ...form, category: e.target.value })}>{categories.map(c => <option key={c}>{c}</option>)}</select></label>
        <label>State<select className="input-dark" value={form.state} onChange={e => setForm({ ...form, state: e.target.value as HelpArticle["state"] })}><option value="draft">Draft</option><option value="published">Published</option></select></label>
        <label>Audience<select className="input-dark" value={form.audience} onChange={e => setForm({ ...form, audience: e.target.value as HelpArticle["audience"] })}><option value="public">Public</option><option value="internal">Internal</option></select></label>
      </div>
      <label>Article text<textarea className="input-dark" required minLength={20} maxLength={16000} rows={8} value={form.body} onChange={e => setForm({ ...form, body: e.target.value })} /></label>
      <button className="btn-primary justify-self-start" disabled={busy}>Save revision</button>
    </form>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {history.length > 0 && <p>Revisions · {history.map(h => "v" + h.revision + " " + formatDate(h.created_at)).join(" · ")}</p>}
  </section>;
}

export default function Page() {
  const { role, loading } = useAuth();
  const [tab, setTab] = useState("queue");
  const [rows, setRows] = useState<SupportTicket[]>([]);
  const [staff, setStaff] = useState<Staff[]>([]);
  const [metrics, setMetrics] = useState<Analytics | null>(null);
  const [selected, setSelected] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (role !== "admin") return;
    let active = true;
    const timer = window.setTimeout(() => {
      setReady(false); setError("");
      const params = new URLSearchParams({ offset: String(offset), q: query, ...(status ? { status } : {}), ...(priority ? { priority } : {}) });
      Promise.all([apiFetch<SupportTicket[]>("/admin/support/requests?" + params),
        apiFetch<Staff[]>("/admin/support/staff"), apiFetch<Analytics>("/admin/support/analytics")])
        .then(([r, s, a]) => { if (active) { setRows(r); setStaff(s); setMetrics(a); setReady(true); } })
        .catch(e => { if (active) { setError(e instanceof Error ? e.message : "Could not load support dashboard."); setReady(true); } });
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [role, query, status, priority, offset, reload]);
  if (loading) return <p role="status">Checking access…</p>;
  if (role !== "admin") return <p>Administrator access required.</p>;
  return <div className="support-page"><header><p className="support-eyebrow">Operations</p><h1>Support workspace</h1>
    <p>Review private tickets, manage published guidance and inspect aggregate activity.</p></header>
    <nav className="support-tabs" aria-label="Support workspace sections">
      {[["queue", "Ticket queue"], ["analytics", "Analytics"], ["knowledge", "Knowledge base"]].map(([key, label]) =>
        <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
    </nav>
    {error && <p role="alert">{error} <button onClick={() => setReload(n => n + 1)}>Retry</button></p>}
    {tab === "knowledge" ? <KnowledgeEditor /> : !ready ? <p role="status">Loading support data…</p> : tab === "analytics" ?
      <section className="support-thread"><h2>Aggregate support activity</h2>
        {metrics && <><div className="support-metrics">{[["Total", metrics.total], ["Open", metrics.open], ["Overdue", metrics.overdue],
          ["Avg first response (hours)", metrics.response_hours ?? "No data"], ["Avg resolution (hours)", metrics.resolution_hours ?? "No data"],
          ["Satisfaction", metrics.rating_average === null ? "No ratings" : metrics.rating_average + " / 5 (" + metrics.rating_count + ")"]].map(([label, value]) =>
          <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
          <h3>Categories</h3><ul>{Object.entries(metrics.categories).map(([key, count]) => <li key={key}>{topicLabel(key)} · {count}</li>)}</ul>
          <p>Article votes · {metrics.article_votes.helpful} helpful, {metrics.article_votes.unhelpful} unhelpful</p>
          <p>Overdue means no first response within the internal priority target of 4, 12, 24 or 48 hours.</p></>}
      </section> :
      <section className="support-thread"><h2>Ticket queue</h2>
        <div className="support-filters">
          <label>Search<input className="input-dark" value={query} onChange={e => { setQuery(e.target.value); setOffset(0); }} /></label>
          <label>Status<select className="input-dark" value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">All</option>{statuses.map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}</select></label>
          <label>Priority<select className="input-dark" value={priority} onChange={e => { setPriority(e.target.value); setOffset(0); }}>
            <option value="">All</option>{priorities.map(p => <option key={p} value={p}>{statusLabel(p)}</option>)}</select></label>
        </div>
        <div className="support-ticket-list">{rows.map(r => <button key={r.id} aria-pressed={selected === r.id} onClick={() => setSelected(r.id)}>
          <strong>{r.subject}</strong><span>{statusLabel(r.status)} · {statusLabel(r.priority)} · {formatDate(r.created_at)}</span></button>)}</div>
        {!rows.length && <p>No matching tickets.</p>}
        <div className="flex gap-2"><button className="btn-secondary" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button>
          <button className="btn-secondary" disabled={rows.length < 50} onClick={() => setOffset(offset + 50)}>Next</button></div>
        {selected && <TicketReview key={selected} id={selected} staff={staff} changed={() => setReload(n => n + 1)} />}
      </section>}
  </div>;
}
