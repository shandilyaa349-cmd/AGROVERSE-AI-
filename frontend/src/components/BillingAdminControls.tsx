"use client";

import { useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

export function BillingAdminControls() {
  const [org, setOrg] = useState(""), [reference, setReference] = useState("");
  const [seats, setSeats] = useState("10"), [research, setResearch] = useState("500"), [storage, setStorage] = useState("10737418240");
  const [starts, setStarts] = useState(""), [ends, setEnds] = useState("");
  const [currency, setCurrency] = useState("INR"), [amount, setAmount] = useState(""), [description, setDescription] = useState("");
  const [refund, setRefund] = useState(""), [decision, setDecision] = useState("approved_for_review"), [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false), [message, setMessage] = useState("");
  const [requests, setRequests] = useState<{ id: string; organization_id: string; reason: string; reviewed: boolean }[]>([]);
  const keys = useRef<Record<string, string>>({});
  async function submit(path: string, body: object) {
    if (busy || !window.confirm("Save this simulated administrative action?")) return;
    const identity = path + JSON.stringify(body), key = keys.current[identity] || crypto.randomUUID();
    keys.current[identity] = key;
    setBusy(true); setMessage("");
    try {
      const result = await apiFetch<Record<string, unknown>>("/billing/admin/organizations/" + org + path,
        { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify(body) });
      delete keys.current[identity]; setMessage("Saved · " + JSON.stringify(result));
    } catch (e) { setMessage(e instanceof Error ? e.message : "Action failed."); }
    finally { setBusy(false); }
  }
  return <section className="account-card billing-page"><h2>Enterprise and review controls</h2>
    <p>Development simulations only. These actions do not collect or refund money.</p>
    <label>Organization ID <input className="input-dark" value={org} onChange={e => setOrg(e.target.value)} /></label>
    <details><summary>Configure enterprise contract</summary><form className="billing-controls" onSubmit={e => { e.preventDefault();
      void submit("/contract", { reference, seats: Number(seats), research: Number(research), storage: Number(storage),
        starts: new Date(starts).toISOString(), ends: new Date(ends).toISOString() }); }}>
      <label>Contract reference <input className="input-dark" required value={reference} onChange={e => setReference(e.target.value)} /></label>
      {([["Seats", seats, setSeats], ["Monthly runs", research, setResearch], ["Storage bytes", storage, setStorage]] as const).map(([label, value, setter]) =>
        <label key={label}>{label}<input className="input-dark" type="number" min="1" required value={value} onChange={e => setter(e.target.value)} /></label>)}
      <label>Start <input className="input-dark" type="datetime-local" required value={starts} onChange={e => setStarts(e.target.value)} /></label>
      <label>End <input className="input-dark" type="datetime-local" required value={ends} onChange={e => setEnds(e.target.value)} /></label>
      <button className="btn-secondary" disabled={busy || !org}>Save contract</button></form></details>
    <details><summary>Draft manual invoice</summary><form className="billing-controls" onSubmit={e => { e.preventDefault();
      void submit("/manual-invoice", { currency, amount_minor: Math.round(Number(amount) * 100), description }); }}>
      <label>Currency <select className="input-dark" value={currency} onChange={e => setCurrency(e.target.value)}><option>INR</option><option>USD</option></select></label>
      <label>Amount <input className="input-dark" type="number" min="0.01" step="0.01" required value={amount} onChange={e => setAmount(e.target.value)} /></label>
      <label>Description <input className="input-dark" required value={description} onChange={e => setDescription(e.target.value)} /></label>
      <button className="btn-secondary" disabled={busy || !org}>Save draft</button></form></details>
    <details><summary>Review refund request</summary>
      <button className="btn-secondary" disabled={busy} onClick={() => { setBusy(true); void apiFetch<typeof requests>("/billing/admin/refund-requests")
        .then(setRequests).catch(e => setMessage(e instanceof Error ? e.message : "Queue unavailable.")).finally(() => setBusy(false)); }}>Load requests</button>
      {requests.filter(r => !r.reviewed).map(r => <p key={r.id}>{r.reason} <button className="btn-secondary" onClick={() => {
        setOrg(r.organization_id); setRefund(r.id);
      }}>Select request</button></p>)}
      <form className="billing-controls" onSubmit={e => { e.preventDefault();
      void submit("/refund-requests/" + refund + "/review", { decision, reason }); }}>
      <label>Request ID <input className="input-dark" required value={refund} onChange={e => setRefund(e.target.value)} /></label>
      <label>Decision <select className="input-dark" value={decision} onChange={e => setDecision(e.target.value)}>
        <option value="approved_for_review">Approve for review</option><option value="rejected">Reject</option></select></label>
      <label>Reason <input className="input-dark" required minLength={5} value={reason} onChange={e => setReason(e.target.value)} /></label>
      <button className="btn-secondary" disabled={busy || !org}>Record decision</button></form></details>
    {message && <p role="status">{message}</p>}
  </section>;
}
