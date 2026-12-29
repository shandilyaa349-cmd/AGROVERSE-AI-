"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Inbox, Plus, RefreshCw, ShieldCheck, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useDialogFocus } from "@/lib/use-dialog-focus";

export type OutreachProspectRow = {
  id: string;
  company_name: string;
  role: string;
  country: string | null;
  category_slug: string | null;
  hs_code?: string | null;
  website?: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_status: string;
  verification_source?: string | null;
  verification_url?: string | null;
  opt_in_verified: boolean;
  opt_in_basis?: string | null;
  stage: string;
};

type EvidenceItem = {
  id: string;
  source_url: string;
  evidence_kind: string;
  claim: string;
  excerpt?: string | null;
  confidence?: number | null;
  observed_at: string;
};

export type LocalInboxMessage = {
  message_id: string;
  from: string;
  to: string;
  subject: string;
  text_body: string;
  html_body?: string | null;
  sent_at: string;
};

export function ProspectVerifyModal({
  prospect,
  onClose,
  onUpdated,
  onNotice,
  onError,
}: {
  prospect: OutreachProspectRow | null;
  onClose: () => void;
  onUpdated: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  if (!prospect) return null;
  return (
    <ProspectVerifyModalInner
      key={prospect.id}
      prospect={prospect}
      onClose={onClose}
      onUpdated={onUpdated}
      onNotice={onNotice}
      onError={onError}
    />
  );
}

function ProspectVerifyModalInner({
  prospect,
  onClose,
  onUpdated,
  onNotice,
  onError,
}: {
  prospect: OutreachProspectRow;
  onClose: () => void;
  onUpdated: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  const dialog = useDialogFocus(true, onClose);
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [loadingEv, setLoadingEv] = useState(false);

  const [sourceUrl, setSourceUrl] = useState(prospect.website || "");
  const [evidenceKind, setEvidenceKind] = useState("company_profile");
  const [claim, setClaim] = useState("");
  const [excerpt, setExcerpt] = useState("");

  const [verdict, setVerdict] = useState<"verified" | "risky" | "invalid">("verified");
  const [verSource, setVerSource] = useState("Company contact page");
  const [verUrl, setVerUrl] = useState(prospect.verification_url || prospect.website || "");

  const [optInVerified, setOptInVerified] = useState(Boolean(prospect.opt_in_verified));
  const [optInBasis, setOptInBasis] = useState(prospect.opt_in_basis || "");
  const [saving, setSaving] = useState(false);

  const loadEvidence = useCallback(async () => {
    setLoadingEv(true);
    try {
      const rows = await apiFetch<EvidenceItem[]>(`/outreach/prospects/${prospect.id}/evidence`);
      setEvidence(rows);
    } catch (err) {
      onError(err);
    } finally {
      setLoadingEv(false);
    }
  }, [onError, prospect.id]);

  useEffect(() => {
    let active = true;
    apiFetch<EvidenceItem[]>(`/outreach/prospects/${prospect.id}/evidence`)
      .then((rows) => {
        if (active) setEvidence(rows);
      })
      .catch((err) => {
        if (active) onError(err);
      });
    return () => {
      active = false;
    };
  }, [onError, prospect.id]);

  const handleAddEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch(`/outreach/prospects/${prospect.id}/evidence`, {
        method: "POST",
        body: JSON.stringify({
          source_url: sourceUrl.trim(),
          evidence_kind: evidenceKind,
          claim: claim.trim(),
          excerpt: excerpt.trim() || null,
          confidence: 80,
        }),
      });
      setClaim("");
      setExcerpt("");
      onNotice("Evidence observation recorded for prospect.");
      await loadEvidence();
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setSaving(false);
    }
  };

  const handleVerifyEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch(`/outreach/prospects/${prospect.id}/verify-email`, {
        method: "POST",
        body: JSON.stringify({
          verdict,
          verification_source: verSource.trim(),
          verification_url: verUrl.trim() || null,
        }),
      });
      onNotice(`Contact marked as ${verdict}.`);
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setSaving(false);
    }
  };

  const handleSaveOptIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch(`/outreach/prospects/${prospect.id}/opt-in`, {
        method: "PATCH",
        body: JSON.stringify({
          opt_in_verified: optInVerified,
          opt_in_basis: optInBasis.trim() || null,
        }),
      });
      onNotice(optInVerified ? "Opt-in consent basis verified." : "Opt-in status updated.");
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div ref={dialog} tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label="Verify Contact and Evidence"
      className="fixed inset-0 z-50 flex items-center justify-end bg-black/70 p-3 backdrop-blur-sm sm:p-5"
    >
      <div className="flex max-h-[92vh] w-full max-w-2xl flex-col rounded-xl border border-line bg-paper text-xs text-ink shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div>
            <h2 className="flex items-center gap-1.5 text-base font-bold text-ink">
              <ShieldCheck className="h-4 w-4 text-brand" />
              {prospect.company_name} — Verification &amp; Evidence
            </h2>
            <p className="text-[11px] text-muted">
              Email: <strong className="text-ink">{prospect.contact_email || "None"}</strong> · Contact Status:{" "}
              <code className="text-brand">{prospect.contact_status}</code> · Opt-In:{" "}
              <code className="text-ink">{prospect.opt_in_verified ? "verified" : "unverified"}</code>
            </p>
          </div>
          <button
            type="button"
            aria-label="Close verification drawer"
            onClick={onClose}
            className="min-h-[36px] rounded p-1.5 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {/* Email Verification Form */}
          <form onSubmit={handleVerifyEmail} className="space-y-2.5 rounded-lg border border-line bg-canvas p-3.5">
            <h3 className="font-semibold text-ink">1. Email Verification Verdict</h3>
            <div className="grid gap-2 sm:grid-cols-3">
              <select
                aria-label="Verification verdict"
                value={verdict}
                onChange={(e) => setVerdict(e.target.value as "verified" | "risky" | "invalid")}
                className="input-dark text-xs"
              >
                <option value="verified">Verified</option>
                <option value="risky">Risky</option>
                <option value="invalid">Invalid</option>
              </select>
              <input
                required
                placeholder="Verification source"
                value={verSource}
                onChange={(e) => setVerSource(e.target.value)}
                className="input-dark text-xs"
              />
              <input
                type="url"
                required={verdict === "verified"}
                placeholder="Verification source URL (https://...)"
                value={verUrl}
                onChange={(e) => setVerUrl(e.target.value)}
                className="input-dark text-xs"
              />
            </div>
            <button type="submit" disabled={saving} className="btn-primary px-3 py-1.5 text-xs">
              Save Verification Verdict
            </button>
          </form>

          {/* Opt-In Basis Form */}
          <form onSubmit={handleSaveOptIn} className="space-y-2.5 rounded-lg border border-line bg-canvas p-3.5">
            <h3 className="font-semibold text-ink">2. Opt-In &amp; Consent Basis</h3>
            <label className="flex items-center gap-2 text-ink">
              <input
                type="checkbox"
                checked={optInVerified}
                onChange={(e) => setOptInVerified(e.target.checked)}
                className="accent-brand"
              />
              <span>Opt-in / lawful B2B inquiry basis verified</span>
            </label>
            <input
              placeholder="Consent / published business inquiry basis (required when opted-in)"
              value={optInBasis}
              onChange={(e) => setOptInBasis(e.target.value)}
              className="input-dark text-xs"
            />
            <button type="submit" disabled={saving} className="btn-secondary px-3 py-1.5 text-xs">
              Save Opt-In Status
            </button>
          </form>

          {/* Evidence List & Add Form */}
          <div className="space-y-3 rounded-lg border border-line bg-canvas p-3.5">
            <h3 className="font-semibold text-ink">3. Recorded Outreach Evidence ({evidence.length})</h3>
            {loadingEv ? (
              <p className="text-muted">Loading evidence…</p>
            ) : evidence.length === 0 ? (
              <p className="text-muted">No evidence rows recorded yet.</p>
            ) : (
              <ul className="space-y-2">
                {evidence.map((ev) => (
                  <li key={ev.id} className="rounded border border-line bg-paper p-2.5 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-brand">{ev.evidence_kind}</span>
                      <a href={ev.source_url} target="_blank" rel="noopener noreferrer" className="max-w-xs truncate text-brand underline hover:text-brand">
                        {ev.source_url}
                      </a>
                    </div>
                    <p className="mt-1 text-ink">{ev.claim}</p>
                    {ev.excerpt && <p className="mt-1 italic text-muted">{ev.excerpt}</p>}
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={handleAddEvidence} className="space-y-2 border-t border-line pt-3">
              <p className="flex items-center gap-1 font-semibold text-ink">
                <Plus className="h-3.5 w-3.5 text-brand" /> Attach New Evidence
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                <input
                  type="url"
                  required
                  placeholder="Source URL (https://...)"
                  value={sourceUrl}
                  onChange={(e) => setSourceUrl(e.target.value)}
                  className="input-dark text-xs"
                />
                <input
                  required
                  placeholder="Evidence kind (e.g. company_profile)"
                  value={evidenceKind}
                  onChange={(e) => setEvidenceKind(e.target.value)}
                  className="input-dark text-xs"
                />
              </div>
              <input
                required
                placeholder="Factual claim observed on source"
                value={claim}
                onChange={(e) => setClaim(e.target.value)}
                className="input-dark text-xs"
              />
              <textarea
                rows={2}
                placeholder="Optional verbatim excerpt"
                value={excerpt}
                onChange={(e) => setExcerpt(e.target.value)}
                className="input-dark text-xs"
              />
              <button type="submit" disabled={saving} className="btn-secondary px-3 py-1.5 text-xs">
                Add Evidence Row
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}

export function LocalInboxModal({
  open,
  onClose,
  onError,
}: {
  open: boolean;
  onClose: () => void;
  onError: (err: unknown) => void;
}) {
  const dialog = useDialogFocus(open, onClose);
  const [messages, setMessages] = useState<LocalInboxMessage[]>([]);
  const [inboxPath, setInboxPath] = useState("");
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<LocalInboxMessage | null>(null);
  const [viewMode, setViewMode] = useState<"text" | "html">("text");

  const loadInbox = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch<{ backend: string; inbox_path: string; messages: LocalInboxMessage[] }>(
        "/outreach/local-inbox"
      );
      setInboxPath(res.inbox_path);
      setMessages(res.messages);
      setSelected((prev) => prev || res.messages[0] || null);
    } catch (err) {
      onError(err);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    apiFetch<{ backend: string; inbox_path: string; messages: LocalInboxMessage[] }>("/outreach/local-inbox")
      .then((res) => {
        if (!active) return;
        setInboxPath(res.inbox_path);
        setMessages(res.messages);
        setSelected((prev) => prev || res.messages[0] || null);
      })
      .catch((err) => {
        if (active) onError(err);
      });
    return () => {
      active = false;
    };
  }, [open, onError]);

  if (!open) return null;

  return (
    <div ref={dialog} tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label="Local Development Email Inbox"
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto overscroll-contain bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="my-auto flex max-h-[88dvh] w-full max-w-4xl flex-col rounded-xl border border-line bg-paper text-xs text-ink shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-ink">
              <Inbox className="h-4 w-4 text-brand" />
              Local Development Email Inbox (`local_inbox`)
            </h2>
            {inboxPath && (
              <p className="mt-0.5 font-mono text-[10px] text-muted">{inboxPath}</p>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void loadInbox()} className="btn-secondary inline-flex min-h-[36px] items-center gap-1 px-2.5 py-1 text-[11px]">
              <RefreshCw className="h-3 w-3" /> Refresh
            </button>
            <button type="button" aria-label="Close local inbox" onClick={onClose} className="min-h-[36px] rounded p-1.5 text-muted hover:bg-elevated hover:text-ink">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="grid flex-1 overflow-hidden md:grid-cols-[0.9fr_1.3fr]">
          <div className="space-y-2 overflow-y-auto border-r border-line bg-canvas p-3">
            {loading && <p className="text-muted">Loading messages…</p>}
            {!loading && messages.length === 0 && (
              <p className="text-muted">No emails captured in local inbox yet. Approve and send a draft to inspect it here.</p>
            )}
            {messages.map((msg) => (
              <button
                key={msg.message_id}
                type="button"
                onClick={() => setSelected(msg)}
                className={`w-full rounded-lg border p-2.5 text-start transition-colors ${
                  selected?.message_id === msg.message_id
                    ? "border-leaf-line bg-leaf"
                    : "border-line bg-paper hover:bg-elevated"
                }`}
              >
                <p className="truncate font-semibold text-ink">{msg.subject}</p>
                <p className="truncate text-[11px] text-muted">To: {msg.to}</p>
                <p className="mt-0.5 text-[10px] text-muted">
                  {new Date(msg.sent_at).toLocaleString()}
                </p>
              </button>
            ))}
          </div>

          <div className="space-y-3 overflow-y-auto p-4">
            {!selected ? (
              <p className="text-muted">Select a captured email to preview.</p>
            ) : (
              <>
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line pb-2.5">
                  <div>
                    <h3 className="text-sm font-bold text-ink">{selected.subject}</h3>
                    <p className="text-[11px] text-muted">
                      From: <code className="text-ink">{selected.from}</code> → To: <code className="text-ink">{selected.to}</code>
                    </p>
                    <p className="text-[10px] text-muted">ID: {selected.message_id}</p>
                  </div>
                  {selected.html_body && (
                    <div className="flex gap-1">
                      <button
                        type="button"
                        onClick={() => setViewMode("text")}
                        className={`rounded border px-2 py-1 text-[11px] ${viewMode === "text" ? "border-leaf-line bg-leaf font-semibold text-brand" : "border-line text-muted hover:bg-elevated"}`}
                      >
                        Text
                      </button>
                      <button
                        type="button"
                        onClick={() => setViewMode("html")}
                        className={`rounded border px-2 py-1 text-[11px] ${viewMode === "html" ? "border-leaf-line bg-leaf font-semibold text-brand" : "border-line text-muted hover:bg-elevated"}`}
                      >
                        HTML Preview
                      </button>
                    </div>
                  )}
                </div>

                {viewMode === "html" && selected.html_body ? (
                  <iframe
                    title={`Email preview ${selected.subject}`}
                    sandbox=""
                    srcDoc={selected.html_body}
                    className="h-72 w-full rounded border border-line bg-white"
                  />
                ) : (
                  <pre className="whitespace-pre-wrap rounded border border-line bg-canvas p-3 font-sans text-xs leading-relaxed text-ink">
                    {selected.text_body}
                  </pre>
                )}
                <p className="inline-flex items-center gap-1 text-[11px] text-brand">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Captured locally (`EMAIL_BACKEND=local_inbox`); never transmitted externally.
                </p>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
