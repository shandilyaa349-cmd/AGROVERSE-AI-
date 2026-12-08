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
  const { isAuthenticated, user } = useAuth();
  const consent = useSyncExternalStore(
    subscribeConsent,
    getAnalyticsConsent,
    () => "unset" as const
  );
  const [requests, setRequests] = useState<PrivacyRequestOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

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
        body: JSON.stringify({ request_type: requestType }),
      });
      setNotice(
        requestType === "export"
          ? "Data export request submitted."
          : "Account deletion request submitted. Lawfully required trade & audit records may be retained in restricted form."
      );
      void loadRequests();
    } catch (err) {
      setError(err);
      setLoading(false);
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
      <div className="flex items-center gap-2 text-[#00d084]">
        <Shield className="h-6 w-6" />
        <h1 className="text-2xl font-bold text-white sm:text-3xl">
          Privacy, Consent & Account Data Rights
        </h1>
      </div>
      <p className="mt-2 text-sm text-slate-300">
        AGROVERSE AI minimizes personal contact exposure. Public profiles display only approved organizational fields. Private verification files, inquiries, and research leads stay scoped to your organization.
      </p>

      <section className="panel mt-6 p-5">
        <h2 className="text-base font-semibold text-white">
          Aggregate Analytics Consent
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          When enabled, AGROVERSE AI records non-PII aggregate events (`search_executed`, `shortlist_exported`, `rfq_created`, `quote_submitted`, `order_agreed`) without storing emails, phone numbers, names, or IP addresses.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span className="text-xs text-slate-300">
            Current preference:{" "}
            <strong className="uppercase text-[#00d084]">{consent}</strong>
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
        <h2 className="text-base font-semibold text-white">
          Lawful Retention & Deletion Scope
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-300">
          Upon an account deletion request, personal profile identifiers and private saved leads are queued for erasure, while agreed trade order records, audit logs, and compliance evidence subject to statutory export/tax retention obligations are retained strictly in restricted governance storage (`partially_retained`) rather than promised as instant erasure.
        </p>
      </section>

      <section className="panel mt-6 p-5">
        <h2 className="text-base font-semibold text-white">
          Your Data Export & Deletion Requests
        </h2>

        {!isAuthenticated ? (
          <div className="mt-3 text-xs text-slate-300">
            <p>Sign in to export your account records or submit a deletion request.</p>
            <Link href="/auth/login" className="btn-primary mt-3 inline-block px-4 py-2 text-xs">
              Sign In
            </Link>
          </div>
        ) : (
          <>
            <p className="mt-1 text-xs text-slate-400">
              Signed in as {user?.email}.
            </p>
            {notice && (
              <div className="mt-3 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-3 py-2 text-xs text-[#00d084]">
                {notice}
              </div>
            )}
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
                onClick={() => void submitPrivacyRequest("deletion")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
              >
                <Trash2 className="h-3.5 w-3.5" /> Request Account Deletion
              </button>
            </div>

            <div className="mt-5">
              {loading ? (
                <LoadingSkeleton rows={2} />
              ) : requests.length === 0 ? (
                <p className="text-xs text-slate-400">No privacy requests logged yet.</p>
              ) : (
                <div className="space-y-2">
                  {requests.map((r) => (
                    <div
                      key={r.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#25334d] bg-[#0a0f1e] px-3 py-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold uppercase text-white">
                          {r.request_type}
                        </span>
                        {r.retention_notice && (
                          <p className="mt-0.5 text-slate-400">{r.retention_notice}</p>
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
