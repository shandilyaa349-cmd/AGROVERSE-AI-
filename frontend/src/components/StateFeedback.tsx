"use client";

import React from "react";
import { AlertCircle, Inbox, RefreshCw, WifiOff } from "lucide-react";
import { ApiClientError } from "@/lib/api";
import { isTemporaryConnectionError } from "@/lib/connection-recovery";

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
        <div key={idx} className="panel p-5">
          <div className="mb-3 h-4 w-1/3 animate-pulse rounded bg-line" aria-hidden="true" />
          <div className="mb-2 h-3 w-2/3 animate-pulse rounded bg-elevated" aria-hidden="true" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-elevated" aria-hidden="true" />
        </div>
      ))}
    </div>
  );
}

export function ListingGridSkeleton() {
  return (
    <div role="status" aria-live="polite" aria-label="Loading agricultural listings" className="listing-skeleton-grid">
      <span className="sr-only">Loading agricultural listings</span>
      {Array.from({ length: 3 }, (_, index) => (
        <div key={index} className="listing-skeleton" aria-hidden="true">
          <div className="listing-skeleton-photo" />
          <div className="listing-skeleton-lines"><span /><span /><span /></div>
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
    <div className="panel empty-state flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-leaf-line bg-leaf text-leaf-ink">
        <Inbox className="h-6 w-6" aria-hidden="true" />
      </div>
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-muted">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({
  error,
  onRetry,
  autoRetry = false,
}: {
  error: unknown;
  onRetry?: () => void;
  autoRetry?: boolean;
}) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  const code = error instanceof ApiClientError ? error.code : undefined;
  const reqId = error instanceof ApiClientError ? error.requestId : undefined;

  if (isTemporaryConnectionError(error)) {
    const serviceError = error instanceof ApiClientError && error.status >= 500;
    return (
      <div role="status" aria-live="polite" className="rounded-xl border border-line bg-canvas p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-line bg-elevated text-muted">
              <WifiOff className="h-5 w-5" />
            </span>
            <div>
              <p className="font-semibold text-ink">{serviceError ? "Service temporarily unavailable" : "Connection interrupted"}</p>
              <p className="mt-1 text-sm text-muted">
                {autoRetry ? "We’ll retry automatically. You can also try again now." : serviceError
                  ? "Please try again when the service is available."
                  : "Check your connection and try again when the service is available."}
              </p>
            </div>
          </div>
          {onRetry && <button type="button" onClick={onRetry} className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs">
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry now
          </button>}
        </div>
      </div>
    );
  }

  return (
    <div
      role="alert"
      className="feedback-error"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
          <div>
            <p className="font-medium text-danger">{message}</p>
            {(code || reqId) && (
              <p className="mt-1 break-words font-mono text-xs text-danger">
                {code ? `Code: ${code}` : ""}
                {code && reqId ? " · " : ""}
                {reqId ? `Request ID: ${reqId}` : ""}
              </p>
            )}
          </div>
        </div>
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="btn-secondary min-h-[44px] sm:min-h-[36px] inline-flex items-center gap-2 px-3 py-1.5 text-xs"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        ) : null}
      </div>
    </div>
  );
}
