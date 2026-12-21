import { useEffect, useState } from "react";
import { apiFetch } from "./api";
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
    const timer = window.setTimeout(() => {
      const locale = storedLocale() || detectLocale(navigator.languages);
      const cached = publicRead ? readPublicData(path, locale) : undefined;
      if (cached !== undefined) {
        setResult({ path, scope, attempt, data: cached as T });
        return;
      }
      const generation = publicCacheGeneration();
      apiFetch<T>(path, { auth: scope !== null, signal, ...(publicRead ? { credentials: "omit" as const } : {}) }).then(
        (data) => {
          if (signal.aborted) return;
          if (publicRead) storePublicData(path, data, generation, locale);
          setResult({ path, scope, attempt, data });
        },
        (error) => { if (!signal.aborted) setResult({ path, scope, attempt, error }); }
      );
    }, delay);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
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
