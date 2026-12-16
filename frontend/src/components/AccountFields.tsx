"use client";

import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { AG_CATEGORIES, COMMON_COUNTRIES } from "@/lib/constants";

export function PasswordField({ id, value, onChange, autoComplete = "current-password", minLength = 1 }: {
  id: string; value: string; onChange: (value: string) => void; autoComplete?: string; minLength?: number;
}) {
  const [visible, setVisible] = useState(false);
  return <div className="password-field"><input id={id} type={visible ? "text" : "password"} required minLength={minLength}
    maxLength={128} autoComplete={autoComplete} value={value} onChange={e => onChange(e.target.value)} className="input-dark" />
    <button type="button" aria-label={visible ? "Hide password" : "Show password"} aria-pressed={visible} onClick={() => setVisible(v => !v)}>
      {visible ? <EyeOff size={18} /> : <Eye size={18} />}</button></div>;
}

export function OrganizationFields({ country, commodities, markets, onCountry, onCommodities, onMarkets, showCountry = true }: {
  country: string; commodities: string[]; markets: string[]; onCountry: (v: string) => void;
  onCommodities: (v: string[]) => void; onMarkets: (v: string[]) => void; showCountry?: boolean;
}) {
  const [market, setMarket] = useState("");
  return <div className="account-fields">
    {showCountry && <label>Organization country<select className="input-dark" value={country} onChange={e => onCountry(e.target.value)} required>
      <option value="">Select a country</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
    </select></label>}
    <fieldset><legend>Commodity interests</legend><div className="account-checks">{AG_CATEGORIES.map(c => <label key={c.slug}>
      <input type="checkbox" checked={commodities.includes(c.slug)} onChange={e => onCommodities(e.target.checked ? [...commodities, c.slug] : commodities.filter(x => x !== c.slug))} /> {c.name}
    </label>)}</div></fieldset>
    <fieldset><legend>Trade markets <span className="account-muted">(optional)</span></legend>
      <div className="account-inline"><select className="input-dark" aria-label="Select trade market" value={market} onChange={e => setMarket(e.target.value)}>
        <option value="">Select a country</option>{COMMON_COUNTRIES.filter(c => !markets.includes(c.code)).map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
      </select><button type="button" className="btn-secondary" disabled={!market} onClick={() => { onMarkets([...markets, market]); setMarket(""); }}>Add</button></div>
      <div className="account-tags">{markets.map(code => <button type="button" key={code} onClick={() => onMarkets(markets.filter(x => x !== code))}
        aria-label={`Remove ${COMMON_COUNTRIES.find(c => c.code === code)?.name ?? code}`}>{COMMON_COUNTRIES.find(c => c.code === code)?.name ?? code} ×</button>)}</div>
    </fieldset>
  </div>;
}
