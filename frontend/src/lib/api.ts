import { API_BASE_URL } from "./constants";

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
}

function makeRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

let refreshPromise: Promise<string | null> | null = null;

export async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  const { refreshToken } = getStoredTokens();
  if (!refreshToken) return null;

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Request-ID": makeRequestId(),
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        clearStoredTokens();
        return null;
      }
      const data = (await res.json()) as {
        access_token: string;
        refresh_token: string;
      };
      setStoredTokens(data.access_token, data.refresh_token);
      return data.access_token;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export interface ApiFetchOptions extends RequestInit {
  auth?: boolean;
  retryOn401?: boolean;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { auth = true, retryOn401 = true, headers, body, ...rest } = options;
  const reqId = makeRequestId();

  const mergedHeaders = new Headers(headers);
  mergedHeaders.set("X-Request-ID", reqId);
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

  const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;

  let res: Response;
  try {
    res = await fetch(url, {
      ...rest,
      headers: mergedHeaders,
      body,
    });
  } catch (err) {
    throw new ApiClientError(
      err instanceof Error
        ? `Unable to reach AGROVERSE API (${err.message}). Ensure backend is running on ${API_BASE_URL}.`
        : "Network error reaching AGROVERSE API.",
      0,
      "NETWORK_UNREACHABLE",
      {},
      reqId
    );
  }

  if (res.status === 401 && auth && retryOn401) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      return apiFetch<T>(path, { ...options, retryOn401: false });
    }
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
      `HTTP_${res.status}`;
    const details =
      (nested.details as Record<string, unknown> | undefined) || {};

    throw new ApiClientError(message, res.status, code, details, responseReqId);
  }

  if (res.status === 204) {
    return undefined as T;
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
