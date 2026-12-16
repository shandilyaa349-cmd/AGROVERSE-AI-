"use client";
import { trackEvent } from "@/lib/analytics";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AccountGate } from "@/components/AccountGate";
import { OrganizationFields } from "@/components/AccountFields";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { accountApi, countryCode, type OnboardingDraft, type OrganizationWorkspace } from "@/lib/account-workspace";
import { useAuth } from "@/lib/auth";
import { COMMON_COUNTRIES, getCountryName } from "@/lib/constants";

const STEPS = ["Marketplace role", "Organization", "Commodities and markets", "Review", "Dashboard"];

function Setup() {
  const { org, hydrateMe } = useAuth();
  const router = useRouter();
  const [profile, setProfile] = useState<OrganizationWorkspace | null>(null);
  const [draft, setDraft] = useState<OnboardingDraft | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    void accountApi.organization().then(data => {
      if (!active) return;
      setProfile(data);
      setDraft(data.draft ?? { step: 1, focus: data.focus ?? (org?.org_type === "both" ? null : org?.org_type ?? null),
        business_name: data.business_name, country: countryCode(data.country), commodities: data.commodities, markets: data.markets });
    }).catch(e => { if (active) setError(e); });
    return () => { active = false; };
  }, [org?.org_type, attempt]);
  if (error && !draft) return <div className="account-page"><ErrorBanner error={error} onRetry={() => { setError(null); setAttempt(n => n + 1); }} /></div>;
  if (!draft || !profile) return <LoadingSkeleton rows={3} />;
  if (!profile.can_edit) return <div className="account-page"><section className="account-card"><h1>Organization setup</h1>
    <p>Ask your organization owner or administrator to update setup.</p></section></div>;
  const update = (values: Partial<OnboardingDraft>) => setDraft({ ...draft, ...values });
  async function save(step: number, complete = false, exit = false) {
    if (!draft || busy) return;
    setError(null); setBusy(true);
    try {
      await accountApi.saveDraft({ ...draft, step }, complete);
      if (complete) { await hydrateMe(); setDone(true); void trackEvent({ event_name: "onboarding_completed" }).catch(() => undefined); }
      else if (exit) router.push("/dashboard");
      else setDraft({ ...draft, step });
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  const valid = draft.step === 1 ? Boolean(draft.focus) : draft.step === 2 ? draft.business_name.trim().length >= 2 && Boolean(draft.country) :
    draft.step === 3 ? draft.commodities.length > 0 : true;
  return <div className="account-page"><header className="account-heading"><div><p className="account-eyebrow">Organization setup</p>
    <h1>{done ? "Your workspace is ready" : "Set up your workspace"}</h1><p>Save your progress and resume any time.</p></div></header>
    <ol className="account-steps" aria-label="Setup progress">{STEPS.map((label, index) => <li key={label}
      aria-current={(done ? 5 : draft.step) === index + 1 ? "step" : undefined}><span>{index + 1}</span>{label}</li>)}</ol>
    {error ? <ErrorBanner error={error} /> : null}
    <section className="account-card account-setup">
      {done ? <><h2>Setup complete</h2><p>Your profile is saved. Verification remains subject to review.</p>
        <Link className="btn-primary" href="/dashboard">Open dashboard</Link></> : <>
        <h2>{STEPS[draft.step - 1]}</h2>
        {draft.step === 1 && <><p>Choose your primary workflow. Available roles follow your registered organization type.</p>
          <div className="account-role-options">{(["buyer", "supplier"] as const).filter(role => org?.org_type === "both" || org?.org_type === role).map(role =>
            <button key={role} type="button" aria-pressed={draft.focus === role} onClick={() => update({ focus: role })}>
              <strong>{role === "buyer" ? "Buyer / Importer" : "Supplier / Exporter"}</strong>
              <span>{role === "buyer" ? "Post RFQs and compare quotations." : "List commodities and respond to RFQs."}</span></button>)}</div></>}
        {draft.step === 2 && <div className="account-fields"><label>Business legal name<input className="input-dark" value={draft.business_name}
          maxLength={200} onChange={e => update({ business_name: e.target.value })} /></label>
          <label>Organization country<select className="input-dark" value={draft.country} onChange={e => update({ country: e.target.value })}>
            <option value="">Select a country</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
          </select></label>
        </div>}
        {draft.step === 3 && <OrganizationFields country={draft.country} commodities={draft.commodities} markets={draft.markets} showCountry={false}
          onCountry={country => update({ country })} onCommodities={commodities => update({ commodities })} onMarkets={markets => update({ markets })} />}
        {draft.step === 4 && <><dl className="account-review"><dt>Workflow</dt><dd>{draft.focus}</dd><dt>Business</dt><dd>{draft.business_name}</dd>
          <dt>Country</dt><dd>{getCountryName(draft.country)}</dd><dt>Commodities</dt><dd>{draft.commodities.join(", ")}</dd>
          <dt>Markets</dt><dd>{draft.markets.map(getCountryName).join(", ") || "Not specified"}</dd></dl>
          <p>Verification requires supporting business documents. Review the <Link href="/verification">verification workspace</Link> for applicable evidence and status.</p></>}
        <div className="account-actions">
          {draft.step > 1 && <button className="btn-secondary" disabled={busy} onClick={() => void save(draft.step - 1)}>Back</button>}
          <button className="btn-secondary" disabled={busy} onClick={() => void save(draft.step, false, true)}>Save and exit</button>
          <button className="btn-primary" disabled={busy || !valid} onClick={() => void save(Math.min(4, draft.step + 1), draft.step === 4)}>
            {busy ? "Saving…" : draft.step === 4 ? "Complete setup" : "Continue"}</button>
        </div></>}
    </section></div>;
}

export default function OnboardingPage() { return <AccountGate returnTo="/onboarding"><Setup /></AccountGate>; }
