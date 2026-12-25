"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ApiClientError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Proposal = {
  id: string;
  action_type: "outreach_draft" | "mcp_call" | "workspace_action";
  status: string;
  content_hash: string;
  payload: Record<string, unknown>;
  preview_incomplete?: boolean;
  expires_at?: string | null;
  expired?: boolean;
  requested_by: string;
  decided_by: string | null;
  created_at: string;
  decided_at: string | null;
  consumed_at?: string | null;
};

function currentTime() {
  return Date.now();
}

function formatDate(value?: string | null) {
  if (!value) return "Unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unavailable" : date.toLocaleString();
}

function isExpired(item: Proposal, now: number) {
  if (item.expired === true) return true;
  if (!item.expires_at) return false;
  const expiry = Date.parse(item.expires_at);
  return Number.isFinite(expiry) && expiry <= now;
}

function canUse(item: Proposal, now: number) {
  return Boolean(item.expires_at && Number.isFinite(Date.parse(item.expires_at)))
    && !isExpired(item, now);
}

function isSearchPayload(payload: Record<string, unknown>) {
  return typeof payload.instance_id === "string" && Boolean(payload.instance_id)
    && typeof payload.tool_name === "string" && Boolean(payload.tool_name)
    && typeof payload.arguments === "object" && payload.arguments !== null && !Array.isArray(payload.arguments);
}

function errorMessage(err: unknown, fallback: string) {
  if (err instanceof ApiClientError && err.status === 409) {
    return `${err.message} Refresh and review the current proposal before trying again.`;
  }
  return err instanceof Error ? err.message : fallback;
}

function PreviewValue({ value }: { value: unknown }) {
  if (typeof value === "object" && value !== null) {
    return <pre className="whitespace-pre-wrap break-words text-ink">{JSON.stringify(value, null, 2)}</pre>;
  }
  return <span className="whitespace-pre-wrap break-words text-ink">{value === null ? "—" : String(value)}</span>;
}

