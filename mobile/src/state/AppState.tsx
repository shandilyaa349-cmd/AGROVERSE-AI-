import React, { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useColorScheme } from "react-native";
import * as SecureStore from "expo-secure-store";
import * as Network from "expo-network";
import { request } from "../lib/http";
import { logout, restoreSession, setSession, subscribeSession } from "../lib/session";
import type { Session } from "../lib/types";
import type { Locale, Theme } from "../lib/core";
import { deviceLocale } from "../lib/translations";

const light = { bg: "#f7f5ee", surface: "#ffffff", ink: "#172d21", muted: "#526457", line: "#d4dfd3", brand: "#214e35", onBrand: "#ffffff", soft: "#e5eee2", danger: "#a62d25" };
const dark: typeof light = { bg: "#122019", surface: "#1d3025", ink: "#eef4e9", muted: "#b4c7b7", line: "#395242", brand: "#a8d6a5", onBrand: "#14291c", soft: "#283f30", danger: "#ffb5a9" };
const strings = {
  en: { home: "Home", marketplace: "Marketplace", ask: "ASK AI", rfqs: "RFQs", more: "More", search: "Search", settings: "Settings", signIn: "Sign in", signOut: "Sign out", orders: "Orders", shipments: "Shipments", shortlist: "Shortlist", intelligence: "Trade intelligence", notifications: "Notifications", profile: "Profile", send: "Send", newChat: "New chat" },
  hi: { home: "होम", marketplace: "बाज़ार", ask: "ASK AI", rfqs: "RFQ", more: "और", search: "खोजें", settings: "सेटिंग्स", signIn: "साइन इन", signOut: "साइन आउट", orders: "ऑर्डर", shipments: "शिपमेंट", shortlist: "शॉर्टलिस्ट", intelligence: "व्यापार जानकारी", notifications: "सूचनाएँ", profile: "प्रोफ़ाइल", send: "भेजें", newChat: "नई चैट" },
  ar: { home: "الرئيسية", marketplace: "السوق", ask: "ASK AI", rfqs: "طلبات العروض", more: "المزيد", search: "بحث", settings: "الإعدادات", signIn: "تسجيل الدخول", signOut: "تسجيل الخروج", orders: "الطلبات", shipments: "الشحنات", shortlist: "القائمة المختصرة", intelligence: "ذكاء التجارة", notifications: "الإشعارات", profile: "الملف الشخصي", send: "إرسال", newChat: "محادثة جديدة" }
};
type Words = typeof strings.en;
type AppContext = { session: Session | null; ready: boolean; offline: boolean; startupError: string;
  signIn: (body: Record<string, unknown>, register?: boolean) => Promise<void>; signOut: () => Promise<void>;
  locale: Locale; setLocale: (l: Locale) => void; theme: Theme; setTheme: (t: Theme) => void;
  colors: typeof light; words: Words; rtl: boolean };
const Context = createContext<AppContext | null>(null);
export function AppProvider({ children }: { children: ReactNode }) {
  const system = useColorScheme();
  const [session, updateSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [startupError, setStartupError] = useState("");
  const [offline, setOffline] = useState(false);
  const [locale, updateLocale] = useState<Locale>(deviceLocale);
  const [theme, updateTheme] = useState<Theme>("system");
  useEffect(() => {
    let live = true;
    const unsubscribe = subscribeSession(s => { if (live) updateSession(s); });
    SecureStore.getItemAsync("agroverse.preferences").then(raw => {
      if (!raw || !live) return;
      try {
        const p = JSON.parse(raw);
        if (["en", "hi", "ar"].includes(p.locale)) updateLocale(p.locale);
        if (["system", "light", "dark"].includes(p.theme)) updateTheme(p.theme);
      } catch { /* Ignore invalid local preferences. */ }
    }).catch(() => undefined);
    restoreSession().catch(() => { if (live) setStartupError("Session could not be restored. Check your connection and sign in again."); })
      .finally(() => { if (live) setReady(true); });
    const check = () => Network.getNetworkStateAsync().then(s => { if (live) setOffline(s.isConnected === false || s.isInternetReachable === false); }).catch(() => undefined);
    void check();
    const timer = setInterval(check, 10000);
    return () => { live = false; unsubscribe(); clearInterval(timer); };
  }, []);
  function persist(l: Locale, t: Theme) { void SecureStore.setItemAsync("agroverse.preferences", JSON.stringify({ locale: l, theme: t })).catch(() => undefined); }
  function setLocale(l: Locale) { updateLocale(l); persist(l, theme); }
  function setTheme(t: Theme) { updateTheme(t); persist(locale, t); }
  async function signIn(body: Record<string, unknown>, register = false) {
    const s = await request<Session>("/api/v1/auth/" + (register ? "register" : "login"), { method: "POST", body });
    await setSession(s); setStartupError("");
  }
  async function signOut() { await logout(); }
  const colors = theme === "dark" || (theme === "system" && system === "dark") ? dark : light;
  return <Context.Provider value={{ session, ready, offline, startupError, signIn, signOut, locale, setLocale, theme, setTheme,
    colors, words: strings[locale], rtl: locale === "ar" }}>{children}</Context.Provider>;
}
export function useApp() {
  const value = useContext(Context);
  if (!value) throw new Error("AppProvider is required.");
  return value;
}
