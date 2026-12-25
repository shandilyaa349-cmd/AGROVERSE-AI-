"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AccountGate } from "@/components/AccountGate";
import { AIWorkspace } from "@/components/AIWorkspace";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";
import { apiFetch } from "@/lib/api";
import "./workspace.css";

type Step = { kind: string; status: string; error?: string; approval_id?: string };
type Run = { id: string; name: string; status: string; steps: Step[]; is_owner: boolean };
type Overview = { runs: Run[] };

const activeStatuses = ["queued", "running", "waiting"];
const label = (value: string) => value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
const statusLabel = (value: string) => value === "waiting" ? "Waiting for approval" : label(value);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "The request failed.";

function nextAction(run: Run) {
  switch (run.status) {
    case "queued": return "Waiting for the worker to start.";
    case "running": return "The worker is processing this task. Progress refreshes automatically.";
    case "waiting": return "An authorized reviewer must review the proposal in the approval center.";
    case "failed": return "Review the step errors before retrying.";
    case "cancelled": return "Retry if you still need the result.";
    case "completed": return "Review the results in Task history.";
    default: return "Refresh to check the latest task status.";
  }
}

function TaskContinuity() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [webConsent, setWebConsent] = useState(false);
  const selection = useAISelection();
  const requestVersion = useRef(0);
  const mounted = useRef(false);
  const newestId = useRef("");
  const pinned = useRef(false);
  const retryKey = useRef("");

  const refresh = useCallback(async () => {
    const version = ++requestVersion.current;
    try {
      const data = await apiFetch<Overview>("/ai-workspace/overview");
      if (!mounted.current || version !== requestVersion.current) return;
      setRuns(data.runs);
      const newest = data.runs[0]?.id || "";
      const previous = newestId.current;
      newestId.current = newest;
      const followNew = !pinned.current && previous && newest !== previous;
      setSelectedId(id => !id ? data.runs.find(run => activeStatuses.includes(run.status))?.id || newest
        : followNew ? newest : id);
      setError("");
    } catch (err) {
      if (mounted.current && version === requestVersion.current) setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const versionRef = requestVersion;
    const readLocation = () => {
      const id = new URLSearchParams(window.location.search).get("run") || "";
      pinned.current = Boolean(id);
      setSelectedId(id);
    };
    queueMicrotask(() => {
      if (!mounted.current) return;
      readLocation();
      void refresh();
    });
    const onVisible = () => { if (document.visibilityState === "visible") void refresh(); };
    const timer = window.setInterval(onVisible, 5000);
    window.addEventListener("popstate", readLocation);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      mounted.current = false;
      ++versionRef.current;
      window.clearInterval(timer);
      window.removeEventListener("popstate", readLocation);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh]);

  const current = runs?.find(run => run.id === selectedId)
    || (!selectedId ? runs?.find(run => activeStatuses.includes(run.status)) || runs?.[0] : undefined);

  function selectRun(id: string) {
    pinned.current = Boolean(id);
    retryKey.current = "";
    setSelectedId(id);
    setRetrying(false);
    setWebConsent(false);
    setActionError("");
    setNotice("");
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("run", id);
    else url.searchParams.delete("run");
    window.history.replaceState(window.history.state, "", url);
  }

  async function perform(op: "cancel" | "retry") {
    if (!current || busy) return;
    if (op === "cancel" && !window.confirm("Cancel this task?")) return;
    if (op === "retry" && !selection.ready) return;
    setBusy(true);
    setError("");
    setActionError("");
    setNotice("");
    ++requestVersion.current;
    try {
      if (op === "retry" && !retryKey.current) retryKey.current = crypto.randomUUID();
      const routing = selection.params.routing as {
        allow_fallback: boolean; destinations: { model: string; budget_usd: number }[];
      };
      const body = op === "retry" ? {
        model: selection.provider ? selection.provider.id + "|" + selection.selection.split("|").slice(1).join("|") : "",
        profile: selection.profile === "auto" && !routing.destinations.length ? "local_only" : selection.profile,
        cloud_consent: routing.destinations.length > 0,
        cloud_budget_usd: Number(selection.params.cloud_budget_usd || 0),
        allow_fallback: routing.allow_fallback, destinations: routing.destinations,
        web_consent: webConsent,
      } : undefined;
      const result = await apiFetch<Run>("/ai-workspace/runs/" + current.id + "/" + op, {
        method: "POST",
        ...(body ? { headers: { "Idempotency-Key": retryKey.current }, body: JSON.stringify(body) } : {}),
      });
      setRuns(old => [result, ...(old || []).filter(run => run.id !== result.id)]);
      if (op === "retry") { selectRun(result.id); setRetrying(false); }
      setNotice(op === "cancel" ? "Task cancelled." : "Retry queued.");
      await refresh();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally { setBusy(false); }
  }

  return <section className="aw-shell" aria-label="Task continuity" style={{ display: "block", minHeight: 0 }}>
    <div className="aw-main">
      <div className="aw-panel">
        <div className="aw-row">
          <h2>Task progress</h2>
          <button type="button" disabled={busy} onClick={() => void refresh()}>Refresh progress</button>
        </div>
        {error && <p className="aw-error" role="alert">{error} Refresh progress to verify the latest state.</p>}
        {actionError && <p className="aw-error" role="alert">{actionError} Refresh progress to verify the latest state before trying again.</p>}
        {notice && <p className="aw-notice" role="status">{notice}</p>}
        {!runs && !error && <p role="status">Loading task progress…</p>}
        {runs?.length === 0 && <p className="aw-muted">No tasks yet. Run an agent or workflow below to see progress here.</p>}
        {!!runs?.length && <label>Task
          <select value={current?.id || ""} onChange={e => selectRun(e.target.value)} disabled={busy}>
            {!current && <option value="">Select a task</option>}
            {runs.map(run => <option key={run.id} value={run.id}>{run.name} · {statusLabel(run.status)}</option>)}
          </select>
        </label>}
        {selectedId && runs && !current && <p role="status">This task is not in recent history. <button type="button" onClick={() => selectRun("")}>Show recent tasks</button></p>}
        {current && <>
          <p><span className="aw-tag">{statusLabel(current.status)}</span></p>
          <p><strong>Next action</strong> · {nextAction(current)}</p>
          <ol className="aw-steps" aria-label="Task steps">
            {current.steps.map((step, index) => <li key={index}>
              <strong>{label(step.kind)}</strong> · {statusLabel(step.status)}
              {step.error && <p className="aw-error" role="alert">{step.error}</p>}
              {step.approval_id && step.status === "waiting" && <p>
                <Link href="/approvals">Open approval center</Link> · Reference {step.approval_id}
              </p>}
            </li>)}
          </ol>
          <div className="aw-actions">
            {current.is_owner && activeStatuses.includes(current.status) &&
              <button type="button" disabled={busy} onClick={() => void perform("cancel")}>Cancel task</button>}
            {current.is_owner && ["failed", "cancelled"].includes(current.status) &&
              <button type="button" disabled={busy} aria-expanded={retrying} onClick={() => {
                setRetrying(!retrying); setWebConsent(false); setActionError("");
              }}>Retry task</button>}
          </div>
          {retrying && current.is_owner && ["failed", "cancelled"].includes(current.status) && <fieldset
            onChange={() => { retryKey.current = ""; }}>
            <legend>Retry settings</legend>
            <AIModelSelector state={selection} />
            <p className="aw-muted">Retry uses the original task inputs.</p>
            <label className="aw-check"><input type="checkbox" checked={webConsent}
              onChange={e => setWebConsent(e.target.checked)} /> Allow public web research using commodity, origin, destination and quantity.</label>
            <div className="aw-actions">
              <button type="button" disabled={busy || !selection.ready} onClick={() => void perform("retry")}>Confirm retry</button>
              <button type="button" disabled={busy} onClick={() => setRetrying(false)}>Close retry settings</button>
            </div>
          </fieldset>}
        </>}
      </div>
    </div>
  </section>;
}

export default function Page() {
  useEffect(() => { document.title = "AI Workspace | AGROVERSE AI"; }, []);
  return <AccountGate returnTo="/ai-workspace">
    <TaskContinuity />
    <AIWorkspace />
  </AccountGate>;
}
