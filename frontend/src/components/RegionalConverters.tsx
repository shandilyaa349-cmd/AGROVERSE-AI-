"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { convertMass, currencies, formatDate, type Currency, type MassUnit } from "@/lib/i18n";
import { useI18n } from "./LocaleProvider";

type RateResult = { original_amount: string; original_currency: Currency; converted_amount: string;
  converted_currency: Currency; rate: string; source_url: string; observed_at: string };
const units: MassUnit[] = ["kg", "mt", "g", "lb"];
export function RegionalConverters() {
  const { locale, currency, time_zone } = useI18n();
  const [amount, setAmount] = useState("1");
  const [base, setBase] = useState<Currency>("USD");
  const [quote, setQuote] = useState<Currency>(currency);
  const [result, setResult] = useState<RateResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [from, setFrom] = useState<MassUnit>("mt");
  const [to, setTo] = useState<MassUnit>("kg");
  const [mass, setMass] = useState("1");
  const converted = mass !== "" && Number.isFinite(Number(mass)) && Number(mass) >= 0
    ? new Intl.NumberFormat(locale, { maximumFractionDigits: 6 }).format(convertMass(Number(mass), from, to)) : "—";
  return <section className="account-card account-setup">
    <h2>Conversion tools</h2>
    <details><summary>Quantity conversion</summary>
      <label>Quantity<input type="number" min="0" step="any" value={mass} onChange={e => setMass(e.target.value)} /></label>
      <label>From<select value={from} onChange={e => setFrom(e.target.value as MassUnit)}>{units.map(u => <option key={u}>{u}</option>)}</select></label>
      <label>To<select value={to} onChange={e => setTo(e.target.value as MassUnit)}>{units.map(u => <option key={u}>{u}</option>)}</select></label>
      <p><output>{converted} {to}</output> · Preview only. Quotation quantities remain unchanged.</p>
    </details>
    <details><summary>Currency conversion</summary>
      <form onSubmit={e => {
        e.preventDefault(); if (busy) return;
        setBusy(true); setResult(null); setError("");
        void apiFetch<RateResult>("/regional/convert", { method: "POST", body: JSON.stringify({ amount, base, quote }) })
          .then(setResult).catch(() => setError("No verified rate is available, or the conversion could not be completed."))
          .finally(() => setBusy(false));
      }}>
        <label>Amount<input type="number" min="0" max="100000000" step="any" required value={amount}
          onChange={e => { setAmount(e.target.value); setResult(null); }} /></label>
        {([["From", base, setBase], ["To", quote, setQuote]] as const).map(([label, value, change]) =>
          <label key={label}>{label}<select value={value} onChange={e => { change(e.target.value as Currency); setResult(null); }}>
            {currencies.map(c => <option key={c}>{c}</option>)}
          </select></label>)}
        <button className="btn-secondary" disabled={busy}>Check verified rate</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && <p role="status"><bdi>{result.original_currency} {result.original_amount} → {result.converted_currency} {result.converted_amount}</bdi>
        {" · "}<a href={result.source_url} target="_blank" rel="noreferrer">Rate source</a>
        {" · "}{formatDate(result.observed_at, locale, time_zone)} {time_zone}</p>}
    </details>
  </section>;
}
