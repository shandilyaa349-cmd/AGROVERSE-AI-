"use client";

import React from "react";
import { AlertCircle, Inbox, RefreshCw } from "lucide-react";
import { ApiClientError } from "@/lib/api";

export function LoadingSkeleton({
  rows = 3,
  label = "Loading…",
}: {
  rows?: number;
  label?: string;
}) {
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="panel p-5"
        >
          <div className="mb-3 h-4 w-1/3 rounded bg-slate-700/70" aria-hidden="true" />
          <div className="mb-2 h-3 w-2/3 rounded bg-slate-800" aria-hidden="true" />
          <div className="h-3 w-1/2 rounded bg-slate-800" aria-hidden="true" />
        </div>
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="panel flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-[#1b273d] text-[#00d084]">
        <Inbox className="h-6 w-6" aria-hidden="true" />
      </div>
      <h3 className="text-base font-semibold text-white">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-400">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  if (!error) return null;
  const message =
    error instanceof Error ? error.message : String(error);
  const code = error instanceof ApiClientError ? error.code : undefined;
  const reqId = error instanceof ApiClientError ? error.requestId : undefined;

  return (
    <div
      role="alert"
      className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-4 text-sm text-rose-100"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
          <div>
            <p className="font-medium text-rose-100">{message}</p>
            {(code || reqId) && (
              <p className="mt-1 font-mono text-xs text-rose-300/80">
                {code ? `Code: ${code}` : ""}{code && reqId ? " · " : ""}
                {reqId ? `Request ID: ${reqId}` : ""}
              </p>
            )}
          </div>
        </div>
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        ) : null}
      </div>
    </div>
  );
}
