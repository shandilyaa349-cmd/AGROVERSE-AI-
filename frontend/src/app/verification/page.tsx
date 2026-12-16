"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FileCheck2, Lock, Upload, Download, ExternalLink } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  ConnectorStatusOut,
  PaginatedResponse,
  VerificationCheckOut,
  VerificationEvidenceOut,
  VerificationRecordOut,
} from "@/lib/types";
import { StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

const REGISTRIES = [
  {
    value: "IEC_DGFT",
    label: "IEC / DGFT (India Import-Export Code)",
    defaultSource: "DGFT India",
    defaultUrl: "https://www.dgft.gov.in/",
  },
  {
    value: "GSTIN",
    label: "GSTIN (India GST Registration)",
    defaultSource: "GSTN India",
    defaultUrl: "https://services.gst.gov.in/",
  },
  {
    value: "APEDA_ERCMC",
    label: "APEDA e-RCMC",
    defaultSource: "APEDA India",
    defaultUrl: "https://apeda.gov.in/",
  },
  {
    value: "PHYTOSANITARY",
    label: "Phytosanitary Authority",
    defaultSource: "National Plant Protection Organization",
    defaultUrl: "https://www.ippc.int/",
  },
  {
    value: "BUSINESS_REGISTRY",
    label: "National Business Registry",
    defaultSource: "National Business Registry",
    defaultUrl: "",
  },
];

export default function VerificationPage() {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [records, setRecords] = useState<VerificationRecordOut[]>([]);
  const [connectors, setConnectors] = useState<ConnectorStatusOut[]>([]);
  const [connectorError, setConnectorError] = useState<unknown>(null);
  const [checkResultMap, setCheckResultMap] = useState<Record<string, VerificationCheckOut>>({});
  const [checkingId, setCheckingId] = useState<string | null>(null);
  const [evidenceMap, setEvidenceMap] = useState<Record<string, VerificationEvidenceOut[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [verificationType, setVerificationType] = useState("IEC_DGFT");
  const [identifierValue, setIdentifierValue] = useState("");
  const [sourceName, setSourceName] = useState("DGFT India");
  const [sourceUrl, setSourceUrl] = useState("https://www.dgft.gov.in/");
  const [verificationScope, setVerificationScope] = useState("Agricultural Commodity Export");

  const loadRecords = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [recordsResult, connectorResult] = await Promise.allSettled([
        apiFetch<PaginatedResponse<VerificationRecordOut> | VerificationRecordOut[]>("/verifications"),
        apiFetch<ConnectorStatusOut[]>("/verifications/connectors/status"),
      ]);
      if (recordsResult.status === "rejected") {
        throw recordsResult.reason;
      }
      const res = recordsResult.value;
      const list = Array.isArray(res) ? res : res.items || [];
      setRecords(list);
      if (connectorResult.status === "fulfilled") {
        setConnectors(Array.isArray(connectorResult.value) ? connectorResult.value : []);
        setConnectorError(null);
      } else {
        setConnectorError(connectorResult.reason);
      }
      const entries = await Promise.all(
        list.map(async (r) => {
          const ev = await apiFetch<VerificationEvidenceOut[]>(
            `/verifications/${r.id}/evidence`
          );
          return [r.id, Array.isArray(ev) ? ev : []] as const;
        })
      );
      setEvidenceMap(Object.fromEntries(entries));
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadRecords();
    });
    return () => {
      active = false;
    };
  }, [loadRecords]);

  const handleSubmitRecord = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/verifications", {
        method: "POST",
        body: JSON.stringify({
          verification_type: verificationType,
          identifier_value: identifierValue.trim(),
          source_name: sourceName.trim(),
          source_url: sourceUrl.trim() || null,
          verification_scope: verificationScope.trim(),
        }),
      });
      setIdentifierValue("");
      setNotice("Verification record submitted for manual compliance review.");
      void loadRecords();
    } catch (err) {
      setError(err);
    }
  };

  const handleUploadEvidence = async (verificationId: string, file: File | null) => {
    if (!file) return;
    setError(null);
    setNotice(null);
    const formData = new FormData();
    formData.append("evidence_label", file.name);
    formData.append("file", file);
    try {
      await apiFetch(`/verifications/${verificationId}/evidence`, {
        method: "POST",
        body: formData,
      });
      setNotice(`Uploaded ${file.name} into private quarantined evidence storage.`);
      void loadRecords();
    } catch (err) {
      setError(err);
    }
  };

  const handleRunConnectorCheck = async (verificationId: string) => {
    setCheckingId(verificationId);
    setError(null);
    setNotice(null);
    try {
      const result = await apiFetch<VerificationCheckOut>(`/verifications/${verificationId}/check`, {
        method: "POST",
      });
      setCheckResultMap((prev) => ({ ...prev, [verificationId]: result }));
      setNotice(result.message);
      await loadRecords();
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
      <div className="mx-auto max-w-5xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <FileCheck2 className="mx-auto h-10 w-10 text-brand" />
          <h1 className="mt-3 text-2xl font-bold text-ink">
            Compliance &amp; Verification Vault
          </h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to submit IEC/DGFT, GSTIN, or APEDA e-RCMC records and upload private supporting evidence.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-ink sm:text-3xl">
        Compliance &amp; Verification
      </h1>
      <p className="mt-1 text-xs text-muted">
        Only independently substantiated checks are marked verified. Uploaded certificates stay in private tenant-isolated storage and are never exposed publicly.
      </p>

      <details className="mt-4 rounded-lg border border-line bg-paper px-4 py-2.5 text-xs text-muted">
        <summary className="cursor-pointer font-medium text-brand">
          What verification covers and how registry checks work
        </summary>
        <div className="mt-3 space-y-3 border-t border-line pt-3 leading-relaxed">
          <p>
            <strong className="text-ink">Evidence scope.</strong> A verified record confirms the submitted company evidence for its stated
            scope and validity period. Product stock, price, buyer legitimacy, and shipment capacity need separate checks.
          </p>
          <p>
            <strong className="text-ink">Registry access.</strong> UK Companies House and EU VIES can run live checks when configured. DGFT
            IEC, APEDA e-RCMC, GSTIN, and other protected registries may require approved credentials, CAPTCHA, or a
            manual session. Submit an official certificate or permitted lookup evidence for reviewer verification.
          </p>
        </div>
      </details>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} onRetry={() => void loadRecords()} />
        </div>
      ) : null}

      {connectorError ? (
        <div className="mt-4">
          <ErrorBanner error={connectorError} onRetry={() => void loadRecords()} />
        </div>
      ) : null}

      {connectors.length > 0 && (
        <section className="panel mt-6 p-5">
          <h2 className="text-base font-semibold text-ink">
            Authorized Registry Connectors (DGFT IEC · GSTIN · APEDA e-RCMC)
          </h2>
          <p className="mt-1 text-xs text-muted">
            Live external checks run only when authorized official credentials are configured. Unconfigured connectors report Unavailable cleanly and never fabricate verification.
          </p>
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
        </section>
      )}

      <form onSubmit={handleSubmitRecord} className="panel mt-6 space-y-3 p-5">
        <h2 className="text-base font-semibold text-ink">Submit Registry Record</h2>
        <p className="text-xs text-muted">
          Submit the record first, then upload its supporting certificate or permitted lookup evidence below.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="ver-type" className="mb-1 block text-xs text-muted">
              Registry Type
            </label>
            <select
              id="ver-type"
              value={verificationType}
              onChange={(e) => {
                const nextType = e.target.value;
                setVerificationType(nextType);
                const meta = REGISTRIES.find((r) => r.value === nextType);
                if (meta) {
                  setSourceName(meta.defaultSource);
                  setSourceUrl(meta.defaultUrl);
                }
              }}
              className="input-dark"
            >
              {REGISTRIES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="ver-num" className="mb-1 block text-xs text-muted">
              Registration / Certificate Number (private to org &amp; reviewers)
            </label>
            <input
              id="ver-num"
              required
              minLength={4}
              value={identifierValue}
              onChange={(e) => setIdentifierValue(e.target.value)}
              placeholder="e.g. AAACD1234E"
              className="input-dark font-mono"
            />
          </div>
          <div>
            <label htmlFor="ver-auth" className="mb-1 block text-xs text-muted">
              Issuing Authority / Source
            </label>
            <input
              id="ver-auth"
              required
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              className="input-dark"
            />
          </div>
          <div>
            <label htmlFor="ver-url" className="mb-1 block text-xs text-muted">
              Official Source URL
            </label>
            <input
              id="ver-url"
              type="url"
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              className="input-dark"
            />
          </div>
        </div>
        <div>
          <label htmlFor="ver-scope" className="mb-1 block text-xs text-muted">
            Scope
          </label>
          <input
            id="ver-scope"
            value={verificationScope}
            onChange={(e) => setVerificationScope(e.target.value)}
            className="input-dark"
          />
        </div>
        <button type="submit" className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs">
          Submit for Review
        </button>
      </form>

      <section className="mt-6 space-y-4">
        <h2 className="text-base font-semibold text-ink">Submitted Verification Records</h2>
        {loading ? (
          <LoadingSkeleton rows={2} />
        ) : records.length === 0 ? (
          <EmptyState
            title="No verification records yet"
            description="Submit your IEC, GSTIN, or APEDA e-RCMC record above and attach PDF/image evidence."
          />
        ) : (
          records.map((rec) => {
            const evList = evidenceMap[rec.id] || [];
            const matchedConnector = connectors.find((c) => c.verification_type === rec.verification_type);
            const registryMeta = REGISTRIES.find((r) => r.value === rec.verification_type);
            const portalUrl =
              checkResultMap[rec.id]?.official_portal_url ||
              rec.source_url ||
              matchedConnector?.official_portal_url ||
              registryMeta?.defaultUrl;
            const latestCheck = checkResultMap[rec.id];
            return (
              <article key={rec.id} className="panel p-5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-ink">{rec.verification_type}</span>{" "}
                    <span className="font-mono text-muted">({rec.identifier_value})</span>
                    <p className="mt-0.5 text-muted">
                      Source: {rec.source_name} · Scope: {rec.verification_scope} · Evidence files: {evList.length}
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
                      {rec.verified_at ? `Verified: ${new Date(rec.verified_at).toLocaleString()}` : "Not verified"}
                      {rec.checked_at ? ` · Checked: ${new Date(rec.checked_at).toLocaleString()}` : ""}
                      {rec.expires_at ? ` · Expires: ${new Date(rec.expires_at).toLocaleDateString()}` : ""}
                      {rec.created_at ? ` · Submitted: ${new Date(rec.created_at).toLocaleDateString()}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <VerificationBadge status={rec.status} scope="Review" />
                    <VerificationBadge status={rec.external_status || "unverified"} scope="External" />
                    <button
                      type="button"
                      disabled={checkingId === rec.id}
                      onClick={() => void handleRunConnectorCheck(rec.id)}
                      className="btn-secondary min-h-[40px] sm:min-h-[30px] px-2.5 py-1 text-[11px] disabled:opacity-50"
                    >
                      {checkingId === rec.id ? "Checking…" : "Run Registry Check"}
                    </button>
                  </div>
                </div>

                {latestCheck && (
                  <div className="mt-2 rounded border border-line bg-canvas p-2.5 text-[11px] text-muted">
                    <p>
                      <strong className="text-ink">Latest Connector Result:</strong> {latestCheck.message}{" "}
                      <span className="text-muted">
                        (Checked {new Date(latestCheck.checked_at).toLocaleString()})
                      </span>
                    </p>
                  </div>
                )}

                {rec.review_notes && (
                  <p className="mt-2 rounded border border-line bg-canvas p-2 text-ink">
                    Reviewer Note: {rec.review_notes}
                  </p>
                )}

                <div className="mt-4 border-t border-line pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1 font-semibold text-ink">
                      <Lock className="h-3.5 w-3.5 text-brand" /> Private Evidence Documents (PDF/PNG/JPG/WEBP)
                    </span>
                    <label className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] cursor-pointer items-center gap-1.5 px-3 py-1.5 text-xs">
                      <Upload className="h-3.5 w-3.5" />
                      Upload Evidence
                      <input
                        type="file"
                        accept=".pdf,.png,.jpg,.jpeg,.webp"
                        className="sr-only"
                        onChange={(e) =>
                          void handleUploadEvidence(rec.id, e.target.files?.[0] || null)
                        }
                      />
                    </label>
                  </div>

                  {evList.length > 0 && (
                    <ul className="mt-2 space-y-1.5">
                      {evList.map((doc) => (
                        <li
                          key={doc.id}
                          className="flex items-center justify-between gap-2 rounded border border-line bg-canvas px-3 py-2"
                        >
                          <span className="truncate text-ink">{doc.evidence_label}</span>
                          <button
                            type="button"
                            onClick={() =>
                              void handleDownloadEvidence(rec.id, doc.id, doc.evidence_label)
                            }
                            className="btn-secondary inline-flex min-h-[40px] sm:min-h-[30px] items-center gap-1 px-2.5 py-1 text-[11px]"
                          >
                            <Download className="h-3 w-3" /> Short-Lived Download
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </article>
            );
          })
        )}
      </section>
    </div>
  );
}
