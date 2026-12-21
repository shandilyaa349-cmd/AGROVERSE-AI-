import * as SecureStore from "expo-secure-store";
import { ApiError, origin, request, type RequestOptions } from "./http";
import type { Session } from "./types";
import { removeLocalDraft } from "./localDraft";
const KEY = "agroverse.refresh.v1";
const storageOptions = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };
let current: Session | null = null;
let generation = 0;
let refreshTask: Promise<Session | null> | null = null;
let storageQueue: Promise<unknown> = Promise.resolve();
const listeners = new Set<(session: Session | null) => void>();
function store(action: () => Promise<unknown>) {
  const task = storageQueue.then(action, action);
  storageQueue = task.catch(() => undefined);
  return task;
}
function notify() { listeners.forEach(fn => fn(current)); }
export function subscribeSession(fn: (session: Session | null) => void) {
  listeners.add(fn); return () => { listeners.delete(fn); };
}
export async function setSession(session: Session) {
  generation++;
  await store(() => SecureStore.setItemAsync(KEY, session.refresh_token, storageOptions));
  current = session; notify();
}
export async function clearSession() {
  const previous = current;
  generation++; current = null; refreshTask = null; notify();
  await removeLocalDraft(previous).catch(() => undefined);
  await store(() => SecureStore.deleteItemAsync(KEY));
}
export async function restoreSession() {
  const refresh = await SecureStore.getItemAsync(KEY);
  if (!refresh) return null;
  const session = await refreshSession(refresh);
  if (!session) return null;
  const me = await request<Pick<Session, "user" | "org">>("/api/v1/auth/me", { token: session.access_token });
  if (current === session) { current = { ...session, ...me }; notify(); }
  return current;
}
async function refreshSession(refresh?: string): Promise<Session | null> {
  if (refreshTask) return refreshTask;
  const token = refresh || current?.refresh_token;
  if (!token) return null;
  const version = generation;
  const task = (async () => {
    try {
      const result = await request<Session>("/api/v1/auth/refresh", { method: "POST", body: { refresh_token: token } });
      if (version !== generation) return null;
      await store(() => SecureStore.setItemAsync(KEY, result.refresh_token, storageOptions));
      if (version !== generation) return null;
      current = { ...current, ...result }; notify(); return current;
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        if (version === generation) await clearSession();
        return null;
      }
      throw error;
    }
  })();
  refreshTask = task;
  try { return await task; } finally { if (refreshTask === task) refreshTask = null; }
}
export async function api<T>(path: string, options: Omit<RequestOptions, "token"> = {}): Promise<T> {
  const used = current;
  if (!used) throw new ApiError(401, "Sign in to continue.");
  try { return await request<T>(path, { ...options, token: used.access_token }); }
  catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    const next = current && current !== used ? current : await refreshSession();
    if (!next) throw new ApiError(401, "Your session expired. Sign in again.");
    return request<T>(path, { ...options, token: next.access_token });
  }
}
// Only use for endpoints that explicitly support anonymous access.
export function publicApi<T>(path: string): Promise<T> {
  return current ? api<T>(path) : request<T>(path);
}
export async function logout() {
  const token = current?.refresh_token;
  const pending = token ? request("/api/v1/auth/logout", { method: "POST", body: { refresh_token: token } }).catch(() => undefined) : Promise.resolve();
  await clearSession();
  await pending;
}
export async function uploadWithProgress<T>(path: string, body: FormData, progress: (percent: number) => void): Promise<T> {
  if (!path.startsWith("/api/") || path.startsWith("//")) throw new Error("Invalid API path.");
  const send = (token: string) => new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", origin + path);
    xhr.setRequestHeader("Authorization", "Bearer " + token);
    xhr.setRequestHeader("Accept", "application/json");
    xhr.timeout = 60000;
    xhr.upload.onprogress = e => { if (e.lengthComputable) progress(Math.round(e.loaded * 100 / e.total)); };
    xhr.onerror = () => reject(new Error("Upload failed. Check your connection."));
    xhr.ontimeout = () => reject(new Error("Upload timed out."));
    xhr.onload = () => {
      let data: any = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* Empty response. */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else reject(new ApiError(xhr.status, typeof data?.detail === "string" ? data.detail : "Upload failed."));
    };
    xhr.send(body);
  });
  const used = current;
  if (!used) throw new ApiError(401, "Sign in to continue.");
  try { return await send(used.access_token); }
  catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401) throw e;
    const next = current && current !== used ? current : await refreshSession();
    if (!next) throw new ApiError(401, "Your session expired.");
    return send(next.access_token);
  }
}
