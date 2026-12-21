export type Locale = "en" | "hi" | "ar";
export type Theme = "system" | "light" | "dark";
export const locales: { code: Locale; name: string }[] = [
  { code: "en", name: "English" }, { code: "hi", name: "हिन्दी" }, { code: "ar", name: "العربية" }
];
export function safeOrigin(raw: string, development: boolean): string {
  const url = new URL(raw);
  const local = /^(localhost|127\.0\.0\.1|10\.0\.2\.2|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)$/.test(url.hostname);
  const publicName = url.hostname.includes(".") && !url.hostname.endsWith(".") && !/^\d+\.\d+\.\d+\.\d+$/.test(url.hostname) &&
    !/(^|\.)(localhost|local|internal|test|invalid|example)$/.test(url.hostname) &&
    !/(^|\.)example\.(com|org|net)$/.test(url.hostname);
  if (url.username || url.password || url.search || url.hash || url.pathname !== "/" ||
      (!development && !publicName) ||
      (url.protocol !== "https:" && !(development && local && url.protocol === "http:"))) {
    throw new Error("Configure a secure API origin. HTTP is allowed only for local development.");
  }
  return url.origin;
}
export function externalUrl(raw: string): string | null {
  try {
    const url = new URL(raw);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
export function validateFile(name: string, size?: number): string | null {
  if (size !== undefined && size > 10 * 1024 * 1024) return "File must be 10 MB or smaller.";
  if (!/\.(pdf|docx|txt|csv|png|jpe?g)$/i.test(name)) return "Choose a PDF, DOCX, text, CSV, PNG or JPEG file.";
  return null;
}
export function formatMoney(value: number | string, currency: string, locale: Locale): string {
  const amount = Number(value);
  if (!Number.isFinite(amount) || !/^[A-Z]{3}$/.test(currency)) return "Unavailable";
  try { return currency + " " + new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(amount); }
  catch { return "Unavailable"; }
}
export function formatDate(value: string | null | undefined, locale: Locale): string {
  if (!value || Number.isNaN(Date.parse(value))) return "Not recorded";
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(value));
}
export function idPath(id: string): string {
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) throw new Error("Invalid record identifier.");
  return encodeURIComponent(id);
}
export function listItems<T>(data: T[] | { items?: T[] } | null): T[] {
  return Array.isArray(data) ? data : data?.items ?? [];
}
