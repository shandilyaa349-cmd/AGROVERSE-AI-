"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, setStoredTokens } from "@/lib/api";

type Seat = { membership_id: string; name: string; role: string; primary: boolean };
type Org = { id: string; name: string; role: string };
type Tokens = { access_token: string; refresh_token: string };

export function SeatWorkspace({ canManage, simulation }: { canManage: boolean; simulation: boolean }) {
  const [seats, setSeats] = useState<Seat[]>([]), [orgs, setOrgs] = useState<Org[]>([]);
  const [email, setEmail] = useState(""), [role, setRole] = useState<"buyer" | "supplier">("buyer");
  const [token, setToken] = useState(""), [invitation, setInvitation] = useState("");
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    const memberships = await apiFetch<Org[]>("/billing/organizations");
    setOrgs(memberships);
    if (canManage) setSeats(await apiFetch<Seat[]>("/billing/seats"));
  }, [canManage]);
  useEffect(() => { let active = true; void Promise.resolve().then(() => { if (active) return load(); })
    .catch(e => { if (active) setError(e instanceof Error ? e.message : "Seat information unavailable."); });
    return () => { active = false; }; }, [load]);
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Seat action failed."); }
    finally { setBusy(false); }
  }
  async function switchSession(result: Tokens) {
    setStoredTokens(result.access_token, result.refresh_token);
    window.location.replace("/settings/billing");
  }
  return <section className="account-card billing-invoice"><h2>Organization seats</h2>
    {error && <p role="alert">{error}</p>}
    {orgs.length > 1 && <div className="billing-controls"><strong>Switch organization</strong>{orgs.map(o =>
      <button className="btn-secondary" key={o.id} disabled={busy} onClick={() => void run(async () =>
        switchSession(await apiFetch<Tokens>("/billing/organizations/" + o.id + "/switch", { method: "POST" })))}>{o.name} · {o.role}</button>)}</div>}
    {canManage && seats.map(s => <p key={s.membership_id}>{s.name} · {s.role} {s.primary ? "· Primary" : simulation &&
      <button className="btn-secondary" disabled={busy} onClick={() => { if (window.confirm("Remove this organization seat?")) void run(async () => {
        await apiFetch("/billing/seats/" + s.membership_id, { method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() } }); await load();
      }); }}>Remove</button>}</p>)}
    {simulation && canManage && <form className="billing-controls" onSubmit={e => { e.preventDefault(); void run(async () => {
      const result = await apiFetch<{ token: string }>("/billing/seats/invitations", { method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ email, role }) });
      setInvitation(result.token); setEmail("");
    }); }}><label>Invite email <input className="input-dark" type="email" required value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label>Role <select className="input-dark" value={role} onChange={e => setRole(e.target.value as "buyer" | "supplier")}>
        <option value="buyer">Buyer</option><option value="supplier">Supplier</option></select></label>
      <button className="btn-secondary" disabled={busy}>Create invitation</button></form>}
    {invitation && <p role="status">Copy this one-time token to the intended member through an approved channel. No message was sent.
      <input className="input-dark" readOnly value={invitation} aria-label="One-time invitation token" onFocus={e => e.target.select()} /></p>}
    {simulation && <form className="billing-controls" onSubmit={e => { e.preventDefault(); void run(async () => {
      await switchSession(await apiFetch<Tokens>("/billing/seats/accept", { method: "POST", body: JSON.stringify({ token }) }));
    }); }}><label>Invitation token <input className="input-dark" type="password" autoComplete="off" required value={token} onChange={e => setToken(e.target.value)} /></label>
      <button className="btn-secondary" disabled={busy}>Accept invitation</button></form>}
  </section>;
}
