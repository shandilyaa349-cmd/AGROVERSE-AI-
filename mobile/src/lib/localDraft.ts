import * as SecureStore from "expo-secure-store";
import type { Session } from "./types";
export function draftKey(session: Session | null): string | null {
  const user = session?.user?.id; const org = session?.org?.id;
  return typeof user === "string" && typeof org === "string" && /^[a-zA-Z0-9-]+$/.test(user + org)
    ? "agroverse.rfq." + org + "." + user : null;
}
export async function saveLocalDraft(session: Session | null, data: Record<string, string>) {
  const key = draftKey(session); if (!key) throw new Error("Account identity is unavailable.");
  // Keep only the small, explicitly selected form fields in encrypted OS storage.
  const fields = ["title", "category_slug", "hs_code", "quantity", "unit", "destination_country", "origin_country_preference", "incoterm", "delivery_date"];
  const clean = Object.fromEntries(Object.entries(data).filter(([k]) => fields.includes(k)));
  const value = JSON.stringify(clean);
  if (value.length > 1000) throw new Error("Draft is too large for local storage.");
  await SecureStore.setItemAsync(key, value, { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY });
}
export async function loadLocalDraft(session: Session | null): Promise<Record<string, string> | null> {
  const key = draftKey(session); if (!key) return null;
  const raw = await SecureStore.getItemAsync(key); if (!raw) return null;
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  return Object.fromEntries(Object.entries(parsed).filter(([, value]) => typeof value === "string"));
}
export async function removeLocalDraft(session: Session | null) {
  const key = draftKey(session); if (key) await SecureStore.deleteItemAsync(key);
}