export default function ApprovalsPage() {
  const { isAuthenticated, loading } = useAuth();
  const [items, setItems] = useState<Proposal[]>([]);
  const [filter, setFilter] = useState("pending");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const requestVersion = useRef(0);
  const mutationLock = useRef(false);
  const invalidateRequests = useCallback(() => { requestVersion.current++; }, []);

  const refresh = useCallback(async (importOutreach = true) => {
    const version = ++requestVersion.current;
    let importError = "";
    if (importOutreach) {
      try {
        await apiFetch("/agent-approvals/refresh-outreach", { method: "POST" });
      } catch (err) {
        // Users who can review tools may lack outreach import permission.
        if (!(err instanceof ApiClientError && err.status === 403)) {
          importError = errorMessage(err, "Could not refresh outreach drafts.");
        }
      }
    }
    try {
      const rows = await apiFetch<Proposal[]>(`/agent-approvals${filter ? `?status=${filter}` : ""}`);
      if (version !== requestVersion.current) return;
      setItems(rows);
      setLoadError(importError);
    } catch (err) {
      if (version !== requestVersion.current) return;
      setItems([]);
      setLoadError(errorMessage(err, "Could not load approvals."));
    } finally {
      if (version === requestVersion.current) {
        setLoaded(true);
        setNow(Date.now());
      }
    }
  }, [filter]);

  useEffect(() => {
    if (!isAuthenticated) return;
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => {
      window.clearTimeout(timer);
      invalidateRequests();
    };
  }, [isAuthenticated, refresh, invalidateRequests]);

  useEffect(() => {
    const nextExpiry = items
      .filter(item => !item.expired && item.expires_at)
      .map(item => Date.parse(item.expires_at!))
      .filter(expiry => Number.isFinite(expiry) && expiry > now)
      .sort((a, b) => a - b)[0];
    if (nextExpiry === undefined) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(0, nextExpiry - Date.now()) + 1);
    return () => window.clearTimeout(timer);
  }, [items, now]);

  const decide = async (item: Proposal, decision: "approved" | "rejected") => {
    if (mutationLock.current || !canUse(item, currentTime()) || (decision === "approved" && item.preview_incomplete)) return;
    if (!window.confirm(`${decision === "approved" ? "Approve" : "Reject"} this proposal? No email will be sent.`)) return;
    if (!canUse(item, currentTime())) { setNow(currentTime()); return; }
    mutationLock.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiFetch(`/agent-approvals/${item.id}/decision`, { method: "POST",
        body: JSON.stringify({ decision, content_hash: item.content_hash, confirmed: true }) });
      setNotice(`Proposal ${decision}. No action was executed.`);
      await refresh(false);
    } catch (err) {
      setError(errorMessage(err, "Decision failed."));
      if (err instanceof ApiClientError && err.status === 409) await refresh(false);
    } finally { mutationLock.current = false; setBusy(false); }
  };

  const execute = async (item: Proposal) => {
    const p = item.payload;
    if (mutationLock.current || !canUse(item, currentTime()) || item.preview_incomplete || !isSearchPayload(p)) return;
    if (!window.confirm("Run this approved MCP search once?")) return;
    if (!canUse(item, currentTime())) { setNow(currentTime()); return; }
    mutationLock.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await apiFetch<unknown>(`/integrations/${encodeURIComponent(String(p.instance_id))}/mcp/invoke`, { method: "POST",
        body: JSON.stringify({ tool_name: p.tool_name, arguments: p.arguments, approval_confirmed: true,
          approval_request_id: item.id }) });
      setNotice(`MCP call completed. Result: ${JSON.stringify(result)}`);
      await refresh(false);
    } catch (err) {
      setError(`${errorMessage(err, "Tool execution failed.")} Check the approval status before retrying.`);
      await refresh(false);
    } finally { mutationLock.current = false; setBusy(false); }
  };

  if (loading) return <p className="p-6" role="status">Loading account…</p>;
  if (!isAuthenticated) return <p className="p-6"><Link className="text-brand underline" href="/auth/login?next=/approvals">Sign in to review approvals</Link></p>;
  return <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-8">
    <header>
      <p className="text-sm font-semibold text-brand">Workspace</p>
      <h1 className="text-3xl font-semibold text-ink">Approval center</h1>
      <p className="mt-2 text-muted">Review the proposed action and affected records. Decisions never send messages.</p>
    </header>
    <div className="flex flex-wrap items-center gap-3">
      <label className="text-sm text-ink">Status{" "}
        <select className="input" disabled={busy} value={filter} onChange={e => {
          setItems([]); setLoaded(false); setLoadError(""); setError(""); setNotice(""); setFilter(e.target.value);
        }}>
          <option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
          <option value="consumed">Executed</option><option value="superseded">Superseded</option><option value="">All history</option>
        </select>
      </label>
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => {
        setError(""); setNotice(""); setLoaded(false); void refresh();
      }}>Refresh</button>
    </div>
    {loadError && <p role="alert" className="text-danger">{loadError}</p>}
    {error && <p role="alert" className="text-danger">{error}</p>}
    {notice && <p role="status" className="break-words text-brand">{notice}</p>}
    {!loaded && <p role="status">Loading proposals…</p>}
    {loaded && !items.length && !loadError && <p className="panel p-5 text-muted">No proposals in this view.</p>}
    {items.map(item => {
      const expired = isExpired(item, now);
      const usable = canUse(item, now);
      return <article key={item.id} className="panel space-y-3 p-4 sm:p-5">
        <div className="flex flex-wrap justify-between gap-2">
          <h2 className="font-semibold text-ink">{item.action_type === "outreach_draft" ? "Outreach draft" : item.action_type === "workspace_action" ? "Workspace RFQ draft review" : "MCP tool call"}</h2>
          <span className="text-sm text-muted">{item.status} · {formatDate(item.created_at)}</span>
        </div>
        <p className="text-sm text-muted">
          {expired ? "Expired" : "Expires"} · {formatDate(item.expires_at)}
        </p>
        {!expired && !usable && <p className="text-sm text-danger">Expiry could not be verified. Refresh before reviewing.</p>}
        {item.preview_incomplete && <p className="text-sm text-danger">The server omitted some fields. This proposal cannot be approved or run from this preview.</p>}
        <section aria-label="Proposal payload">
          <h3 className="mb-2 text-sm font-semibold text-ink">Review payload</h3>
          {Object.keys(item.payload).length === 0
            ? <p className="text-sm text-muted">No preview fields available.</p>
            : <dl className="space-y-2 text-sm">{Object.entries(item.payload).map(([key, value]) =>
              <div key={key}><dt className="font-semibold text-muted">{key.replaceAll("_", " ")}</dt>
                <dd><PreviewValue value={value} /></dd></div>)}</dl>}
        </section>
        {item.requested_by && <p className="break-words text-xs text-muted">Requested by {item.requested_by}</p>}
        {item.decided_by && <p className="break-words text-xs text-muted">Reviewed by {item.decided_by} · {formatDate(item.decided_at)}</p>}
        {item.consumed_at && <p className="text-xs text-muted">Executed · {formatDate(item.consumed_at)}</p>}
        {item.status === "pending" && usable && <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy || Boolean(item.preview_incomplete)} className="btn-primary" onClick={() => void decide(item, "approved")}>Approve</button>
          <button type="button" disabled={busy} className="btn-secondary" onClick={() => void decide(item, "rejected")}>Reject</button>
        </div>}
        {item.status === "approved" && item.action_type === "mcp_call" && usable && !item.preview_incomplete && isSearchPayload(item.payload)
          && <button type="button" disabled={busy} className="btn-primary" onClick={() => void execute(item)}>Run approved search</button>}
      </article>;
    })}
  </div>;
}
