import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { useAuth } from "./auth";

// Do not send a guest request while the stored session is being restored.
export function useSessionData<T>(path: string | null) {
  const { loading, user, org, role } = useAuth();
  const scope = user ? JSON.stringify([user.id, org?.id, role]) : null;
  const result = useData<T>(loading ? null : path, 0, scope);
  return { ...result, loading: loading || result.loading };
}

export function usePublicData<T>(path: string | null, delay = 0) {
  return useData<T>(path, delay, null);
}

function useData<T>(path: string | null, delay: number, scope: string | null) {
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
      apiFetch<T>(path, { auth: scope !== null, signal }).then(
        (data) => { if (!signal.aborted) setResult({ path, scope, attempt, data }); },
        (error) => { if (!signal.aborted) setResult({ path, scope, attempt, error }); }
      );
    }, delay);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [path, delay, attempt, scope]);

  const current = result?.path === path && result.scope === scope && result.attempt === attempt ? result : null;
  return {
    data: current?.data,
    loading: !!path && !current,
    error: current?.error,
    retry: () => retry((n) => n + 1),
  };
}
