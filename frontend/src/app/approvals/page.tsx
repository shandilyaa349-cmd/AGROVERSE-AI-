"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Proposal = {
  id: string; action_type: "outreach_draft" | "mcp_call" | "workspace_action"; status: string; content_hash: string;
  payload: Record<string, unknown>; requested_by: string; decided_by: string | null;
  created_at: string; decided_at: string | null;
};

export default function ApprovalsPage() {
  const { isAuthenticated, loading } = useAuth();
  const [items, setItems] = useState<Proposal[]>([]);
  const [filter, setFilter] = useState("pending");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loaded, setLoaded] = useState(false);
  const refresh = useCallback(async () => {
    try {
      await apiFetch("/agent-approvals/refresh-outreach", { method: "POST" });
      const rows = await apiFetch<Proposal[]>(`/agent-approvals${filter ? `?status=${filter}` : ""}`);
      setItems(rows); setLoaded(true); setError("");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not load approvals."); setLoaded(true); }
  }, [filter]);
  useEffect(() => {
    if (!isAuthenticated) return;
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timer);
  }, [isAuthenticated, refresh]);

  const decide = async (item: Proposal, decision: "approved" | "rejected") => {
    if (!window.confirm(`${decision === "approved" ? "Approve" : "Reject"} this exact proposal? No email will be sent.`)) return;
    setBusy(true); setError("");
    try {
      await apiFetch(`/agent-approvals/${item.id}/decision`, { method: "POST",
        body: JSON.stringify({ decision, content_hash: item.content_hash, confirmed: true }) });
      setNotice(`Proposal ${decision}. No action was executed.`); await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : "Decision failed."); }
    finally { setBusy(false); }
  };

  const execute = async (item: Proposal) => {
    const p = item.payload;
    if (typeof p.instance_id !== "string" || typeof p.tool_name !== "string" || !p.arguments) return;
    if (!window.confirm("Run this approved MCP search once?")) return;
    setBusy(true); setError("");
    try {
      const result = await apiFetch<unknown>(`/integrations/${p.instance_id}/mcp/invoke`, { method: "POST",
        body: JSON.stringify({ tool_name: p.tool_name, arguments: p.arguments, approval_confirmed: true,
          approval_request_id: item.id }) });
      setNotice(`MCP call completed. Result: ${JSON.stringify(result)}`); await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : "Tool execution failed. Review again before retrying."); }
    finally { setBusy(false); }
  };

  if (loading) return <p className="p-6" role="status">Loading account…</p>;
  if (!isAuthenticated) return <p className="p-6"><Link className="text-brand underline" href="/auth/login?next=/approvals">Sign in to review approvals</Link></p>;
  return <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-8">
    <header><p className="text-sm font-semibold text-brand">Workspace</p><h1 className="text-3xl font-semibold text-ink">Approval center</h1>
      <p className="mt-2 text-muted">Review the exact proposed action and affected records. Decisions never send messages.</p></header>
    <div className="flex flex-wrap items-center gap-3"><label className="text-sm text-ink">Status {" "}
      <select className="input" value={filter} onChange={e => { setLoaded(false); setFilter(e.target.value); }}>
        <option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
        <option value="consumed">Executed</option><option value="">All history</option>
      </select></label><button className="btn-secondary" disabled={busy} onClick={() => void refresh()}>Refresh</button></div>
    {error && <p role="alert" className="text-danger">{error}</p>}{notice && <p role="status" className="break-words text-brand">{notice}</p>}
    {!loaded && <p role="status">Loading proposals…</p>}
    {loaded && !items.length && !error && <p className="panel p-5 text-muted">No proposals in this view.</p>}
    {items.map(item => <article key={item.id} className="panel space-y-3 p-4 sm:p-5">
      <div className="flex flex-wrap justify-between gap-2"><h2 className="font-semibold text-ink">{item.action_type === "outreach_draft" ? "Outreach draft" : item.action_type === "workspace_action" ? "Workspace RFQ draft review" : "MCP tool call"}</h2>
        <span className="text-sm text-muted">{item.status} · {new Date(item.created_at).toLocaleString()}</span></div>
      <dl className="space-y-2 text-sm">{Object.entries(item.payload).map(([key, value]) =>
        <div key={key}><dt className="font-semibold text-muted">{key.replaceAll("_", " ")}</dt>
          <dd className="whitespace-pre-wrap break-words text-ink">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</dd></div>)}</dl>
      {item.decided_by && <p className="text-xs text-muted">Reviewed by {item.decided_by} · {item.decided_at && new Date(item.decided_at).toLocaleString()}</p>}
      {item.status === "pending" && <div className="flex gap-2"><button disabled={busy} className="btn-primary" onClick={() => void decide(item, "approved")}>Approve</button>
        <button disabled={busy} className="btn-secondary" onClick={() => void decide(item, "rejected")}>Reject</button></div>}
      {item.status === "approved" && item.action_type === "mcp_call" && <button disabled={busy} className="btn-primary" onClick={() => void execute(item)}>Run approved search</button>}
    </article>)}
  </div>;
}
