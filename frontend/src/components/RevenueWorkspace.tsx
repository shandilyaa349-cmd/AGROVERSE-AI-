"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BillingAdminControls } from "@/components/BillingAdminControls";

type Revenue = { as_of: string; active_subscriptions: number; paid_by_plan: Record<string, number>;
  simulation: boolean; trial_to_paid_percent: number | null; gross_margin_estimate: number | null;
  simulated_mrr_minor: Record<string, number>; simulated_arr_minor: Record<string, number>;
  actual_receipts_minor: Record<string, number>; trial_count: number; converted_currently: number;
  cancellation_requests: number; provider_cost_usd: Record<string, string>; limitations: string };

export function RevenueWorkspace() {
  const { role } = useAuth();
  const [data, setData] = useState<Revenue | null>(null), [error, setError] = useState(""), [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (role !== "admin") return;
    let active = true;
    void apiFetch<Revenue>("/billing/admin/revenue").then(r => { if (active) setData(r); })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : "Revenue is unavailable."); });
    return () => { active = false; };
  }, [role, attempt]);
  return <div className="account-page billing-page"><header className="account-heading"><h1>Revenue dashboard</h1></header>
    {role !== "admin" ? <p>Administrator access required.</p> : error ? <p role="alert">{error}
      <button className="btn-secondary" onClick={() => { setError(""); setAttempt(n => n + 1); }}>Retry</button></p> :
      !data ? <p role="status">Loading revenue records…</p> : <>
      <p>As of {new Date(data.as_of).toLocaleString()} · Simulation and actual receipts are reported separately.</p>
      <section className="account-card"><h2>Subscription activity</h2><p>Active subscriptions · {data.active_subscriptions}</p>
        <p>Trials started · {data.trial_count} · Currently converted · {data.converted_currently}</p>
        <p>Trial-to-paid conversion · {data.trial_to_paid_percent === null ? "Unavailable" : `${data.trial_to_paid_percent}%`}</p>
        <p>Cancellation requests · {data.cancellation_requests}</p>
        {Object.entries(data.paid_by_plan).map(([plan, count]) => <p key={plan}>{plan.replaceAll("_", " ")} · {count}</p>)}</section>
      <section className="account-card"><h2>Simulated recurring revenue</h2>
        {Object.entries(data.simulated_mrr_minor).map(([currency, amount]) => <p key={currency}>
          {currency} MRR · {(amount / 100).toFixed(2)} · ARR · {(data.simulated_arr_minor[currency] / 100).toFixed(2)}</p>)}
        {!Object.keys(data.simulated_mrr_minor).length && <p>No simulated recurring revenue.</p>}
        <h3>Actual receipts</h3>{Object.entries(data.actual_receipts_minor).map(([currency, amount]) => <p key={currency}>{currency} · {(amount / 100).toFixed(2)}</p>)}
        {!Object.keys(data.actual_receipts_minor).length && <p>No actual paid invoices recorded.</p>}</section>
      <section className="account-card"><h2>Provider costs</h2><p>Recorded USD costs by estimated flag</p>
        {Object.entries(data.provider_cost_usd).map(([estimated, cost]) => <p key={estimated}>{estimated === "True" ? "Estimated" : "Reported"} · USD {cost}</p>)}
        <p>Estimated gross margin · {data.gross_margin_estimate === null ? "Unavailable" : `${data.gross_margin_estimate}%`}</p>
        <p>{data.limitations}</p></section>
      {data.simulation && <BillingAdminControls />}
    </>}
  </div>;
}
