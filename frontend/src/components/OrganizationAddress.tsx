"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { countryCodes } from "@/lib/country-codes";
import { countryName } from "@/lib/i18n";
import { useI18n } from "./LocaleProvider";

type Address = { country: string; address_line: string; locality: string; administrative_area: string; postal_code: string };
const empty: Address = { country: "", address_line: "", locality: "", administrative_area: "", postal_code: "" };
export function OrganizationAddress() {
  const { locale } = useI18n();
  const [address, setAddress] = useState<Address>(empty);
  const [canEdit, setCanEdit] = useState(false);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    void apiFetch<{ address: Address | null; can_edit: boolean }>("/regional/organization-address")
      .then(data => { if (active) { setAddress(data.address || empty); setCanEdit(data.can_edit); } })
      .catch(() => { if (active) setStatus("Unable to load the organization address."); });
    return () => { active = false; };
  }, []);
  const regionLabel = ({ IN: "State / union territory", US: "State", AE: "Emirate", GB: "County" } as Record<string, string>)[address.country] || "Region / province";
  const postalLabel = ({ IN: "PIN code", US: "ZIP code", GB: "Postcode", AE: "Postal code (optional)" } as Record<string, string>)[address.country] || "Postal code";
  return <section className="account-card account-setup">
    <h2>Organization postal address</h2>
    <p>Use the address format for the selected country. This address is private to your workspace.</p>
    <form onSubmit={e => {
      e.preventDefault(); if (busy || !canEdit) return;
      setBusy(true); setStatus("");
      void apiFetch("/regional/organization-address", { method: "PUT", body: JSON.stringify(address) })
        .then(() => setStatus("Address saved.")).catch(() => setStatus("Unable to save the address."))
        .finally(() => setBusy(false));
    }}>
      <fieldset disabled={!canEdit || busy}>
        <label>Country<select className="input-dark" required value={address.country}
          onChange={e => setAddress({ ...address, country: e.target.value })}>
          <option value="">Select country</option>
          {countryCodes.map(code => <option key={code} value={code}>{countryName(code, locale)} ({code})</option>)}
        </select></label>
        {(["address_line", "locality", "administrative_area", "postal_code"] as const).map((key, index) =>
          <label key={key}>{["Address line", "City / locality", regionLabel, postalLabel][index]}
            <input className="input-dark" value={address[key]} maxLength={key === "address_line" ? 240 : key === "postal_code" ? 24 : 100}
              onChange={e => setAddress({ ...address, [key]: e.target.value })} />
          </label>)}
        <button className="btn-secondary" type="submit">Save address</button>
      </fieldset>
    </form>
    {status && <p role="status">{status}</p>}
  </section>;
}
