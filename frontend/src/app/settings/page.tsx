"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AccountGate } from "@/components/AccountGate";
import { OrganizationFields } from "@/components/AccountFields";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { accountApi, countryCode, type OnboardingDraft, type OrganizationWorkspace } from "@/lib/account-workspace";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ThemePicker } from "@/components/ThemeProvider";
import { RegionalSettings } from "@/components/LocaleProvider";
import { OrganizationAddress } from "@/components/OrganizationAddress";
import { RegionalConverters } from "@/components/RegionalConverters";

type Memory = { id: string; namespace: string; memory_key: string; content: string; updated_at: string };
type OrgForm = Pick<OnboardingDraft, "business_name" | "country" | "commodities" | "markets">;

function SettingsContent() {
  const { user, hydrateMe, logout } = useAuth();
  const [profile, setProfile] = useState<OrganizationWorkspace | null>(null);
  const [form, setForm] = useState<OrgForm | null>(null);
  const [name, setName] = useState(user?.full_name ?? "");
  const [memories, setMemories] = useState<Memory[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [memoryError, setMemoryError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    void accountApi.organization().then(data => {
      if (!active) return;
      setProfile(data); setForm({ business_name: data.business_name, country: countryCode(data.country),
        commodities: data.commodities, markets: data.markets });
    }).catch(e => { if (active) setError(e); });
    void apiFetch<Memory[]>("/agent-memory").then(data => { if (active) setMemories(data); })
      .catch(e => { if (active) setMemoryError(e); });
    return () => { active = false; };
  }, [attempt]);
  async function saveProfile() {
    if (busy || name.trim().length < 2 || !window.confirm("Save this change to your account name?")) return;
    setBusy(true); setError(null); setNotice("");
    try { await accountApi.editProfile(name.trim()); await hydrateMe(); setNotice("Account profile saved."); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function saveOrg() {
    if (!form || busy || !window.confirm("Save organization changes? Changing the legal name or country may reset verification.")) return;
    setBusy(true); setError(null); setNotice("");
    try { const updated = await accountApi.editOrganization(form); setProfile(updated); await hydrateMe(); setNotice("Organization profile saved."); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function removeMemory(id: string) {
    if (busy || !window.confirm("Delete this saved AI memory?")) return;
    setBusy(true); setMemoryError(null);
    try { await apiFetch(`/agent-memory/${id}`, { method: "DELETE" }); setMemories(items => items?.filter(m => m.id !== id) ?? []); }
    catch (e) { setMemoryError(e); } finally { setBusy(false); }
  }
  return <div className="account-page"><header className="account-heading"><div><p className="account-eyebrow">Workspace</p>
    <h1>Account settings</h1><p>Manage your profile, organization and privacy controls.</p></div></header>
    <section className="account-card"><h2>AI providers</h2><p>Configure workspace models and secure credentials.</p>
      <Link className="account-link" href="/settings/ai-providers">Manage AI providers</Link>
      <Link className="account-link" href="/settings/ai-routing">Routing settings</Link>
      <Link className="account-link" href="/settings/ai-provider-health">AI Provider Health</Link>
      <Link className="account-link" href="/settings/ai-costs">Cost controls</Link>
      <Link className="account-link" href="/model-arena">Model Arena</Link></section>
    <nav className="account-anchors" aria-label="Settings sections">{["Profile", "Organization", "Appearance", "Notifications", "Privacy", "Security", "AI memory"].map(label =>
      <a key={label} href={`#${label.toLowerCase().replace(" ", "-")}`}>{label}</a>)}</nav>
    <section className="account-card"><h2>Billing and usage</h2><p>Review organization allowances, plan options and invoices.</p>
      <Link className="account-link" href="/settings/billing">Open billing settings</Link></section>
    <section className="account-card"><h2>Enterprise workspace</h2><p>Manage your team, shared resources and workspace approvals.</p>
      <Link className="account-link" href="/workspace">Open workspace</Link></section>
    {error ? <ErrorBanner error={error} onRetry={!profile ? () => { setError(null); setAttempt(n => n + 1); } : undefined} /> : null}
    {notice && <p className="account-notice" role="status">{notice}</p>}
    <section id="profile" className="account-card account-setup"><h2>Personal profile</h2>
      <label>Full name<input className="input-dark" value={name} maxLength={180} onChange={e => setName(e.target.value)} /></label>
      <p>Account email · {user?.email}</p><button className="btn-primary" disabled={busy || name.trim().length < 2} onClick={() => void saveProfile()}>Save profile</button></section>
    <section id="organization" className="account-card account-setup"><h2>Organization</h2>
      {!profile || !form ? <LoadingSkeleton rows={2} /> : <>
        <p>Verification status · {profile.verification_status}</p>
        <div><strong>Evidence to review</strong><p>Requirements depend on the business and shipment. Confirm applicable documents with the relevant authority.</p>
          <ul className="account-completion">{profile.verification_documents?.map(doc => <li key={doc.type}>
            {doc.label} · {doc.status.replaceAll("_", " ")}</li>)}</ul></div>
        <p>Profile completion · {Object.values(profile.completion_fields).filter(Boolean).length} of {Object.keys(profile.completion_fields).length} fields</p>
        <ul className="account-completion">{Object.entries(profile.completion_fields).map(([key, filled]) => <li key={key}>{filled ? "✓" : "○"} {key}</li>)}</ul>
        {profile.can_edit ? <><label>Business legal name<input className="input-dark" value={form.business_name} maxLength={200}
          onChange={e => setForm({ ...form, business_name: e.target.value })} /></label>
          <OrganizationFields {...form} onCountry={country => setForm({ ...form, country })}
            onCommodities={commodities => setForm({ ...form, commodities })} onMarkets={markets => setForm({ ...form, markets })} />
          <button className="btn-primary" disabled={busy || form.business_name.trim().length < 2 || !form.country} onClick={() => void saveOrg()}>Save organization</button></> :
          <p>Only an organization owner or administrator can edit these details.</p>}
        <Link className="account-link" href="/verification">Review verification documents and requirements</Link>
        {profile.can_edit && <Link className="account-link" href="/dashboard?workspace=manage">Manage additional company details</Link>}
      </>}
    </section>
    <RegionalSettings />
    <OrganizationAddress />
    <RegionalConverters />
    <section id="appearance" className="account-card account-setup"><h2>Appearance</h2>
      <p>Choose a theme for this device. System follows your device settings.</p>
      <ThemePicker /></section>
    <section id="notifications" className="account-card"><h2>Notifications</h2><p>Review your in-app trade notifications and mark them as read. Device push notifications are not enabled.</p>
      <Link className="account-link" href="/notifications">Open notification inbox</Link></section>
    <section id="privacy" className="account-card"><h2>Privacy</h2><p>Review consent, export your data or submit a privacy request.</p>
      <Link className="account-link" href="/privacy">Open privacy controls</Link></section>
    <section id="security" className="account-card"><h2>Security</h2><p>Use account recovery to reset your password. Signing out ends this local session.</p>
      <div className="account-actions"><Link className="btn-secondary" href="/auth/recovery">Password recovery</Link>
        <button className="btn-secondary" onClick={() => { if (window.confirm("Sign out of this session?")) void logout(); }}>Sign out</button></div></section>
    <section id="ai-memory" className="account-card"><h2>Saved AI memory</h2>
      {memoryError ? <ErrorBanner error={memoryError} onRetry={() => { setMemoryError(null); setAttempt(n => n + 1); }} /> :
        memories === null ? <LoadingSkeleton rows={1} /> : memories.length ? <ul>{memories.map(m => <li key={m.id}>
          <strong>{m.memory_key}</strong><p>{m.content}</p><button className="account-link" disabled={busy} onClick={() => void removeMemory(m.id)}>Delete memory</button>
        </li>)}</ul> : <p>No saved AI memories for this account.</p>}
    </section>
  </div>;
}

export default function SettingsPage() { return <AccountGate returnTo="/settings"><SettingsContent /></AccountGate>; }
