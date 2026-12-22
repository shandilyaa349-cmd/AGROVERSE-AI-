import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { isTemporaryConnectionError } from "./connection-recovery";
import { useAuth } from "./auth";
import { invalidatePublicData, publicCacheGeneration, readPublicData, storePublicData } from "./public-data-cache";
import { detectLocale, storedLocale } from "./i18n";

// Do not send a guest request while the stored session is being restored.
export function useSessionData<T>(path: string | null) {
  const { loading, user, org, role } = useAuth();
  const scope = user ? JSON.stringify([user.id, org?.id, role]) : null;
  const result = useData<T>(loading ? null : path, 0, scope);
  return { ...result, loading: loading || result.loading };
}

export function usePublicData<T>(path: string | null, delay = 0) {
  return useData<T>(path, delay, null, true);
}

function useData<T>(path: string | null, delay: number, scope: string | null, publicRead = false) {
  const [attempt, retry] = useState(0);
  const [result, setResult] = useState<{
    path: string;
    scope: string | null;
    attempt: number;
    data?: T;
    error?: unknown;
  } | null>(null);

  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number | undefined;
    let running = false;
    let interrupted = false;
    let failures = 0;
    const schedule = (wait: number): void => {
      window.clearTimeout(timer);
      timer = window.setTimeout(load, wait);
    };
    const load = async (): Promise<void> => {
      if (signal.aborted || running) return;
      const locale = storedLocale() || detectLocale(navigator.languages);
      const cached = publicRead && !interrupted ? readPublicData(path, locale) : undefined;
      if (cached !== undefined) {
        setResult({ path, scope, attempt, data: cached as T });
        return;
      }
      const generation = publicCacheGeneration();
      running = true;
      try {
        const data = await apiFetch<T>(path, { auth: scope !== null, signal, ...(publicRead ? { credentials: "omit" as const } : {}) });
        if (signal.aborted) return;
        interrupted = false;
        failures = 0;
        if (publicRead) storePublicData(path, data, generation, locale);
        setResult({ path, scope, attempt, data });
      } catch (error) {
        if (signal.aborted) return;
        setResult({ path, scope, attempt, error });
        interrupted = isTemporaryConnectionError(error);
        if (interrupted) {
          failures += 1;
          // Two quick retries, then a quiet periodic check until the connection returns.
          schedule(navigator.onLine === false ? 30000 : failures <= 2 ? 1000 * failures : 30000);
        }
      } finally {
        running = false;
      }
    };
    const reconnect = () => {
      if (interrupted && !running && navigator.onLine !== false && document.visibilityState === "visible") schedule(0);
    };
    schedule(delay);
    window.addEventListener("online", reconnect);
    window.addEventListener("focus", reconnect);
    document.addEventListener("visibilitychange", reconnect);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
      window.removeEventListener("online", reconnect);
      window.removeEventListener("focus", reconnect);
      document.removeEventListener("visibilitychange", reconnect);
    };
  }, [path, delay, attempt, scope, publicRead]);

  const current = result?.path === path && result.scope === scope && result.attempt === attempt ? result : null;
  return {
    data: current?.data,
    loading: !!path && !current,
    error: current?.error,
    retry: () => {
      if (publicRead) invalidatePublicData();
      retry((n) => n + 1);
    },
  };
}
