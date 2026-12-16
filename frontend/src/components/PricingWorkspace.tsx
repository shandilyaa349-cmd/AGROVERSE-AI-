"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { money, storage, type Currency, type Interval, type Plan } from "@/lib/billing";

const descriptions: Record<string, string> = {
  free: "Explore the marketplace and start researching.",
  pro_buyer: "Expand research and compare sourcing opportunities.",
  pro_supplier: "Research buyer opportunities and manage quotations.",
  enterprise: "Discuss organization-wide allowances and support.",
};

export function PricingWorkspace() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [preview, setPreview] = useState(false);
  const [interval, setInterval] = useState<Interval>("monthly");
  const [currency, setCurrency] = useState<Currency>("INR");
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    void apiFetch<{ plans: Plan[]; preview: boolean }>("/billing/plans", { auth: false }).then(data => {
      if (active) { setPlans(data.plans); setPreview(data.preview); }
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Plans are unavailable."); });
    return () => { active = false; };
  }, [attempt]);
  return <article className="marketing-page billing-page">
    <header className="marketing-section-heading"><p className="marketing-kicker">Organization plans</p>
      <h1>Plans for agricultural sourcing</h1>
      <p>{preview ? "Development preview · All prices and allowances are drafts. No real payments are collected."
        : "Plan details are under review. Pricing is unpublished and live billing is unavailable."}</p></header>
    {preview && <div className="billing-controls">
      <label>Billing period <select className="input-dark" value={interval} onChange={e => setInterval(e.target.value as Interval)}>
        <option value="monthly">Monthly</option><option value="annual">Annual</option></select></label>
      <label>Currency <select className="input-dark" value={currency} onChange={e => setCurrency(e.target.value as Currency)}>
        <option>INR</option><option>USD</option></select></label></div>}
    {error ? <p role="alert">{error} <button className="btn-secondary" onClick={() => { setError(""); setAttempt(n => n + 1); }}>Retry</button></p>
      : !plans.length ? <p role="status">Loading plans…</p> : <>
      <div className="billing-grid">{plans.map(p => <section className="account-card" key={p.id}>
        <h2>{p.name}</h2><p>{descriptions[p.id]}</p>
        {preview && p.prices && <p className="billing-price">{money(p.prices[currency][interval], currency)} <small>/ {interval === "annual" ? "year" : "month"}</small></p>}
        <p>{p.seats} seats · {p.research} research runs/month</p><p>{storage(p.storage)} storage · {p.support}</p>
        <Link className="btn-secondary" href={p.id === "enterprise" ? "/contact?intent=enterprise" : "/settings/billing"}>
          {p.id === "enterprise" ? "Contact sales about Enterprise" : "Manage plan"}</Link>
      </section>)}</div>
      <section className="account-card"><h2>Compare features</h2><div className="billing-table-wrap"><table>
        <thead><tr><th>Feature</th>{plans.map(p => <th key={p.id}>{p.name}</th>)}</tr></thead>
        <tbody>{[["Marketplace", "marketplace"], ["Trade intelligence", "trade_intelligence"], ["CSV exports", "csv_export"], ["XLSX dataset exports", "xlsx_export"]].map(([name, feature]) =>
          <tr key={feature}><th scope="row">{name}</th>{plans.map(p => <td key={p.id}>{p.features.includes(feature) ? "Included" : "—"}</td>)}</tr>)}</tbody>
      </table></div></section>
    </>}
    <section className="account-card"><h2>Frequently asked questions</h2>
      <details><summary>How is research counted?</summary><p>Each accepted ASK job uses one monthly run. Retrying the same job does not use another run.</p></details>
      <details><summary>When does a cancellation take effect?</summary><p>Access continues until the displayed period end. Existing records remain available within permissions.</p></details>
      <details><summary>Can I pay now?</summary><p>Live payments are disabled. Development simulations never charge a payment method.</p></details>
    </section>
  </article>;
}
