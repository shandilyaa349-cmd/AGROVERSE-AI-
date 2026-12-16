"use client";

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Globe } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { apiFetch } from "@/lib/api";
import { currencies, detectLocale, hasMessage, isLocale, languageNames, localeStorageKey, locales,
  translate, type Currency, type Locale, type MessageKey } from "@/lib/i18n";

type Preferences = { locale: Locale; currency: Currency; time_zone: string };
const initial: Preferences = { locale: "en", currency: "INR", time_zone: "UTC" };
function valid(value: unknown): value is Preferences {
  if (!value || typeof value !== "object") return false;
  const p = value as Preferences;
  if (!isLocale(p.locale) || !currencies.includes(p.currency) || typeof p.time_zone !== "string") return false;
  try { new Intl.DateTimeFormat("en", { timeZone: p.time_zone }); return true; } catch { return false; }
}
function devicePreferences(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem("agroverse:regional") || "null");
    if (valid(saved)) return saved;
  } catch { /* Storage may be unavailable. */ }
  return { ...initial, locale: detectLocale(navigator.languages), time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" };
}
type LocaleContextValue = Preferences & {
  t: (key: MessageKey) => string;
  label: (key: string) => string;
  save: (p: Preferences) => Promise<void>;
  saving: boolean;
  error: string;
};
const Context = createContext<LocaleContextValue>({
  ...initial, t: key => translate("en", key), label: key => key, save: async () => {}, saving: false, error: "",
});
export function useI18n() { return useContext(Context); }

export function LocaleProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [prefs, setPrefs] = useState<Preferences>(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const revision = useRef(0);
  const busy = useRef(false);
  useEffect(() => {
    let active = true;
    const device = devicePreferences();
    const current = ++revision.current;
    void Promise.resolve().then(() => { if (active && current === revision.current) setPrefs(device); });
    if (user) {
      void apiFetch<{ preferences: Preferences | null }>("/regional/preferences").then(({ preferences }) => {
        if (active && current === revision.current && valid(preferences)) {
          setPrefs(preferences);
          try {
            localStorage.setItem("agroverse:regional", JSON.stringify(preferences));
            localStorage.setItem(localeStorageKey, preferences.locale);
          } catch { /* Storage may be unavailable. */ }
        }
      }).catch(() => { /* Device preferences remain available when the API is offline. */ });
    }
    return () => { active = false; };
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    document.documentElement.lang = prefs.locale;
    document.documentElement.dir = prefs.locale === "ar" ? "rtl" : "ltr";
  }, [prefs.locale]);
  async function save(p: Preferences) {
    if (!valid(p) || busy.current) return;
    revision.current++;
    setPrefs(p); setError("");
    try {
      localStorage.setItem("agroverse:regional", JSON.stringify(p));
      localStorage.setItem(localeStorageKey, p.locale);
    } catch { /* The current session still uses the preference. */ }
    if (!user) return;
    busy.current = true; setSaving(true);
    try { await apiFetch("/regional/preferences", { method: "PUT", body: JSON.stringify(p) }); }
    catch { setError("Saved on this device only. Account preferences could not be updated."); }
    finally { busy.current = false; setSaving(false); }
  }
  const t = (key: MessageKey) => translate(prefs.locale, key);
  return <Context.Provider value={{ ...prefs, t, label: key => hasMessage(key) ? t(key) : key, save, saving, error }}>
    {children}
  </Context.Provider>;
}

export function LanguagePicker() {
  const { locale, currency, time_zone, t, save, saving } = useI18n();
  return <label className="locale-picker">
    <Globe size={17} aria-hidden="true" />
    <span className="sr-only">{t("Language")}</span>
    <select value={locale} disabled={saving} onChange={e => {
      if (isLocale(e.target.value)) void save({ locale: e.target.value, currency, time_zone });
    }}>
      {locales.map(l => <option key={l} value={l} lang={l}>{languageNames[l]}</option>)}
    </select>
  </label>;
}

export function RegionalSettings() {
  const { locale, currency, time_zone, t, save, saving, error } = useI18n();
  const [zoneError, setZoneError] = useState("");
  return <section id="regional" className="account-card account-setup">
    <h2>{t("Regional settings")}</h2>
    <LanguagePicker />
    <label>{t("Currency")} <select className="input-dark" value={currency} disabled={saving}
      onChange={e => void save({ locale, currency: e.target.value as Currency, time_zone })}>
      {currencies.map(c => <option key={c}>{c}</option>)}
    </select></label>
    <p>Currency preference controls display choices. Quotations retain their original currency.</p>
    <form onSubmit={e => {
      e.preventDefault();
      const next = { locale, currency, time_zone: String(new FormData(e.currentTarget).get("zone") || "").trim() };
      if (!valid(next)) { setZoneError("Enter a valid IANA time zone, such as Asia/Kolkata."); return; }
      setZoneError(""); void save(next);
    }}>
      <label>{t("Time zone")}<input key={time_zone} name="zone" className="input-dark" defaultValue={time_zone} maxLength={100} required /></label>
      <button className="btn-secondary" disabled={saving}>{t("Save preferences")}</button>
    </form>
    {(zoneError || error) && <p role="alert">{zoneError || error}</p>}
    {locale !== "en" && <p lang={locale}>{t("English fallback")}</p>}
  </section>;
}
