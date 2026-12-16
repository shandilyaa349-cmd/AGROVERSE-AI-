import { API_BASE_URL } from "./constants";

const CONSENT_KEY = "agroverse_analytics_consent";
const SESSION_HASH_KEY = "agroverse_session_hash";

export type AnalyticsEventName =
  | "search_executed"
  | "shortlist_exported"
  | "rfq_created"
  | "quote_submitted"
  | "order_agreed"
  | "registration_completed"
  | "onboarding_completed"
  | "shortlist_saved"
  | "research_completed"
  | "page_viewed";

const PII_KEYS = new Set([
  "email",
  "phone",
  "full_name",
  "name",
  "ip",
  "ip_address",
  "address",
  "token",
  "password",
]);

export function getAnalyticsConsent(): "granted" | "denied" | "unset" {
  if (typeof window === "undefined") return "unset";
  try {
    const val = window.localStorage.getItem(CONSENT_KEY);
    if (val === "granted" || val === "denied") return val;
  } catch { /* Storage may be unavailable. */ }
  return "unset";
}

export function setAnalyticsConsent(value: "granted" | "denied") {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(CONSENT_KEY, value);
  window.dispatchEvent(new Event("agroverse-consent-change"));
}

function getOrCreateSessionHash(): string {
  if (typeof window === "undefined") return "ssr-session";
  let existing = window.sessionStorage.getItem(SESSION_HASH_KEY);
  if (!existing) {
    const raw =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random()}`;
    existing = `anon-${raw.replace(/[^a-zA-Z0-9]/g, "").slice(0, 16)}`;
    window.sessionStorage.setItem(SESSION_HASH_KEY, existing);
  }
  return existing;
}

export async function trackEvent(params: {
  event_name: AnalyticsEventName;
  category_slug?: string;
  country_code?: string;
  metadata?: Record<string, string | number | boolean>;
}): Promise<void> {
  const consent = getAnalyticsConsent();
  if (consent !== "granted") return;

  const cleanMeta: Record<string, string | number | boolean> = {};
  if (params.metadata) {
    for (const [k, v] of Object.entries(params.metadata)) {
      if (!PII_KEYS.has(k.toLowerCase())) {
        cleanMeta[k] = v;
      }
    }
  }

  try {
    await fetch(`${API_BASE_URL}/analytics/events`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        event_name: params.event_name,
        session_anonymous_id: getOrCreateSessionHash(),
        category_slug: params.category_slug || null,
        country_code: params.country_code || null,
        consent_granted: true,
        properties_json: cleanMeta,
      }),
    });
  } catch {
    // Non-blocking analytics
  }
}

// The identifier stays in the browser and is never included in the analytics payload.
export function trackResearchCompletionOnce(jobId: string) {
  try {
    if (getAnalyticsConsent() !== "granted") return;
    const key = "agroverse_research_seen_" + jobId;
    if (window.sessionStorage.getItem(key)) return;
    window.sessionStorage.setItem(key, "1");
    void trackEvent({ event_name: "research_completed" });
  } catch { /* Storage may be unavailable. */ }
}
