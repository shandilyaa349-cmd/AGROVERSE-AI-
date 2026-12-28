"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity, CheckCircle2, AlertTriangle, RefreshCw } from "lucide-react";
import { API_BASE_URL } from "@/lib/constants";

interface StatusPayload {
  status: string;
  service: string;
  environment: string;
  components: {
    api: string;
    database: string;
    schema: string;
    cache: string;
  };
  checked_at: string;
}

const LABELS: Record<string, string> = {
  api: "API Server",
  database: "Primary Database",
  schema: "Schema Revision",
  cache: "Redis Cache",
};

function badgeClass(value: string): string {
  if (value === "operational" || value === "current" || value === "connected") {
    return "bg-emerald-50 text-emerald-800 border-emerald-200";
  }
  if (value === "disabled") {
    return "bg-slate-50 text-slate-700 border-slate-200";
  }
  return "bg-amber-50 text-amber-800 border-amber-200";
}

export default function StatusPage() {
  const [data, setData] = useState<StatusPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/status`, { cache: "no-store" });
      if (!res.ok) throw new Error(`Status endpoint returned ${res.status}`);
      setData((await res.json()) as StatusPayload);
    } catch {
      setError("Unable to reach the status endpoint right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE_URL}/status`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(`Status endpoint returned ${res.status}`);
        return (await res.json()) as StatusPayload;
      })
      .then((payload) => {
        if (active) {
          setData(payload);
          setError(null);
        }
      })
      .catch(() => {
        if (active) setError("Unable to reach the status endpoint right now.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const ok = data?.status === "operational";

  return (
    <section className="mx-auto max-w-3xl px-4 py-12 sm:px-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-widest text-brand">
            <Activity className="h-3.5 w-3.5" aria-hidden="true" /> System status
          </p>
          <h1 className="mt-1 text-3xl font-semibold text-ink">AGROVERSE AI Availability</h1>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="btn-secondary inline-flex items-center gap-2"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      <div className="mt-6 rounded-2xl border border-line bg-paper p-6">
        {error ? (
          <div className="flex items-center gap-3 text-amber-800" role="alert">
            <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" />
            <p className="text-sm font-medium">{error}</p>
          </div>
        ) : data ? (
          <>
            <div className="flex items-center gap-3">
              {ok ? (
                <CheckCircle2 className="h-6 w-6 text-emerald-700" aria-hidden="true" />
              ) : (
                <AlertTriangle className="h-6 w-6 text-amber-700" aria-hidden="true" />
              )}
              <div>
                <p className="text-lg font-semibold text-ink">
                  {ok ? "All core systems operational" : "Degraded service detected"}
                </p>
                <p className="text-xs text-muted">
                  Last checked: {new Date(data.checked_at).toLocaleString()}
                </p>
              </div>
            </div>

            <ul className="mt-6 divide-y divide-line">
              {Object.entries(data.components).map(([key, value]) => (
                <li key={key} className="flex items-center justify-between py-3">
                  <span className="text-sm font-medium text-ink">{LABELS[key] ?? key}</span>
                  <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${badgeClass(value)}`}>
                    {value}
                  </span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-sm text-muted">Checking service status…</p>
        )}
      </div>
    </section>
  );
}
