"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ShieldAlert, CheckCircle2, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  AuditLogOut,
  CompanyPublicOut,
  ProductOut,
  VerificationRecordOut,
} from "@/lib/types";
import { ApprovalBadge, DemoBadge, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

interface ModerationQueueResponse {
  companies?: CompanyPublicOut[];
  products?: ProductOut[];
  verifications?: VerificationRecordOut[];
}

export default function AdminModerationPage() {
  const { isAuthenticated, role } = useAuth();
  const [queue, setQueue] = useState<ModerationQueueResponse>({});
  const [auditLogs, setAuditLogs] = useState<AuditLogOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadModeration = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [qRes, aRes] = await Promise.all([
        apiFetch<ModerationQueueResponse>("/admin/moderation/queue"),
        apiFetch<AuditLogOut[] | { items: AuditLogOut[] }>("/admin/audit-logs").catch(() => []),
      ]);
      setQueue(qRes || {});
      setAuditLogs(Array.isArray(aRes) ? aRes : aRes.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadModeration();
    });
    return () => {
      active = false;
    };
  }, [loadModeration]);

  const moderateCompany = async (id: string, status: "approved" | "suspended") => {
    try {
      await apiFetch(`/admin/moderation/companies/${id}`, {
        method: "POST",
        body: JSON.stringify({ status, notes: `Moderation decision: ${status}` }),
      });
      setNotice(`Company ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  const moderateProduct = async (id: string, status: "approved" | "rejected") => {
    try {
      await apiFetch(`/admin/moderation/products/${id}`, {
        method: "POST",
        body: JSON.stringify({ status, notes: `Product ${status}` }),
      });
      setNotice(`Product ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  const moderateVerification = async (id: string, status: "verified" | "rejected") => {
    try {
      await apiFetch(`/admin/moderation/verifications/${id}`, {
        method: "POST",
        body: JSON.stringify({
          status,
          verification_scope: "Agricultural Trade",
          source_url: "https://www.dgft.gov.in/",
          review_notes: `Registry check ${status}`,
        }),
      });
      setNotice(`Verification marked ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <ShieldAlert className="mx-auto h-10 w-10 text-[#f59e0b]" />
          <h1 className="mt-3 text-2xl font-bold text-white">Moderation & Governance</h1>
          <p className="mt-2 text-sm text-slate-300">
            Moderator or Admin authentication is required. Server endpoints deny anonymous and non-privileged requests.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white sm:text-3xl">
            <ShieldAlert className="h-6 w-6 text-[#f59e0b]" /> Moderation & Audit Governance
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Current role: <strong className="uppercase text-[#00d084]">{role}</strong>. All moderation actions are server-authorized.
          </p>
        </div>
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner
            error={error}
            onRetry={() => {
              setLoading(true);
              void loadModeration();
            }}
          />
        </div>
      ) : null}

      {loading ? (
        <div className="mt-6"><LoadingSkeleton rows={3} /></div>
      ) : (
        <div className="mt-6 space-y-6">
          <section className="panel p-5">
            <h2 className="text-base font-semibold text-white">
              Pending Companies ({queue.companies?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.companies || queue.companies.length === 0 ? (
                <EmptyState title="No pending companies" description="All submitted company profiles have been reviewed." />
              ) : (
                queue.companies.map((c) => (
                  <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs">
                    <div>
                      <span className="font-semibold text-white">{c.display_name}</span> ({c.country}){" "}
                      <DemoBadge isDemo={c.is_demo} /> <ApprovalBadge status={c.moderation_status} />
                    </div>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => void moderateCompany(c.id, "approved")} className="btn-primary inline-flex items-center gap-1 px-2.5 py-1 text-xs">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                      </button>
                      <button type="button" onClick={() => void moderateCompany(c.id, "suspended")} className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-2.5 py-1 text-xs text-rose-200">
                        <XCircle className="h-3.5 w-3.5" /> Suspend
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-base font-semibold text-white">
              Pending Products ({queue.products?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.products || queue.products.length === 0 ? (
                <p className="text-xs text-slate-400">No pending agricultural products.</p>
              ) : (
                queue.products.map((p) => (
                  <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs">
                    <div>
                      <span className="font-semibold text-white">{p.title}</span> · HS {p.hs_code} ({p.category_slug})
                    </div>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => void moderateProduct(p.id, "approved")} className="btn-primary px-2.5 py-1 text-xs">
                        Approve
                      </button>
                      <button type="button" onClick={() => void moderateProduct(p.id, "rejected")} className="rounded bg-rose-500/20 px-2.5 py-1 text-xs text-rose-200">
                        Reject
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-base font-semibold text-white">
              Pending Compliance Verifications ({queue.verifications?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.verifications || queue.verifications.length === 0 ? (
                <p className="text-xs text-slate-400">No pending verification records.</p>
              ) : (
                queue.verifications.map((v) => (
                  <div key={v.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs">
                    <div>
                      <span className="font-semibold text-white">{v.verification_type}</span> ({v.identifier_value}) ·{" "}
                      <VerificationBadge status={v.status} />
                    </div>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => void moderateVerification(v.id, "verified")} className="btn-primary px-2.5 py-1 text-xs">
                        Mark Verified
                      </button>
                      <button type="button" onClick={() => void moderateVerification(v.id, "rejected")} className="rounded bg-rose-500/20 px-2.5 py-1 text-xs text-rose-200">
                        Reject
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          {auditLogs.length > 0 && (
            <section className="panel p-5">
              <h2 className="text-base font-semibold text-white">Recent Redacted Audit Logs</h2>
              <div className="mt-3 space-y-1.5 font-mono text-[11px] text-slate-300">
                {auditLogs.slice(0, 15).map((log) => (
                  <div key={log.id} className="rounded bg-[#0a0f1e] px-3 py-1.5">
                    {log.action} · {log.resource_type} · req:{log.request_id || "—"}
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
