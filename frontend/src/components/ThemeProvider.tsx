"use client";

import { createContext, useContext, useEffect, useSyncExternalStore } from "react";
import { Monitor, Moon, Sun } from "lucide-react";

type ThemePreference = "light" | "dark" | "system";
const STORAGE_KEY = "agroverse:theme";
const CHANGE_EVENT = "agroverse-theme-change";
let memoryPreference: ThemePreference = "system";
let storageUnavailable = false;

function validPreference(value: string | null): ThemePreference {
  return value === "light" || value === "dark" ? value : "system";
}

function readPreference(): ThemePreference {
  if (storageUnavailable) return memoryPreference;
  try { return validPreference(window.localStorage.getItem(STORAGE_KEY)); }
  catch { storageUnavailable = true; return memoryPreference; }
}

function subscribe(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(CHANGE_EVENT, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(CHANGE_EVENT, callback);
  };
}

function applyTheme(preference: ThemePreference) {
  const dark = preference === "dark" ||
    (preference === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#151c17" : "#f7f6f1");
}

function setPreference(preference: ThemePreference) {
  memoryPreference = preference;
  try { window.localStorage.setItem(STORAGE_KEY, preference); } catch { storageUnavailable = true; }
  applyTheme(preference);
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

const ThemeContext = createContext<{ preference: ThemePreference; setPreference: typeof setPreference }>({
  preference: "system", setPreference,
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const preference = useSyncExternalStore(subscribe, readPreference, () => "system" as const);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => applyTheme(readPreference());
    update();
    media.addEventListener("change", update);
    window.addEventListener("storage", update);
    return () => {
      media.removeEventListener("change", update);
      window.removeEventListener("storage", update);
    };
  }, []);
  return <ThemeContext.Provider value={{ preference, setPreference }}>{children}</ThemeContext.Provider>;
}

export function ThemePicker({ compact = false }: { compact?: boolean }) {
  const { preference, setPreference } = useContext(ThemeContext);
  const Icon = preference === "dark" ? Moon : preference === "light" ? Sun : Monitor;
  return <label className={compact ? "theme-picker is-compact" : "theme-picker"}>
    <Icon size={19} aria-hidden="true" />
    <span className={compact ? "sr-only" : undefined}>Appearance</span>
    <select aria-label="Appearance" value={preference}
      onChange={event => setPreference(validPreference(event.target.value))}>
      <option value="system">System</option>
      <option value="light">Light</option>
      <option value="dark">Dark</option>
    </select>
  </label>;
}
