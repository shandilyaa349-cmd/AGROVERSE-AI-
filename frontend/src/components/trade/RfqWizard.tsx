"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { AG_CATEGORIES, COMMON_COUNTRIES, COMMON_UNITS } from "@/lib/constants";
import { useSessionData } from "@/lib/use-public-data";
import { HsSuggestInput } from "@/components/HsSuggestInput";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";
import { useI18n } from "@/components/LocaleProvider";
import { countryName } from "@/lib/i18n";
import { useTradeSubmission } from "./useTradeSubmission";
import { localToday, validTradeDecimal } from "@/lib/trade-validation";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";

type Fields = {
  title: string; category_slug: string; hs_code: string; description: string;
  quantity: string; unit: string; origin_country_preference: string; destination_country: string;
  incoterm: string; delivery_date: string; delivery_timeline: string; target_price_usd: string;
  is_public_to_suppliers: boolean;
};
type Draft = { id: string; data: Partial<Fields>; updated_at: string };
const blank: Fields = {
  title: "", category_slug: "", hs_code: "", description: "", quantity: "", unit: "mt",
  origin_country_preference: "", destination_country: "", incoterm: "FOB",
  delivery_date: "", delivery_timeline: "", target_price_usd: "", is_public_to_suppliers: false,
};

export function RfqWizard({ initial, onCancel, onPublished }: {
  initial: Partial<Fields>; onCancel: () => void; onPublished: () => void;
}) {
  const aiSelection = useAISelection();
  const { t, locale } = useI18n();
  const [fields, setFields] = useState<Fields>({ ...blank, ...initial });
  const [step, setStep] = useState(0);
  const [draftId, setDraftId] = useState<string | null>(null);
  const { busy, run } = useTradeSubmission();
  const [assisting, setAssisting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [approved, setApproved] = useState(false);
  const [audience, setAudience] = useState<"" | "private" | "suppliers">("");
  const [token, setToken] = useState("");
  const drafts = useSessionData<Draft[]>("/rfq-drafts");
  function change<K extends keyof Fields>(key: K, value: Fields[K]) {
    setFields(prev => ({ ...prev, [key]: value }));
    setApproved(false);
  }
  function validate(part: number) {
    if (part === 0 && (fields.title.trim().length < 4 || !fields.category_slug ||
      !/^\d{4,10}$/.test(fields.hs_code.trim()) || !fields.description.trim())) {
      setError("Enter a title, category, valid HS code and specifications."); return false;
    }
    if (part === 1 && (!validTradeDecimal(fields.quantity, 3, 11) || !fields.unit || !/^[A-Za-z]{2}$/.test(fields.destination_country) ||
      !fields.incoterm || !fields.delivery_date || fields.delivery_date < localToday())) {
      setError("Enter a positive quantity (up to 3 decimal places), destination, trade term and a delivery date today or later."); return false;
    }
    if (part === 1 && fields.target_price_usd && !validTradeDecimal(fields.target_price_usd, 2, 10, true)) {
      setError("Enter a nonnegative target price with up to 2 decimal places."); return false;
    }
    setError(null); return true;
  }
  function payload() {
    return { ...fields, quantity: fields.quantity ? Number(fields.quantity) : null,
      target_price_usd: fields.target_price_usd ? Number(fields.target_price_usd) : null,
      delivery_date: fields.delivery_date || null, hs_code: fields.hs_code.trim() || null };
  }
  async function persist(): Promise<string> {
    if (fields.quantity && !validTradeDecimal(fields.quantity, 3, 11))
      throw new Error("Enter a positive quantity with up to 3 decimal places.");
    if (fields.target_price_usd && !validTradeDecimal(fields.target_price_usd, 2, 10, true))
      throw new Error("Enter a nonnegative target price with up to 2 decimal places.");
    const draft = await apiFetch<Draft>(draftId ? "/rfq-drafts/" + draftId : "/rfq-drafts", {
      method: draftId ? "PATCH" : "POST", body: JSON.stringify(payload()),
    });
    setDraftId(draft.id); drafts.retry(); return draft.id;
  }
  async function save() {
    setError(null); setNotice("");
    try { await persist(); setNotice("Draft saved to your organization."); }
    catch (e) { setError(e); }
  }
  async function requestReview() {
    if (!validate(0) || !validate(1)) return;
    if (!audience) { setError("Choose who can see this RFQ."); return; }
    setError(null); setNotice("");
    try {
      const id = await persist();
      await apiFetch("/workspace/approvals", { method: "POST", body: JSON.stringify({ action: "rfq_publish", target: id }) });
      setNotice("Review requested. A different workspace reviewer must approve this draft before publication.");
    } catch (e) { setError(e); }
  }
  async function publish() {
    if (!approved || !audience || !validate(0) || !validate(1) || (TURNSTILE_ENABLED && !token)) return;
    setError(null); setNotice("");
    try {
      const id = await persist();
      await apiFetch("/rfq-drafts/" + id + "/publish", {
        method: "POST", body: JSON.stringify({ confirmed: true, turnstile_token: token || undefined }),
      });
      onPublished();
    } catch (e) { setError(e); setToken(""); }
  }
  function load(draft: Draft) {
    setFields({ ...blank, ...Object.fromEntries(Object.entries(draft.data).map(([k, v]) =>
      [k, k === "is_public_to_suppliers" ? Boolean(v) : String(v ?? "")])) });
    setAudience(typeof draft.data.is_public_to_suppliers === "boolean" ? (draft.data.is_public_to_suppliers ? "suppliers" : "private") : "");
    setDraftId(draft.id); setStep(0); setApproved(false); setToken(""); setNotice("Draft loaded."); setError(null);
  }
  async function remove(id: string) {
    if (!window.confirm("Delete this saved draft?")) return;
    setError(null);
    try {
      await apiFetch("/rfq-drafts/" + id, { method: "DELETE" });
      if (draftId === id) { setDraftId(null); setFields(blank); setAudience(""); setStep(0); setApproved(false); setToken(""); }
      drafts.retry(); setNotice("Draft deleted.");
    } catch (e) { setError(e); }
  }
  function next() { if (validate(step)) setStep(step + 1); }
  async function draftDescription() {
    if (!aiSelection.ready) { setError("Authorize the selected model and set a cost limit first."); return; }
    if (!fields.title.trim() && !fields.category_slug) { setError("Enter a commodity first."); return; }
    if (fields.description && !window.confirm("Replace the current description with a new suggestion?")) return;
    setAssisting(true); setError(null); setNotice("");
    try {
      const result = await apiFetch<{ description: string; provider: string }>("/ai-providers/rfq-draft", {
        method: "POST", body: JSON.stringify({ fields: payload(), selection: aiSelection.params }),
      });
      change("description", result.description);
      aiSelection.setConsent(false);
      setNotice(result.provider + " suggestion added. Review and edit before publishing.");
    } catch (e) { setError(e); } finally { setAssisting(false); }
  }
  return <section className="panel mt-6 p-4 sm:p-6 rfq-wizard" aria-label="RFQ composer">
    <h2 className="text-xl font-semibold text-ink">Create Bulk Agricultural RFQ</h2>
    <p className="mt-1 text-sm text-muted">Prepare your requirements, review visibility and publish when ready.</p>
    <details className="mt-3">
      <summary className="cursor-pointer font-semibold text-brand">Saved drafts ({drafts.data?.length ?? 0})</summary>
      {drafts.error ? <ErrorBanner error={drafts.error} onRetry={drafts.retry} /> : drafts.loading ? <p>Loading drafts…</p> :
        !drafts.data?.length ? <p className="text-sm">No saved drafts.</p> : drafts.data.map(d => <div key={d.id} className="flex flex-wrap items-center gap-2 py-2">
          <span>{d.data.title || "Untitled draft"}</span>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => load(d)}>Edit draft</button>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => void run(() => remove(d.id))}>Delete</button>
        </div>)}
    </details>
    <ol className="rfq-steps" aria-label="RFQ creation steps">
      {["Commodity", "Trade terms", "Review"].map((label, index) =>
        <li key={label} aria-current={step === index ? "step" : undefined}>{index + 1}. {label === "Commodity" ? t("Commodity") : label === "Trade terms" ? t("Trade terms") : t("Review")}</li>)}
    </ol>
    {error ? <ErrorBanner error={error} /> : null}
    {notice && <p role="status" className="mt-2 text-sm text-brand">{notice}</p>}
    <form onSubmit={e => { e.preventDefault(); if (busy) return; if (step < 2) next(); else void run(publish); }}>
      {step === 0 && <div className="rfq-fields">
        <label>{t("RFQ title")}<input className="input-dark" required minLength={4} maxLength={220} value={fields.title} onChange={e => change("title", e.target.value)} /></label>
        <label>{t("Commodity category")}<select className="input-dark" required value={fields.category_slug} onChange={e => change("category_slug", e.target.value)}>
          <option value="">Select category</option>{AG_CATEGORIES.map(c => <option key={c.slug} value={c.slug}>{c.name}</option>)}</select></label>
        <label>{t("HS code")}<HsSuggestInput required value={fields.hs_code} onChange={v => change("hs_code", v)}
          onSelectSuggestion={s => { if (s.mappedCategory) change("category_slug", s.mappedCategory); }} /></label>
        <label className="rfq-wide">{t("Specifications")}<textarea aria-label={t("Specifications")} className="input-dark" disabled={assisting} required maxLength={4000} rows={4}
          value={fields.description} onChange={e => change("description", e.target.value)} placeholder="Grade, moisture, packaging and certificates" /></label>
        <details><summary>AI model for drafting</summary><AIModelSelector state={aiSelection} /></details>
        <button type="button" className="btn-secondary" disabled={busy || assisting || !aiSelection.ready} onClick={() => void run(draftDescription)}>
          {assisting ? "Preparing suggestion…" : "Suggest RFQ description"}
        </button>
      </div>}
      {step === 1 && <div className="rfq-fields">
        <label>{t("Quantity")}<input className="input-dark" type="number" min="0.001" step="0.001" required value={fields.quantity} onChange={e => change("quantity", e.target.value)} /></label>
        <label>{t("Unit")}<select aria-label={t("Unit")} className="input-dark" value={fields.unit} onChange={e => change("unit", e.target.value)}>{COMMON_UNITS.map(u => <option key={u}>{u}</option>)}</select></label>
        <label>{t("Destination country")}<select className="input-dark" required value={fields.destination_country} onChange={e => change("destination_country", e.target.value)}>
          <option value="">Select destination</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{countryName(c.code, locale)}</option>)}</select></label>
        <label>{t("Preferred origin")}<select className="input-dark" value={fields.origin_country_preference} onChange={e => change("origin_country_preference", e.target.value)}>
          <option value="">Any origin</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{countryName(c.code, locale)}</option>)}</select></label>
        <label>{t("Delivery date")}<input className="input-dark" type="date" min={localToday()} required value={fields.delivery_date} onChange={e => change("delivery_date", e.target.value)} /></label>
        <label>{t("Trade term")}<select className="input-dark" value={fields.incoterm} onChange={e => change("incoterm", e.target.value)}>
          {["FOB", "CIF", "CFR", "EXW", "FCA", "DDP"].map(t => <option key={t}>{t}</option>)}</select></label>
        <label>Port or delivery notes<input className="input-dark" maxLength={120} value={fields.delivery_timeline} onChange={e => change("delivery_timeline", e.target.value)} /></label>
        <label>Target price USD per unit, optional<input className="input-dark" type="number" min="0" step="0.01" value={fields.target_price_usd} onChange={e => change("target_price_usd", e.target.value)} /></label>
      </div>}
      {step === 2 && <div className="space-y-3">
        <dl className="rfq-review"><dt>Commodity</dt><dd>{fields.title} · HS {fields.hs_code}</dd>
          <dt>Specifications</dt><dd>{fields.description}</dd><dt>Quantity</dt><dd>{fields.quantity} {fields.unit}</dd>
          <dt>Delivery</dt><dd>{fields.destination_country} · {fields.delivery_date} · {fields.incoterm} · {fields.delivery_timeline || "No port notes"}</dd>
          <dt>Origin</dt><dd>{fields.origin_country_preference || "Any"}</dd>
          <dt>Target price</dt><dd>{fields.target_price_usd ? "USD " + fields.target_price_usd + "/" + fields.unit : "Not specified"}</dd></dl>
        <label className="block">Who can see this request?
          <select className="input-dark" required value={audience} onChange={e => {
            const value = e.target.value as "" | "private" | "suppliers";
            setAudience(value); change("is_public_to_suppliers", value === "suppliers");
          }}>
            <option value="">Choose visibility</option>
            <option value="private">Private to my organization</option>
            <option value="suppliers">Share with signed-in suppliers</option>
          </select>
        </label>
        {!fields.is_public_to_suppliers && <p className="text-sm text-muted">Private RFQs stay within your organization. Supplier invitations are currently unavailable.</p>}
        <label className="flex gap-2"><input type="checkbox" required checked={approved} onChange={e => setApproved(e.target.checked)} /> I have reviewed these terms and approve publishing.</label>
        <TurnstileField value={token} onChange={setToken} action="rfq" />
      </div>}
      <div className="mt-4 flex flex-wrap gap-2">
        {step === 2 && <button type="button" className="btn-secondary" disabled={busy} onClick={() => void run(requestReview)}>Request workspace review</button>}
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => void run(save)}>{t("Save draft")}</button>
        {step > 0 && <button type="button" className="btn-secondary" disabled={busy} onClick={() => setStep(step - 1)}>{t("Back")}</button>}
        <button type="submit" className="btn-primary" disabled={busy || (step === 2 && (!approved || !audience || (TURNSTILE_ENABLED && !token)))}>
          {step < 2 ? t("Continue") : busy ? "Publishing…" : t("Publish RFQ")}</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>{t("Close")}</button>
      </div>
    </form>
  </section>;
}
