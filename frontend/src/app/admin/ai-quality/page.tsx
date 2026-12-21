"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { ASK_API_BASE } from "@/lib/ask-api";
import { useAuth } from "@/lib/auth";

type Overview = { checked_at: string; days: number; statuses: Array<{
  status: string; count: number; mean_seconds: number | null; claims: number; cited: number;
  supported: number; evaluated: number;
}>; feedback: Record<string, number>; provider_attempts: number; provider_failures: number; reported_tokens: number;
  quality_passes: number; quality_failures: number; estimated_cost_usd: string | null; actual_cost_usd: null };

export default function AIQualityPage() {
  const { role, loading } = useAuth();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (role !== "admin") return;
    let active = true;
    void apiFetch<Overview>(ASK_API_BASE + "/quality/overview?days=" + days)
      .then(result => { if (active) setData(result); })
      .catch(() => { if (active) setError("Quality metrics are unavailable."); });
    return () => { active = false; };
  }, [role, days, attempt]);
  if (loading) return <p role="status">Checking access…</p>;
  if (role !== "admin") return <p role="alert">Administrator access required.</p>;
  const total = data?.statuses.reduce((sum, row) => sum + row.count, 0) || 0;
  const claims = data?.statuses.reduce((sum, row) => sum + row.claims, 0) || 0;
  const cited = data?.statuses.reduce((sum, row) => sum + row.cited, 0) || 0;
  const failed = data?.statuses.filter(row => row.status === "failed").reduce((sum, row) => sum + row.count, 0) || 0;
  return <main className="mx-auto max-w-4xl space-y-5 p-4 md:p-8">
    <Link href="/admin" className="btn-secondary">Back to administration</Link>
    <h1 className="text-2xl font-semibold text-ink">AI quality monitoring</h1>
    <p className="text-sm text-muted">Aggregate ASK activity. Evidence matching is heuristic and requires human review.</p>
    <label>Reporting window <select className="input-dark" value={days} onChange={event => {
      setData(null); setError(""); setDays(Number(event.target.value));
    }}>
      {[7, 30, 90].map(day => <option key={day} value={day}>{day} days</option>)}
    </select></label>
    {error && <div role="alert">{error} <button className="btn-secondary" onClick={() => {
      setError(""); setData(null); setAttempt(n => n + 1);
    }}>Retry</button></div>}
    {!data && !error && <p role="status">Loading metrics…</p>}
    {data && <>
      <p className="text-sm text-muted">Checked {new Date(data.checked_at).toLocaleString()}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="panel p-4">Research jobs <strong className="block text-xl">{total}</strong></div>
        <div className="panel p-4">Failed jobs <strong className="block text-xl">{total ? Math.round(100 * failed / total) + "%" : "No data"}</strong></div>
        <div className="panel p-4">Citation coverage <strong className="block text-xl">{claims ? Math.round(100 * cited / claims) + "%" : "No data"}</strong></div>
      </div>
      <section className="panel space-y-2 p-4"><h2 className="font-semibold">Job status and latency</h2>
        {data.statuses.length ? data.statuses.map(row => <p key={row.status}>{row.status} · {row.count} jobs ·
          {" "}{row.mean_seconds == null ? "Timing unavailable" : row.mean_seconds.toFixed(1) + " s mean"} ·
          {" "}{row.evaluated} evaluated</p>) : <p>No jobs in this window.</p>}
      </section>
      <section className="panel space-y-2 p-4"><h2 className="font-semibold">Model provider activity</h2>
        <p>{data.provider_attempts ? Math.round(100 * data.provider_failures / data.provider_attempts) + "% failed" : "No recorded model attempts"}
          {" · "}{data.provider_attempts} attempts · {data.reported_tokens} reported tokens</p>
        <p className="text-sm text-muted">Counts cover recorded model calls in completed runs. Provider outages before a call and unreported token usage are excluded.</p>
        <p>Recorded estimated cost · {data.estimated_cost_usd == null ? "Unavailable" : "USD " + data.estimated_cost_usd}</p>
        <p className="text-sm text-muted">Actual billed cost is unavailable.</p>
      </section>
      <section className="panel space-y-2 p-4"><h2 className="font-semibold">Evidence screening</h2>
        <p>{data.quality_passes} passed · {data.quality_failures} require review</p>
        <p className="text-sm text-muted">Screening results require human review for factual accuracy.</p>
      </section>
      <section className="panel space-y-2 p-4"><h2 className="font-semibold">Answer feedback</h2>
        {Object.keys(data.feedback).length ? Object.entries(data.feedback).map(([key, value]) =>
          <p key={key}>{key.replaceAll("_", " ")} · {value}</p>) : <p>No feedback recorded.</p>}
      </section>
    </>}
  </main>;
}
