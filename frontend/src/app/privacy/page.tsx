"use client";

import React, { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { Download, Shield, Trash2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { getAnalyticsConsent, setAnalyticsConsent } from "@/lib/analytics";
import type { PaginatedResponse, PrivacyRequestOut } from "@/lib/types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";

function subscribeConsent(cb: () => void) {
  window.addEventListener("agroverse-consent-change", cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener("agroverse-consent-change", cb);
    window.removeEventListener("storage", cb);
  };
}

export default function PrivacyPage() {
  const { isAuthenticated, loading: authLoading, user, logout } = useAuth();
  const consent = useSyncExternalStore(
    subscribeConsent,
    getAnalyticsConsent,
    () => "unset" as const
  );
  const [requests, setRequests] = useState<PrivacyRequestOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmDeletion, setConfirmDeletion] = useState(false);
  const [password, setPassword] = useState("");

  const loadRequests = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const res = await apiFetch<PaginatedResponse<PrivacyRequestOut> | PrivacyRequestOut[]>(
        "/privacy/requests"
      );
      setRequests(Array.isArray(res) ? res : res.items || []);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadRequests();
    });
    return () => {
      active = false;
    };
  }, [isAuthenticated, loadRequests]);

  const submitPrivacyRequest = async (requestType: "export" | "deletion") => {
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      await apiFetch("/privacy/requests", {
        method: "POST",
        body: JSON.stringify({ request_type: requestType, ...(requestType === "deletion" ? { password } : {}) }),
      });
      setNotice(
        requestType === "export"
          ? "Data export request submitted."
          : "Account deletion request submitted. Lawfully required trade & audit records may be retained in restricted form."
      );
      if (requestType === "deletion") {
        await logout();
        setConfirmDeletion(false);
        setLoading(false);
      } else {
        void loadRequests();
      }
    } catch (err) {
      setError(err);
      setLoading(false);
    } finally {
      if (requestType === "deletion") setPassword("");
    }
  };

  const handleDownloadExport = async () => {
    setError(null);
    try {
      const data = await apiFetch<Record<string, unknown>>("/privacy/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "agroverse-account-export.json";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
      <div className="flex items-center gap-2 text-brand">
        <Shield className="h-6 w-6" />
        <h1 className="text-2xl font-bold text-ink sm:text-3xl">
          Privacy, Consent & Account Data Rights
        </h1>
      </div>
      <p className="mt-2 text-sm text-muted">
        AGROVERSE AI minimizes personal contact exposure. Public profiles display only approved organizational fields. Private verification files, inquiries, and research leads stay scoped to your organization.
      </p>

      <section className="panel mt-6 p-5">
        <h2 className="text-base font-semibold text-ink">
          Aggregate Analytics Consent
        </h2>
        <p className="mt-1 text-xs text-muted">
          When enabled, AGROVERSE AI records non-PII aggregate events (`search_executed`, `shortlist_exported`, `rfq_created`, `quote_submitted`, `order_agreed`) without storing emails, phone numbers, names, or IP addresses.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span className="text-xs text-muted">
            Current preference:{" "}
            <strong className="uppercase text-brand">{consent}</strong>
          </span>
          <button
            type="button"
            onClick={() => setAnalyticsConsent("granted")}
            className="btn-primary px-3 py-1.5 text-xs"
          >
            Allow Aggregate Analytics
          </button>
          <button
            type="button"
            onClick={() => setAnalyticsConsent("denied")}
            className="btn-secondary px-3 py-1.5 text-xs"
          >
            Opt Out
          </button>
        </div>
      </section>

      <section className="panel mt-6 p-5">
        <h2 className="text-base font-semibold text-ink">
          Lawful Retention & Deletion Scope
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Deletion deactivates the account, removes active profile identifiers and deletes personal ASK conversations and saved agent memories. Trade records and audit logs may be retained for legal obligations. Other stored records and backups follow their applicable retention processes.
        </p>
      </section>

      <section className="panel mt-6 p-5">
        <h2 className="text-base font-semibold text-ink">
          Your Data Export & Deletion Requests
        </h2>
        {notice && <div role="status" className="mt-3 rounded-lg border border-line bg-leaf p-3 text-sm text-ink">{notice}</div>}

        {authLoading ? (
          <LoadingSkeleton rows={2} />
        ) : !isAuthenticated ? (
          <div className="mt-3 text-xs text-muted">
            <p>Sign in to export your account records or submit a deletion request.</p>
            <Link href="/auth/login" className="btn-primary mt-3 inline-block px-4 py-2 text-xs">
              Sign In
            </Link>
          </div>
        ) : (
          <>
            <p className="mt-1 text-xs text-muted">
              Signed in as {user?.email}.
            </p>
            {error ? <div className="mt-3"><ErrorBanner error={error} /></div> : null}

            <div className="mt-4 flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => void handleDownloadExport()}
                className="btn-primary inline-flex items-center gap-1.5 px-3.5 py-2 text-xs"
              >
                <Download className="h-3.5 w-3.5" /> Download Account JSON Export
              </button>
              <button
                type="button"
                onClick={() => void submitPrivacyRequest("export")}
                className="btn-secondary px-3.5 py-2 text-xs"
              >
                Log Formal Export Request
              </button>
              <button
                type="button"
                onClick={() => setConfirmDeletion(true)}
                className="inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-900/50"
              >
                <Trash2 className="h-3.5 w-3.5" /> Request Account Deletion
              </button>
            </div>
            {confirmDeletion && (
              <form className="mt-4 max-w-md space-y-3 rounded-lg border border-line bg-paper p-4"
                onSubmit={event => { event.preventDefault(); if (!loading) void submitPrivacyRequest("deletion"); }}>
                <p className="text-sm text-ink">Confirm your password to deactivate your account. Required trade records may be retained.</p>
                <label className="block text-sm text-ink">
                  Current password
                  <input type="password" autoComplete="current-password" required maxLength={128}
                    className="input-dark mt-1 w-full" value={password}
                    onChange={event => setPassword(event.target.value)} />
                </label>
                <div className="flex gap-2">
                  <button type="submit" disabled={loading || !password} className="btn-primary">Confirm deletion</button>
                  <button type="button" className="btn-secondary"
                    onClick={() => { setConfirmDeletion(false); setPassword(""); }}>Cancel</button>
                </div>
              </form>
            )}

            <div className="mt-5">
              {loading ? (
                <LoadingSkeleton rows={2} />
              ) : requests.length === 0 ? (
                <p className="text-xs text-muted">No privacy requests logged yet.</p>
              ) : (
                <div className="space-y-2">
                  {requests.map((r) => (
                    <div
                      key={r.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-3 py-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold uppercase text-ink">
                          {r.request_type}
                        </span>
                        {r.retention_notice && (
                          <p className="mt-0.5 text-muted">{r.retention_notice}</p>
                        )}
                      </div>
                      <StatusPill
                        label={r.status}
                        tone={r.status === "completed" ? "emerald" : "amber"}
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
