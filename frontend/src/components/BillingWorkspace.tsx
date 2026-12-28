"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { SeatWorkspace } from "@/components/SeatWorkspace";
import { useAuth } from "@/lib/auth";
import { money, storage, type Currency, type Interval, type Invoice, type Plan, type PlanId, type Subscription } from "@/lib/billing";

export function BillingWorkspace() {
  const { role } = useAuth();
  const [sub, setSub] = useState<Subscription | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [interval, setInterval] = useState<Interval>("monthly");
  const [currency, setCurrency] = useState<Currency>("INR");
  const [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false), [refund, setRefund] = useState(""), [reason, setReason] = useState("");
  const keys = useRef<Record<string, string>>({});
  const load = useCallback(async () => {
    const [s, p] = await Promise.all([apiFetch<Subscription>("/billing/subscription"), apiFetch<{ plans: Plan[] }>("/billing/plans", { auth: false })]);
    setSub(s); setPlans(p.plans); setInterval(s.interval); setCurrency(s.currency);
    setInvoices(s.can_view ? await apiFetch<Invoice[]>("/billing/invoices") : []);
  }, []);
  useEffect(() => { let active = true; void Promise.resolve().then(() => { if (active) return load(); })
    .catch(e => { if (active) setError(e instanceof Error ? e.message : "Billing is unavailable."); });
    return () => { active = false; }; }, [load]);
  async function action(path: string, payload: object, confirmation: string) {
    if (busy || !window.confirm(confirmation)) return;
    const identity = path + JSON.stringify(payload);
    const key = keys.current[identity] || crypto.randomUUID();
    keys.current[identity] = key;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiFetch(path, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify(payload) });
      delete keys.current[identity];
      setNotice("Billing change saved locally.");
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Billing action failed."); }
    finally { setBusy(false); }
  }
  async function download(invoice: Invoice) {
    try {
      const blob = await apiFetch<Blob>(`/billing/invoices/${invoice.id}/download`, { responseType: "blob" });
      const url = URL.createObjectURL(blob), a = document.createElement("a");
      a.href = url; a.download = invoice.number + ".json"; a.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e instanceof Error ? e.message : "Download failed."); }
  }
  const planName = (id: PlanId) => plans.find(p => p.id === id)?.name || id;
  return <div className="account-page billing-page">
    <header className="account-heading"><div><p className="account-eyebrow">Organization settings</p><h1>Billing and usage</h1>
      <p>Review your organization plan, usage and billing records.</p></div></header>
    {error && <p role="alert">{error} <button className="btn-secondary" onClick={() => { setError(""); void load().catch(e => setError(String(e))); }}>Reload</button></p>}
    {notice && <p role="status" className="account-notice">{notice}</p>}
    {!sub ? <p role="status">Loading billing details…</p> : <>
      <section className="account-card"><h2>{planName(sub.plan)}</h2>
        <p>Status · {sub.status.replaceAll("_", " ")} {sub.legacy ? "· Existing allowance" : ""}</p>
        <p>{sub.cancel_at_end ? "Access ends" : "Period ends"} · {new Date(sub.period_end).toLocaleDateString()}</p>
        <p>{sub.simulation ? "Development simulation. No payment will be collected." : "Live billing is disabled."}</p>
        {Boolean(sub.local_research_test_allowance) && <p role="status">Local preview research allowance is enabled for testing. Plan limits still apply outside this local preview.</p>}
        {sub.can_manage && sub.simulation && sub.plan !== "free" && !sub.cancel_at_end &&
          <button className="btn-secondary" disabled={busy} onClick={() => void action("/billing/subscription/cancel", {}, "Cancel renewal at the end of this period?")}>Cancel renewal</button>}
      </section>
      <section className="account-card"><h2>Current usage</h2>
        {([["Research runs this month", sub.usage.research, sub.limits.research],
          ["Storage", sub.usage.storage, sub.limits.storage], ["Organization seats", sub.usage.seats, sub.limits.seats]] as const).map(([label, used, cap]) =>
          <div className="billing-meter" key={label}><p>{label} · {label === "Storage" ? storage(used) + " / " + storage(cap) : used + " / " + cap}</p>
            <progress aria-label={label} value={Math.min(used, cap)} max={cap || 1} />
            {used >= cap * 0.8 && <small>Approaching or at the plan allowance.</small>}</div>)}
        <p>{sub.usage.documents} documents processed this month.</p>
      </section>
      <section className="account-card"><h2>Plan options</h2>
        <p>Changes are simulated immediately. Downgrades require usage and seats to fit the new plan.</p>
        {sub.can_manage && sub.stripe_enabled && (
          <div className="billing-grid">
            {plans.filter(p => p.id === "pro_buyer" || p.id === "pro_supplier").map(p => (
              <div className="account-card" key={`stripe-${p.id}`}>
                <h3>{p.name}</h3>
                <p>{p.seats} seats · {p.research} runs · {storage(p.storage)}</p>
                <button
                  className="btn-primary"
                  disabled={busy}
                  onClick={async () => {
                    if (busy) return;
                    setBusy(true); setError("");
                    try {
                      const res = await apiFetch<{ checkout_url: string }>("/billing/checkout", {
                        method: "POST",
                        headers: { "Idempotency-Key": crypto.randomUUID() },
                        body: JSON.stringify({ plan: p.id, interval }),
                      });
                      window.location.assign(res.checkout_url);
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "Could not start checkout.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Subscribe with Stripe
                </button>
              </div>
            ))}
          </div>
        )}
        {sub.can_manage && sub.simulation ? <>
          <div className="billing-controls"><label>Period <select className="input-dark" value={interval} onChange={e => setInterval(e.target.value as Interval)}>
            <option value="monthly">Monthly</option><option value="annual">Annual</option></select></label>
            <label>Currency <select className="input-dark" value={currency} onChange={e => setCurrency(e.target.value as Currency)}><option>INR</option><option>USD</option></select></label></div>
          <div className="billing-grid">{plans.filter(p => p.id !== "enterprise").map(p => <div className="account-card" key={p.id}>
            <h3>{p.name}</h3><p>{p.prices ? money(p.prices[currency][interval], currency) : "Draft"} / {interval === "annual" ? "year" : "month"}</p>
            <p>{p.seats} seats · {p.research} runs · {storage(p.storage)}</p>
            <button className="btn-secondary" disabled={busy} onClick={() => void action("/billing/subscription/plan",
              { plan: p.id, interval, currency }, `Simulate switching to ${p.name}? No payment will be collected.`)}>Simulate selection</button>
            {sub.plan === "free" && p.id !== "free" && <button className="btn-secondary" disabled={busy} onClick={() =>
              void action("/billing/subscription/trial", { plan: p.id }, `Start a 14-day ${p.name} trial?`)}>Start trial</button>}
          </div>)}</div></> : <p>Plan changes require an authorized billing manager and enabled local simulation.</p>}
        <Link className="account-link" href="/contact?intent=enterprise">Contact sales about Enterprise</Link>
      </section>
      {sub.can_view && <section className="account-card"><h2>Invoice history</h2>
        {!invoices.length && <p>No invoices recorded.</p>}
        {invoices.map(i => <div className="billing-invoice" key={i.id}><p><strong>{i.number}</strong> · {i.status} · {money(i.amount_minor, i.currency)} · {new Date(i.created_at).toLocaleDateString()}</p>
          <p>{i.simulated ? "Simulated record" : "Invoice record"}</p>
          <button className="btn-secondary" onClick={() => void download(i)}>Download record</button>
          {sub.simulation && i.status === "paid" && <button className="btn-secondary" onClick={() => { setRefund(i.id); setReason(""); }}>Request refund review</button>}
          {refund === i.id && <form onSubmit={e => { e.preventDefault(); void action("/billing/refund-requests", { invoice_id: i.id, reason },
            "Submit a review request? No refund will be issued."); }}><label>Reason <textarea className="input-dark" value={reason} minLength={5} maxLength={500} required onChange={e => setReason(e.target.value)} /></label>
            <button className="btn-secondary" disabled={busy}>Submit for review</button></form>}
        </div>)}
      </section>}
      <SeatWorkspace canManage={sub.can_manage} simulation={sub.simulation} />
      {role === "admin" && <Link className="account-link" href="/admin/revenue">Open admin revenue dashboard</Link>}
    </>}
  </div>;
}
