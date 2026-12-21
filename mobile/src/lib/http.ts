import { safeOrigin } from "./core.ts";
const configured = process.env.EXPO_PUBLIC_API_ORIGIN;
if (!configured && !__DEV__) throw new Error("EXPO_PUBLIC_API_ORIGIN is required for a release or preview build.");
export const origin = safeOrigin(configured || "http://10.0.2.2:8001", __DEV__);
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.name = "ApiError"; this.status = status; }
}
export type RequestOptions = { method?: string; body?: unknown; token?: string; signal?: AbortSignal; headers?: Record<string, string> };
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  if (!path.startsWith("/api/") || path.startsWith("//")) throw new Error("Invalid API path.");
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (options.signal?.aborted) abort();
  options.signal?.addEventListener("abort", abort);
  const timeout = setTimeout(abort, 30000);
  const multipart = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (options.token) headers.Authorization = "Bearer " + options.token;
  if (options.body !== undefined && !multipart) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(origin + path, { method: options.method || "GET", headers,
      body: options.body === undefined ? undefined : multipart ? options.body as FormData : JSON.stringify(options.body),
      signal: controller.signal });
    if (response.status === 204) return undefined as T;
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : response.status === 422 ? "Check the entered information." : "Request failed.";
      throw new ApiError(response.status, detail);
    }
    return data as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (controller.signal.aborted) throw new Error("Request canceled or timed out.");
    throw new Error("Cannot reach AGROVERSE. Check your connection and API address.");
  } finally {
    clearTimeout(timeout);
    options.signal?.removeEventListener("abort", abort);
  }
}
