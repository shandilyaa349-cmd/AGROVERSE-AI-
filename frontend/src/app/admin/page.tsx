"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ShieldAlert, CheckCircle2, XCircle, ExternalLink, Download, Lock } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  AuditLogOut,
  CompanyPublicOut,
  ConnectorStatusOut,
  ProductOut,
  VerificationEvidenceOut,
  VerificationRecordOut,
  VerificationCheckOut,
} from "@/lib/types";
import { ApprovalBadge, DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { AdminOperations } from "@/components/AdminOperations";

interface ModerationQueueResponse {
  page?: number;
  has_more?: boolean;
  companies?: CompanyPublicOut[];
  products?: ProductOut[];
  verifications?: VerificationRecordOut[];
  quality_reviews?: { id: string; target_type: string; target_id: string; target_name?: string | null; reason: string; status: string; created_at: string }[];
}

export default function AdminModerationPage() {
  const { isAuthenticated, loading: authLoading, role } = useAuth();
  const [queue, setQueue] = useState<ModerationQueueResponse>({});
  const [queuePage, setQueuePage] = useState(1);
  const [connectors, setConnectors] = useState<ConnectorStatusOut[]>([]);
  const [connectorError, setConnectorError] = useState<unknown>(null);
  const [evidenceMap, setEvidenceMap] = useState<Record<string, VerificationEvidenceOut[]>>({});
  const [checkResultMap, setCheckResultMap] = useState<Record<string, VerificationCheckOut>>({});
  const [checkingId, setCheckingId] = useState<string | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [publicSources, setPublicSources] = useState<Record<string, string>>({});

  const loadModeration = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated || (role !== "admin" && role !== "moderator")) {
      setLoading(false);
      return;
    }
    try {
      const [qRes, aRes, cRes] = await Promise.allSettled([
        apiFetch<ModerationQueueResponse>(`/admin/moderation/queue?page=${queuePage}`),
        apiFetch<AuditLogOut[] | { items: AuditLogOut[] }>("/admin/audit-logs"),
        apiFetch<ConnectorStatusOut[]>("/verifications/connectors/status"),
      ]);
      if (qRes.status === "rejected") throw qRes.reason;
      if (aRes.status === "rejected") throw aRes.reason;
      const moderationQueue = qRes.value || {};
      setQueue(moderationQueue);
      setAuditLogs(Array.isArray(aRes.value) ? aRes.value : aRes.value.items || []);
      if (cRes.status === "fulfilled") {
        setConnectors(Array.isArray(cRes.value) ? cRes.value : []);
        setConnectorError(null);
      } else {
        setConnectorError(cRes.reason);
      }

      const verifications = moderationQueue.verifications || [];
      if (verifications.length > 0) {
        const evEntries = await Promise.all(
          verifications.map(async (v) => {
            try {
              const ev = await apiFetch<VerificationEvidenceOut[]>(`/verifications/${v.id}/evidence`);
              return [v.id, Array.isArray(ev) ? ev : []] as const;
            } catch {
              return [v.id, []] as const;
            }
          })
        );
        setEvidenceMap(Object.fromEntries(evEntries));
      } else {
        setEvidenceMap({});
      }
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, authLoading, role, queuePage]);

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
    if ((reviewNotes[id] || "").trim().length < 3) {
      setError(new Error("Enter a review reason before changing a company.")); return;
    }
    if (!window.confirm(`Confirm company ${status}?`)) return;
    try {
      await apiFetch(`/admin/moderation/companies/${id}`, {
        method: "POST",
        body: JSON.stringify({ status, notes: reviewNotes[id].trim() }),
      });
      setNotice(`Company ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  const moderateProduct = async (id: string, status: "approved" | "rejected") => {
    if ((reviewNotes[id] || "").trim().length < 3) {
      setError(new Error("Enter a review reason before changing a listing.")); return;
    }
    if (!window.confirm(`Confirm listing ${status}?`)) return;
    try {
      await apiFetch(`/admin/moderation/products/${id}`, {
        method: "POST",
        body: JSON.stringify({ status, notes: reviewNotes[id].trim() }),
      });
      setNotice(`Product ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  const moderateVerification = async (
    v: VerificationRecordOut,
    status: "verified" | "rejected" | "needs_clarification",
    portalUrl?: string | null
  ) => {
    if ((reviewNotes[v.id] || "").trim().length < 3) {
      setError(new Error("Enter a review reason before recording a decision."));
      return;
    }
    if (!window.confirm(`Confirm verification decision: ${status}?`)) return;
    try {
      await apiFetch(`/admin/moderation/verifications/${v.id}`, {
        method: "POST",
        body: JSON.stringify({
          status,
          verification_scope: v.verification_scope || "Agricultural Trade",
          source_url: v.source_url || portalUrl || null,
          review_notes: reviewNotes[v.id].trim(),
          public_source_url: publicSources[v.id]?.trim() || null,
        }),
      });
      setNotice(`Verification marked ${status}.`);
      void loadModeration();
    } catch (err) {
      setError(err);
    }
  };

  const decideQuality = async (id: string, status: "approved" | "rejected" | "pending") => {
    if ((reviewNotes[id] || "").trim().length < 3) {
      setError(new Error("Enter a review reason before recording a decision."));
      return;
    }
    if (!window.confirm(`Confirm marketplace review: ${status}?`)) return;
    try {
      await apiFetch(`/admin/moderation/quality/${id}`, {
        method: "POST", body: JSON.stringify({ status, notes: reviewNotes[id].trim() }),
      });
      setNotice("Quality review recorded.");
      void loadModeration();
    } catch (err) { setError(err); }
  };

  const runVerificationCheck = async (id: string) => {
    setCheckingId(id);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<VerificationCheckOut>(`/verifications/${id}/check`, {
        method: "POST",
      });
      setCheckResultMap((prev) => ({ ...prev, [id]: res }));
      setNotice(res.message);
      void loadModeration();
    } catch (err) {
      setError(err);
    } finally {
      setCheckingId(null);
    }
  };

  const handleDownloadEvidence = async (
    verificationId: string,
    evidenceId: string,
    filename: string
  ) => {
    setError(null);
    try {
      const tokenRes = await apiFetch<{ download_url: string; download_token: string }>(
        `/verifications/${verificationId}/evidence/${evidenceId}/download-token`
      );
      const file = await apiFetch<Blob>(tokenRes.download_url, { responseType: "blob" });
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err);
    }
  };

  if (authLoading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>

    );
  }

  if (!isAuthenticated || (role !== "admin" && role !== "moderator")) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <ShieldAlert className="mx-auto h-10 w-10 text-warning" />
          <h1 className="mt-3 text-2xl font-bold text-ink">Moderation & Governance</h1>
          <p className="mt-2 text-sm text-muted">
            Moderator or Admin authentication is required. Server endpoints deny anonymous and non-privileged requests.
          </p>
          {!isAuthenticated && <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>}
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-ink sm:text-3xl">
            <ShieldAlert className="h-6 w-6 text-warning" /> Moderation & Audit Governance
          </h1>
          <p className="mt-1 text-xs text-muted">
            Current role: <strong className="uppercase text-brand">{role}</strong>. All moderation actions are server-authorized.
          </p>
        </div>
      </div>

      {role === "admin" && <><Link href="/admin/support" className="btn-secondary">Review support requests</Link>
        <Link href="/admin/ai-quality" className="btn-secondary">AI quality monitoring</Link><AdminOperations /></>}

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-brand">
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
        <div className="mt-6 space-y-6" id="moderation">
          <nav aria-label="Moderation queue pages" className="flex items-center gap-3 text-sm">
            <button className="btn-secondary px-3 py-2" disabled={queuePage <= 1} onClick={() => setQueuePage(p => p - 1)}>Previous</button>
            <span>Queue page {queuePage}</span>
            <button className="btn-secondary px-3 py-2" disabled={!queue.has_more} onClick={() => setQueuePage(p => p + 1)}>Next</button>
          </nav>
          <section className="panel p-5">
            <h2 className="text-base font-semibold text-ink">
              Pending Companies ({queue.companies?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.companies || queue.companies.length === 0 ? (
                <EmptyState title="No pending companies" description="All submitted company profiles have been reviewed." />
              ) : (
                queue.companies.map((c) => (
                  <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas p-3 text-xs">
                    <div>
                      <span className="font-semibold text-ink">{c.display_name}</span> ({c.country}){" "}
                      <DemoBadge isDemo={c.is_demo} /> <ApprovalBadge status={c.moderation_status} />
                      <label className="mt-2 block text-muted">Review reason
                        <input className="input mt-1" value={reviewNotes[c.id] || ""} maxLength={1000}
                          onChange={e => setReviewNotes(p => ({ ...p, [c.id]: e.target.value }))} />
                      </label>
                    </div>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => void moderateCompany(c.id, "approved")} className="btn-primary inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                      </button>
                      <button type="button" onClick={() => void moderateCompany(c.id, "suspended")} className="inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1 text-xs font-medium text-rose-200 hover:bg-rose-900/50">
                        <XCircle className="h-3.5 w-3.5" /> Suspend
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-base font-semibold text-ink">
              Pending Products ({queue.products?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.products || queue.products.length === 0 ? (
                <p className="text-xs text-muted">No pending agricultural products.</p>
              ) : (
                queue.products.map((p) => (
                  <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas p-3 text-xs">
                    <div>
                      <span className="font-semibold text-ink">{p.title}</span> · HS {p.hs_code} ({p.category_slug})
                      <label className="mt-2 block text-muted">Review reason
                        <input className="input mt-1" value={reviewNotes[p.id] || ""} maxLength={1000}
                          onChange={e => setReviewNotes(prev => ({ ...prev, [p.id]: e.target.value }))} />
                      </label>
                    </div>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => void moderateProduct(p.id, "approved")} className="btn-primary min-h-[44px] sm:min-h-[32px] px-2.5 py-1 text-xs">
                        Approve
                      </button>
                      <button type="button" onClick={() => void moderateProduct(p.id, "rejected")} className="min-h-[44px] sm:min-h-[32px] rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1 text-xs font-medium text-rose-200 hover:bg-rose-900/50">
                        Reject
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-base font-semibold text-ink">
              Authorized Registry Connectors (DGFT IEC · GSTIN · APEDA e-RCMC)
            </h2>
            <p className="mt-1 text-xs text-muted">
              Connector availability and official verification portals. Unconfigured connectors report Unavailable cleanly and never fabricate verification.
            </p>
            {connectorError ? (
              <div className="mt-3">
                <ErrorBanner error={connectorError} onRetry={() => void loadModeration()} />
              </div>
            ) : connectors.length === 0 ? (
              <p className="mt-3 text-xs text-muted">No connector status metadata returned.</p>
            ) : (
              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                {connectors.map((conn) => (
                  <div key={conn.verification_type} className="rounded-lg border border-line bg-canvas p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-ink">{conn.label}</span>
                      {conn.configured && conn.status === "available" ? (
                        <StatusPill label="Available" tone="emerald" />
                      ) : (
                        <VerificationBadge status="unavailable" />
                      )}
                    </div>
                    {conn.reason && <p className="mt-1.5 text-[11px] text-muted">{conn.reason}</p>}
                    <p className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[10px] text-muted">
                      <span>Checked: {new Date(conn.checked_at).toLocaleString()}</span>
                      <a
                        href={conn.official_portal_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-brand hover:underline"
                      >
                        Official Portal <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="panel p-5">
            <h2 className="text-base font-semibold text-ink">
              Pending Compliance Verifications ({queue.verifications?.length || 0})
            </h2>
            <div className="mt-3 space-y-2.5">
              {!queue.verifications || queue.verifications.length === 0 ? (
                <p className="text-xs text-muted">No pending verification records.</p>
              ) : (
                queue.verifications.map((v) => {
                  const evList = evidenceMap[v.id] || [];
                  const matchedConn = connectors.find((c) => c.verification_type === v.verification_type);
                  const portalUrl = checkResultMap[v.id]?.official_portal_url || v.source_url || matchedConn?.official_portal_url;
                  const latestCheck = checkResultMap[v.id];
                  return (
                  <div key={v.id} className="rounded-lg border border-line bg-canvas p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-ink">{v.verification_type}</span> ({v.identifier_value}) ·{" "}
                        <VerificationBadge status={v.status} scope="Review" />{" "}
                        <VerificationBadge status={v.external_status || "unverified"} scope="External" />
                        <p className="mt-1 text-[11px] text-muted">
                          Source: {v.source_name} · Scope: {v.verification_scope} · Evidence files: {evList.length}
                          {portalUrl && (
                            <>
                              {" · "}
                              <a
                                href={portalUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-brand hover:underline"
                              >
                                Official Portal <ExternalLink className="h-3 w-3" aria-hidden="true" />
                              </a>
                            </>
                          )}
                        </p>
                        <p className="mt-0.5 text-[11px] text-muted">
                          {v.verified_at ? `Verified: ${new Date(v.verified_at).toLocaleString()}` : "Not verified"}
                          {v.checked_at ? ` · Checked: ${new Date(v.checked_at).toLocaleString()}` : ""}
                          {v.created_at ? ` · Submitted: ${new Date(v.created_at).toLocaleString()}` : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={checkingId === v.id}
                          onClick={() => void runVerificationCheck(v.id)}
                          className="btn-secondary min-h-[44px] sm:min-h-[32px] px-2.5 py-1 text-xs disabled:opacity-50"
                        >
                          {checkingId === v.id ? "Checking…" : "Run Connector Check"}
                        </button>
                        <button type="button" onClick={() => void moderateVerification(v, "verified", portalUrl)} className="btn-primary min-h-[44px] sm:min-h-[32px] px-2.5 py-1 text-xs">
                          Mark Verified
                        </button>
                        <button type="button" onClick={() => void moderateVerification(v, "rejected", portalUrl)} className="min-h-[44px] sm:min-h-[32px] rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1 text-xs font-medium text-rose-200 hover:bg-rose-900/50">
                          Reject
                        </button>
                      </div>
                    </div>
                    <div className="mt-3 grid gap-2 sm:grid-cols-2">
                      <label className="text-xs text-muted">Review reason
                        <input className="input mt-1 w-full" value={reviewNotes[v.id] || ""}
                          onChange={e => setReviewNotes(prev => ({ ...prev, [v.id]: e.target.value }))}
                          placeholder="Describe the evidence checked" maxLength={2000} />
                      </label>
                      <label className="text-xs text-muted">Public source URL (optional)
                        <input className="input mt-1 w-full" type="url" value={publicSources[v.id] || ""}
                          onChange={e => setPublicSources(prev => ({ ...prev, [v.id]: e.target.value }))}
                          placeholder="https://registry.example" maxLength={300} />
                      </label>
                    </div>
                    <button type="button" className="btn-secondary mt-2 px-3 py-2 text-xs"
                      onClick={() => void moderateVerification(v, "needs_clarification", portalUrl)}>
                      Request clarification
                    </button>
                    {latestCheck && (
                      <p className="mt-2 rounded border border-line bg-paper p-2 text-[11px] text-muted">
                        <strong className="text-ink">Latest Check:</strong> {latestCheck.message} ({new Date(latestCheck.checked_at).toLocaleString()})
                      </p>
                    )}
                    {evList.length > 0 && (
                      <div className="mt-2.5 border-t border-line pt-2">
                        <p className="mb-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-ink">
                          <Lock className="h-3 w-3 text-brand" aria-hidden="true" />
                          Submitted Private Evidence ({evList.length})
                        </p>
                        <ul className="space-y-1">
                          {evList.map((doc) => (
                            <li key={doc.id} className="flex items-center justify-between gap-2 rounded border border-line bg-paper px-2.5 py-1.5">
                              <span className="truncate text-ink">{doc.evidence_label}</span>
                              <button
                                type="button"
                                onClick={() => void handleDownloadEvidence(v.id, doc.id, doc.evidence_label)}
                                className="btn-secondary inline-flex min-h-[36px] sm:min-h-[28px] items-center gap-1 px-2 py-0.5 text-[11px]"
                              >
                                <Download className="h-3 w-3" aria-hidden="true" /> Inspect / Download
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                  );
                })
              )}
            </div>
          </section>

          <section className="panel space-y-3 p-5">
            <h2 className="text-base font-semibold text-ink">Marketplace quality reviews</h2>
            <p className="text-xs text-muted">Flags are suggestions for review. Decisions close or return a case without changing the listing.</p>
            {!queue.quality_reviews?.length && <p className="text-sm text-muted">No open quality cases.</p>}
            {queue.quality_reviews?.map(item => (
              <article key={item.id} className="rounded-lg border border-line bg-canvas p-3">
                <p className="font-medium text-ink"><Link className="text-brand underline"
                  href={`/${item.target_type === "company" ? "companies" : "products"}/${item.target_id}`}>{item.target_name || item.target_id}</Link> · {item.target_type}</p>
                <p className="mt-1 text-xs text-muted">{item.reason} · {new Date(item.created_at).toLocaleDateString()}</p>
                <label className="mt-2 block text-xs text-muted">Decision reason
                  <input className="input mt-1 w-full" value={reviewNotes[item.id] || ""}
                    onChange={e => setReviewNotes(prev => ({ ...prev, [item.id]: e.target.value }))} maxLength={1000} />
                </label>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button className="btn-secondary px-3 py-2 text-xs" onClick={() => void decideQuality(item.id, "approved")}>Resolve</button>
                  <button className="btn-secondary px-3 py-2 text-xs" onClick={() => void decideQuality(item.id, "rejected")}>Dismiss</button>
                  <button className="btn-secondary px-3 py-2 text-xs" onClick={() => void decideQuality(item.id, "pending")}>Request clarification</button>
                </div>
              </article>
            ))}
          </section>
          {auditLogs.length > 0 && (
            <section className="panel p-5">
              <h2 className="text-base font-semibold text-ink">Recent Redacted Audit Logs</h2>
              <div className="mt-3 space-y-1.5 font-mono text-[11px] text-muted">
                {auditLogs.slice(0, 15).map((log) => (
                  <div key={log.id} className="rounded bg-canvas px-3 py-1.5">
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
