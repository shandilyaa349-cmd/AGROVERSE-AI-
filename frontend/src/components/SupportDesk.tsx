"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, statusLabel, topicLabel, topics, type Priority, type SupportTicket, type TicketDetail } from "@/lib/support";
import { PublicInfo } from "./PublicInfo";

export async function downloadSupportAttachment(path: string, filename: string) {
  const blob = await apiFetch<Blob>(path, { responseType: "blob" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url; link.download = filename; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function SupportDesk() {
  const { user, org } = useAuth();
  return <SupportDeskWorkspace key={(user?.id || "guest") + ":" + (org?.id || "")} />;
}

function SupportDeskWorkspace() {
  const { isAuthenticated, loading } = useAuth();
  const [rows, setRows] = useState<SupportTicket[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [topic, setTopic] = useState("account");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [priority, setPriority] = useState<Priority>("normal");
  const [feedbackType, setFeedbackType] = useState("bug");
  const [rating, setRating] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [notifications, setNotifications] = useState<boolean | null>(null);
  const [reload, setReload] = useState(0);
  const [enterpriseInquiry, setEnterpriseInquiry] = useState(false);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (!active) return;
      const params = new URLSearchParams(window.location.search);
      setSelected(params.get("ticket"));
      if (params.has("feedback")) setTopic("feedback");
      if (params.get("intent") === "enterprise") {
        setEnterpriseInquiry(true);
        setTopic("other");
        setSubject("Enterprise sales inquiry");
      }
    });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    Promise.all([apiFetch<SupportTicket[]>("/support/requests"), apiFetch<{ notifications_enabled: boolean }>("/support/preferences")])
      .then(([tickets, pref]) => { if (active) { setRows(tickets); setNotifications(pref.notifications_enabled); setLoaded(true); } })
      .catch(err => { if (active) { setError(err instanceof Error ? err.message : "Could not load requests."); setLoaded(true); } });
    return () => { active = false; };
  }, [isAuthenticated, reload]);
  useEffect(() => {
    if (!isAuthenticated || !selected) return;
    let active = true;
    apiFetch<TicketDetail>("/support/requests/" + selected).then(row => { if (active) setDetail(row); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : "Could not open request."); });
    return () => { active = false; };
  }, [isAuthenticated, selected, reload]);
  const refresh = useCallback(() => setReload(n => n + 1), []);
  async function action(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await work(); } catch (err) { setError(err instanceof Error ? err.message : "The request failed."); }
    finally { setBusy(false); }
  }
  async function upload(id: string, attachment: File) {
    const form = new FormData(); form.append("file", attachment);
    await apiFetch("/support/requests/" + id + "/attachments", { method: "POST", body: form });
  }
  function create(e: React.FormEvent) {
    e.preventDefault();
    void action(async () => {
      const ticket = await apiFetch<SupportTicket>("/support/requests", { method: "POST", body: JSON.stringify({
        topic, subject, message, priority, ...(topic === "feedback" ? { feedback_type: feedbackType, rating: rating ? Number(rating) : null } : {}),
      }) });
      setSelected(ticket.id); setSubject(""); setMessage(""); setNotice("Your request was saved.");
      if (file) {
        try { await upload(ticket.id, file); setFile(null); }
        catch { setError("Request saved. Screenshot upload failed. You can retry in the request."); }
      }
      refresh();
    });
  }
  if (loading) return <PublicInfo title="Support desk" intro="Checking your session."><p role="status">Loading…</p></PublicInfo>;
  if (!isAuthenticated) return <PublicInfo title="Support desk" intro="Get help with your account, sourcing or research.">
    <section><h2>Find an answer</h2><p>Browse the help library or sign in to create and review private requests.</p>
      <Link href="/help">Open Help Center</Link> · <Link href={enterpriseInquiry ? "/auth/login?next=%2Fcontact%3Fintent%3Denterprise" : "/auth/login?next=%2Fcontact"}>Sign in</Link> · <Link href="/auth/recovery">Account recovery</Link>
    </section></PublicInfo>;
  return <PublicInfo title="Support desk" intro="Create a private request, track replies or share product feedback.">
    {error && <p role="alert">{error} <button className="support-link" onClick={refresh}>Reload</button></p>}
    {notice && <p role="status">{notice}</p>}
    <section><h2>{enterpriseInquiry ? "Enterprise sales inquiry" : "New request"}</h2><p>Describe your request without passwords, tokens or sensitive documents.</p>
      <form className="support-form" onSubmit={create}>
        <label>Subject<input className="input-dark" required minLength={3} maxLength={160} value={subject} onChange={e => setSubject(e.target.value)} /></label>
        <div className="support-filters">
          <label>Category<select className="input-dark" value={topic} onChange={e => setTopic(e.target.value)}>
            {topics.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <label>Priority<select className="input-dark" value={priority} onChange={e => setPriority(e.target.value as Priority)}>
            {["low", "normal", "high", "urgent"].map(p => <option key={p} value={p}>{statusLabel(p)}</option>)}</select></label>
        </div>
        {topic === "feedback" && <div className="support-filters">
          <label>Feedback type<select className="input-dark" value={feedbackType} onChange={e => setFeedbackType(e.target.value)}>
            <option value="bug">Bug report</option><option value="feature">Feature request</option><option value="experience">Experience</option>
          </select></label>
          <label>Satisfaction rating<select className="input-dark" value={rating} onChange={e => setRating(e.target.value)}>
            <option value="">Optional</option>{[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n} / 5</option>)}</select></label>
        </div>}
        <label>Description<textarea className="input-dark" required minLength={10} maxLength={3000} rows={5} value={message} onChange={e => setMessage(e.target.value)} /></label>
        <label>Optional screenshot, PNG or JPEG up to 2 MB<input type="file" accept="image/png,image/jpeg" onChange={e => {
          const f = e.target.files?.[0] || null;
          if (f && (!["image/png", "image/jpeg"].includes(f.type) || f.size > 2 * 1024 * 1024)) {
            setError("Choose a PNG or JPEG screenshot under 2 MB."); setFile(null); e.target.value = "";
          } else { setError(""); setFile(f); }
        }} /></label>
        <button className="btn-primary justify-self-start" disabled={busy}>{busy ? "Saving…" : "Submit request"}</button>
      </form>
    </section>
    <section><h2>Your requests</h2>
      {!loaded ? <p role="status">Loading requests…</p> : !rows.length ? <p>No requests yet.</p> :
        <div className="support-ticket-list">{rows.map(row => <button key={row.id} type="button" aria-pressed={selected === row.id}
          onClick={() => { setError(""); setNotice(""); setSelected(row.id); }}>
          <strong>{row.subject}</strong><span>{topicLabel(row.topic)} · {statusLabel(row.status)} · {formatDate(row.created_at)}</span>
        </button>)}</div>}
      {selected && detail?.id === selected && <div className="support-thread">
        <h3>{detail.subject}</h3><p>{statusLabel(detail.status)} · {statusLabel(detail.priority)} priority</p>
        <div className="support-answer"><strong>Your request</strong><p className="whitespace-pre-wrap">{detail.message}</p></div>
        {detail.messages.map(m => <div className="support-answer" key={m.id}><strong>{m.staff ? "Support" : "You"} · {formatDate(m.created_at)}</strong>
          <p className="whitespace-pre-wrap">{m.body}</p></div>)}
        {detail.attachments.map(a => <button className="support-link" key={a.id} onClick={() => void action(async () => {
          await downloadSupportAttachment("/support/requests/" + detail.id + "/attachments/" + a.id, a.filename);
        })}>{a.filename}</button>)}
        {!["resolved", "closed"].includes(detail.status) && <>
          <form className="support-form" onSubmit={e => { e.preventDefault(); void action(async () => {
            await apiFetch("/support/requests/" + detail.id + "/messages", { method: "POST", body: JSON.stringify({ body: reply }) });
            setReply(""); setNotice("Reply saved."); refresh();
          }); }}>
            <label>Add a reply<textarea className="input-dark" required maxLength={3000} value={reply} onChange={e => setReply(e.target.value)} /></label>
            <button className="btn-secondary justify-self-start" disabled={busy}>Save reply</button>
          </form>
          <label>Add screenshot<input type="file" accept="image/png,image/jpeg" disabled={busy} onChange={e => {
            const f = e.target.files?.[0]; if (!f) return;
            if (!["image/png", "image/jpeg"].includes(f.type) || f.size > 2 * 1024 * 1024) { setError("Choose a PNG or JPEG under 2 MB."); return; }
            void action(async () => { await upload(detail.id, f); setNotice("Screenshot saved."); refresh(); });
          }} /></label>
          <button className="btn-secondary" disabled={busy} onClick={() => void action(async () => {
            await apiFetch("/support/requests/" + detail.id + "/resolve", { method: "POST" }); setNotice("Request marked resolved."); refresh();
          })}>Mark resolved</button>
        </>}
        {detail.status === "resolved" && <button className="btn-secondary" disabled={busy} onClick={() => void action(async () => {
          await apiFetch("/support/requests/" + detail.id + "/reopen", { method: "POST" }); setNotice("Request reopened."); refresh();
        })}>Reopen request</button>}
      </div>}
    </section>
    <section><h2>In-app updates</h2><label className="flex items-center gap-2">
      <input type="checkbox" checked={notifications ?? false} disabled={notifications === null || busy} onChange={e => {
        const enabled = e.target.checked;
        void action(async () => { await apiFetch("/support/preferences", { method: "PUT", body: JSON.stringify({ notifications_enabled: enabled }) });
          setNotifications(enabled); setNotice("Preference saved."); });
      }} /> Receive in-app support updates
    </label><p>Email delivery is not used for support requests.</p></section>
    <section><h2>Help and feedback</h2><Link href="/help">Browse help articles</Link> ·
      <button className="support-link" onClick={() => setTopic("feedback")}> Submit product feedback</button></section>
  </PublicInfo>;
}
