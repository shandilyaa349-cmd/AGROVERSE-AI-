"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FileCheck2, Lock, Upload, Download } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { API_BASE_URL } from "@/lib/constants";
import { useAuth } from "@/lib/auth";
import type {
  PaginatedResponse,
  VerificationEvidenceOut,
  VerificationRecordOut,
} from "@/lib/types";
import { VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

const REGISTRIES = [
  { value: "IEC_DGFT", label: "IEC / DGFT (India Import-Export Code)" },
  { value: "GSTIN", label: "GSTIN (India GST Registration)" },
  { value: "APEDA_ERCMC", label: "APEDA e-RCMC" },
  { value: "PHYTOSANITARY", label: "Phytosanitary Authority" },
  { value: "BUSINESS_REGISTRY", label: "National Business Registry" },
];

export default function VerificationPage() {
  const { isAuthenticated } = useAuth();
  const [records, setRecords] = useState<VerificationRecordOut[]>([]);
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
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<
        PaginatedResponse<VerificationRecordOut> | VerificationRecordOut[]
      >("/verifications");
      const list = Array.isArray(res) ? res : res.items || [];
      setRecords(list);
      setError(null);
      const entries = await Promise.all(
        list.map(async (r) => {
          const ev = await apiFetch<VerificationEvidenceOut[]>(
            `/verifications/${r.id}/evidence`
          ).catch(() => []);
          return [r.id, Array.isArray(ev) ? ev : []] as const;
        })
      );
      setEvidenceMap(Object.fromEntries(entries));
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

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

  const handleDownloadEvidence = async (verificationId: string, fileId: string) => {
    setError(null);
    try {
      const tokenRes = await apiFetch<{ download_url: string; download_token: string }>(
        `/verifications/${verificationId}/evidence/${fileId}/download-token`
      );
      const url = tokenRes.download_url.startsWith("http")
        ? tokenRes.download_url
        : `${API_BASE_URL.replace(/\/api\/v1$/, "")}${tokenRes.download_url}`;
      window.open(url, "_blank", "noopener");
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <FileCheck2 className="mx-auto h-10 w-10 text-[#00d084]" />
          <h1 className="mt-3 text-2xl font-bold text-white">Compliance & Verification Vault</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in to submit IEC/DGFT, GSTIN, or APEDA e-RCMC records and upload private supporting evidence.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-white sm:text-3xl">
        Compliance & Verification
      </h1>
      <p className="mt-1 text-xs text-slate-400">
        Only independently substantiated checks are marked verified. Uploaded certificates stay in private tenant-isolated storage and are never exposed publicly.
      </p>

      <div className="mt-4">
        <TrustBoundaryNotice title="Evidence has a defined scope">
          A verified record confirms the submitted company evidence for its stated scope and validity period. It does
          not automatically verify product stock, price, buyer legitimacy, or shipment capacity.
        </TrustBoundaryNotice>
      </div>

      <div className="mt-4 rounded-lg border border-[#f0d8a8] bg-[#fffaf0] px-4 py-3 text-xs text-[#6f531f]">
        <p className="font-semibold">Registry access status</p>
        <p className="mt-1">
          UK Companies House and EU VIES can run live checks when configured. DGFT IEC, APEDA e-RCMC, GSTIN, and
          other protected registries may require approved partner credentials, CAPTCHA, or a manual session. Upload
          the official certificate or permitted lookup evidence here for reviewer verification; a public website or
          trade statistic alone is not proof of registration.
        </p>
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}
      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      <form onSubmit={handleSubmitRecord} className="panel mt-6 space-y-3 p-5">
        <h2 className="text-base font-semibold text-white">Submit Registry Record</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="ver-type" className="mb-1 block text-xs text-slate-300">
              Registry Type
            </label>
            <select
              id="ver-type"
              value={verificationType}
              onChange={(e) => setVerificationType(e.target.value)}
              className="input-dark"
            >
              {REGISTRIES.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="ver-num" className="mb-1 block text-xs text-slate-300">
              Registration / Certificate Number (private to org & reviewers)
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
            <label htmlFor="ver-auth" className="mb-1 block text-xs text-slate-300">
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
            <label htmlFor="ver-url" className="mb-1 block text-xs text-slate-300">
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
          <label htmlFor="ver-scope" className="mb-1 block text-xs text-slate-300">
            Scope
          </label>
          <input
            id="ver-scope"
            value={verificationScope}
            onChange={(e) => setVerificationScope(e.target.value)}
            className="input-dark"
          />
        </div>
        <button type="submit" className="btn-primary px-4 py-2 text-xs">
          Submit for Review
        </button>
      </form>

      <section className="mt-6 space-y-4">
        <h2 className="text-base font-semibold text-white">Submitted Verification Records</h2>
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
            return (
              <article key={rec.id} className="panel p-5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-white">{rec.verification_type}</span>{" "}
                    <span className="font-mono text-slate-400">({rec.identifier_value})</span>
                    <p className="mt-0.5 text-slate-400">
                      Source: {rec.source_name} · Scope: {rec.verification_scope}
                    </p>
                  </div>
                  <VerificationBadge status={rec.status} />
                </div>

                {rec.review_notes && (
                  <p className="mt-2 rounded bg-[#0a0f1e] p-2 text-slate-300">
                    Reviewer Note: {rec.review_notes}
                  </p>
                )}

                <div className="mt-4 border-t border-[#25334d] pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                      <Lock className="h-3.5 w-3.5 text-[#00d084]" /> Private Evidence Documents (PDF/PNG/JPG/WEBP)
                    </span>
                    <label className="btn-secondary inline-flex cursor-pointer items-center gap-1.5 px-3 py-1.5 text-xs">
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
                          className="flex items-center justify-between gap-2 rounded bg-[#0a0f1e] px-3 py-2"
                        >
                          <span className="truncate text-slate-200">{doc.evidence_label}</span>
                          <button
                            type="button"
                            onClick={() => void handleDownloadEvidence(rec.id, doc.file_id)}
                            className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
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
