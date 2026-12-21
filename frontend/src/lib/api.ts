import { API_BASE_URL } from "./constants";
import { detectLocale, storedLocale } from "./i18n";
import { invalidatePublicData } from "./public-data-cache";

const ACCESS_KEY = "agroverse_access_token";
const REFRESH_KEY = "agroverse_refresh_token";

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  requestId?: string;

  constructor(
    message: string,
    status = 500,
    code = "API_ERROR",
    details: Record<string, unknown> = {},
    requestId?: string
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export function getStoredTokens(): {
  accessToken: string | null;
  refreshToken: string | null;
} {
  if (typeof window === "undefined") {
    return { accessToken: null, refreshToken: null };
  }
  return {
    accessToken: window.localStorage.getItem(ACCESS_KEY),
    refreshToken: window.localStorage.getItem(REFRESH_KEY),
  };
}

export function setStoredTokens(
  accessToken: string | null,
  refreshToken: string | null
) {
  if (typeof window === "undefined") return;
  if (accessToken) {
    window.localStorage.setItem(ACCESS_KEY, accessToken);
  } else {
    window.localStorage.removeItem(ACCESS_KEY);
  }
  if (refreshToken) {
    window.localStorage.setItem(REFRESH_KEY, refreshToken);
  } else {
    window.localStorage.removeItem(REFRESH_KEY);
  }
}

export function clearStoredTokens() {
  setStoredTokens(null, null);
  // Remove account-related drafts and retry state on logout or confirmed expiry.
  try {
    const sessionKeys = Object.keys(window.sessionStorage).filter(key => key.startsWith("agroverse:ask-pending:") || key.startsWith("agroverse:finder-recent:") ||
      key.startsWith("agroverse:market-research:") || key.startsWith("agroverse:opportunity-job:") ||
      key === "agroverse:home-ask-draft" || key === "agroverse:ask-rfq-draft" || key === "agroverse:bi-question");
    sessionKeys.forEach(key => window.sessionStorage.removeItem(key));
    ["buyer", "supplier"].forEach(kind => window.localStorage.removeItem(`agroverse:finder-recent:${kind}`));
  } catch { /* Storage may be unavailable in private browsing. */ }
}

function makeRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

type RefreshResult = {
  token: string | null;
  failure: "none" | "authentication" | "transient";
};

let refreshPromise: Promise<RefreshResult> | null = null;

async function refreshAccessTokenDetailed(): Promise<RefreshResult> {
  if (refreshPromise) return refreshPromise;
  const { refreshToken } = getStoredTokens();
  if (!refreshToken) return { token: null, failure: "authentication" };

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        cache: "no-store",
        headers: {
          "Content-Type": "application/json",
          "X-Request-ID": makeRequestId(),
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          clearStoredTokens();
          return { token: null, failure: "authentication" };
        }
        return { token: null, failure: "transient" };
      }
      const data = (await res.json()) as {
        access_token: string;
        refresh_token: string;
      };
      setStoredTokens(data.access_token, data.refresh_token);
      return { token: data.access_token, failure: "none" };
    } catch {
      return { token: null, failure: "transient" };
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export async function refreshAccessToken(): Promise<string | null> {
  return (await refreshAccessTokenDetailed()).token;
}

export interface ApiFetchOptions extends RequestInit {
  auth?: boolean;
  retryOn401?: boolean;
  responseType?: "blob";
  timeoutMs?: number;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { auth = true, retryOn401 = true, responseType, headers, body, timeoutMs, ...rest } = options;
  const reqId = makeRequestId();

  const mergedHeaders = new Headers(headers);
  mergedHeaders.set("X-Request-ID", reqId);
  if (typeof navigator !== "undefined" && !mergedHeaders.has("Accept-Language")) {
    mergedHeaders.set("Accept-Language", storedLocale() || detectLocale(navigator.languages));
  }
  if (
    body &&
    !(body instanceof FormData) &&
    !mergedHeaders.has("Content-Type")
  ) {
    mergedHeaders.set("Content-Type", "application/json");
  }

  if (auth) {
    const { accessToken } = getStoredTokens();
    if (accessToken) {
      mergedHeaders.set("Authorization", `Bearer ${accessToken}`);
    }
  }

  // ASK uses /api/ask alongside the versioned /api/v1 routes. A local
  // same-origin proxy must keep that path intact.
  const url = path.startsWith("http") || path.startsWith("/api/")
    ? path
    : `${API_BASE_URL}${path}`;

  let res: Response;
  const controller = new AbortController();
  const forwardAbort = () => controller.abort();
  if (rest.signal?.aborted) controller.abort();
  else rest.signal?.addEventListener("abort", forwardAbort, { once: true });
  const timer = setTimeout(() => controller.abort(), timeoutMs ?? (body instanceof FormData ? 120000 : 30000));
  try {
    res = await fetch(url, {
      ...rest,
      cache: "no-store",
      headers: mergedHeaders,
      body,
      signal: controller.signal,
    });
  } catch (err) {
    if (rest.signal?.aborted) throw err;
    if (controller.signal.aborted) {
      throw new ApiClientError("The request timed out. Please try again.", 0, "REQUEST_TIMEOUT", {}, reqId);
    }
    throw new ApiClientError(
      "Unable to connect. Check your connection and try again.",
      0,
      "NETWORK_UNREACHABLE",
      {},
      reqId
    );
  } finally {
    clearTimeout(timer);
    rest.signal?.removeEventListener("abort", forwardAbort);
  }

  if (res.status === 401 && auth && retryOn401) {
    const refreshResult = await refreshAccessTokenDetailed();
    if (refreshResult.token) {
      return apiFetch<T>(path, { ...options, retryOn401: false });
    }
    if (refreshResult.failure === "transient") {
      throw new ApiClientError(
        "Unable to verify the AGROVERSE session because authentication is temporarily unavailable.",
        0,
        "AUTH_REFRESH_UNAVAILABLE",
        {},
        reqId
      );
    }
    clearStoredTokens();
    if (typeof window !== "undefined") window.dispatchEvent(new Event("agroverse-session-expired"));
  }

  const responseReqId = res.headers.get("X-Request-ID") || reqId;

  if (!res.ok) {
    let errBody: Record<string, unknown> = {};
    try {
      errBody = (await res.json()) as Record<string, unknown>;
    } catch {
      // non-json error response
    }
    const nested = (errBody.error as Record<string, unknown> | undefined) || {};
    const message =
      (typeof nested.message === "string" && nested.message) ||
      (typeof errBody.detail === "string" && errBody.detail) ||
      `Request failed with status ${res.status}`;
    const code =
      (typeof nested.code === "string" && nested.code) ||
      (typeof errBody.code === "string" && errBody.code) ||
      `HTTP_${res.status}`;
    const details =
      (nested.details as Record<string, unknown> | undefined) || {};

    throw new ApiClientError(message, res.status, code, details, responseReqId);
  }

  // A successful mutation may change public marketplace listings.
  if (rest.method && !["GET", "HEAD", "OPTIONS"].includes(rest.method.toUpperCase())) {
    invalidatePublicData();
  }

  if (res.status === 204) {
    return undefined as T;
  }

  if (responseType === "blob") {
    return (await res.blob()) as T;
  }

  const contentType = res.headers.get("Content-Type") || "";
  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export function buildQueryString(
  params: Record<string, string | number | boolean | undefined | null>
): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  }
  const str = sp.toString();
  return str ? `?${str}` : "";
}
