"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Database,
  Sparkles,
  CheckCircle2,
  XCircle,
  Send,
  AlertTriangle,
  Cpu,
} from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AG_CATEGORIES, OUTREACH_DISCLAIMER } from "@/lib/constants";
import type {
  AIStatusOut,
  MatchResultOut,
  OutreachDraftOut,
  ResearchJobOut,
  TradeObservationOut,
  TradeSourceOut,
} from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

export default function TradeIntelligencePage() {
  const { isAuthenticated } = useAuth();
  const [sources, setSources] = useState<TradeSourceOut[]>([]);
  const [observations, setObservations] = useState<TradeObservationOut[]>([]);
  const [jobs, setJobs] = useState<ResearchJobOut[]>([]);
  const [drafts, setDrafts] = useState<OutreachDraftOut[]>([]);
  const [approvalChecks, setApprovalChecks] = useState<Record<string, boolean>>({});
  const [aiStatus, setAiStatus] = useState<AIStatusOut | null>(null);
  const [matches, setMatches] = useState<MatchResultOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [obsHs, setObsHs] = useState("");

  const [jobTitle, setJobTitle] = useState("India Basmati Rice Export Corridor Check");
  const [jobType, setJobType] = useState("aggregate_trade_flow");
  const [jobCategory, setJobCategory] = useState("rice");
  const [jobHs, setJobHs] = useState("100630");
  const [jobOrigin, setJobOrigin] = useState("IN");
  const [jobDest, setJobDest] = useState("AE");

  const [recCompany, setRecCompany] = useState("");
  const [recContact, setRecContact] = useState("");
  const [consentBasis, setConsentBasis] = useState("");
  const [optInVerified, setOptInVerified] = useState(false);
  const [draftProduct, setDraftProduct] = useState("");
  const [draftHs, setDraftHs] = useState("");

  const [observationError, setObservationError] = useState<unknown>(null);
  const [observationsLoading, setObservationsLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      const qs = buildQueryString({ hs_code: obsHs.trim() || undefined });
      try {
        const rows = await apiFetch<TradeObservationOut[]>(`/trade-ai/observations${qs}`, {
          auth: false, signal: controller.signal,
        });
        if (!Array.isArray(rows)) throw new Error("Unexpected trade data response.");
        if (!controller.signal.aborted) setObservations(rows);
      } catch (err) {
        if (!controller.signal.aborted) setObservationError(err);
      } finally {
        if (!controller.signal.aborted) setObservationsLoading(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [obsHs, attempt]);

  const loadAuthenticatedIntel = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [srcRes, aiRes, jobsRes, draftsRes] = await Promise.all([
        apiFetch<TradeSourceOut[]>("/trade-ai/sources").catch(() => []),
        apiFetch<AIStatusOut>("/trade-ai/ai/status").catch(() => null),
        apiFetch<ResearchJobOut[]>("/trade-ai/research-jobs").catch(() => []),
        apiFetch<OutreachDraftOut[]>("/trade-ai/outreach-drafts").catch(() => []),
      ]);
      setSources(Array.isArray(srcRes) ? srcRes : []);
      setAiStatus(aiRes);
      setJobs(Array.isArray(jobsRes) ? jobsRes : []);
      setDrafts(Array.isArray(draftsRes) ? draftsRes : []);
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
      if (!active) return;
      if (isAuthenticated) {
        setLoading(true);
        void loadAuthenticatedIntel();
      }
    });
    return () => {
      active = false;
    };
  }, [loadAuthenticatedIntel, isAuthenticated]);

  const handleRunMatch = async () => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<MatchResultOut[]>("/trade-ai/match", {
        method: "POST",
        body: JSON.stringify({
          category_slug: jobCategory,
          hs_code: jobHs.trim(),
          origin_country: jobOrigin,
          destination_country: jobDest,
        }),
      });
      setMatches(Array.isArray(res) ? res : []);
      setNotice(`Discovery match completed (${Array.isArray(res) ? res.length : 0} candidates).`);
    } catch (err) {
      setError(err);
    }
  };

  const handleCreateJob = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/trade-ai/research-jobs", {
        method: "POST",
        body: JSON.stringify({
          job_type: jobType,
          title: jobTitle.trim(),
          hs_code: jobHs.trim() || null,
          category: jobCategory,
          origin_country: jobOrigin,
          destination_country: jobDest,
          use_ai_summary: true,
        }),
      });
      setNotice("Research job executed and logged with provenance.");
      void loadAuthenticatedIntel();
    } catch (err) {
      setError(err);
    }
  };

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!optInVerified || ![recCompany, recContact, draftProduct, draftHs, consentBasis].every((value) => value.trim())) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/trade-ai/outreach-drafts", {
        method: "POST",
        body: JSON.stringify({
          recipient_company: recCompany.trim(),
          recipient_contact: recContact.trim(),
          channel: "email",
          consent_basis: consentBasis.trim(),
          opt_in_verified: optInVerified,
          product_name: draftProduct.trim(),
          hs_code: draftHs.trim(),
          is_bulk: false,
        }),
      });
      setRecCompany("");
      setRecContact("");
      setConsentBasis("");
      setOptInVerified(false);
      setDraftProduct("");
      setDraftHs("");
      setNotice("Outreach draft generated. Explicit manual approval is required before sending.");
      void loadAuthenticatedIntel();
    } catch (err) {
      setError(err);
    }
  };

  const handleApproveDraft = async (draftId: string, action: "approve" | "reject") => {
    setError(null);
    if (action === "approve" && !approvalChecks[draftId]) {
      setError(new Error("Review the full draft and confirm approval before approving it."));
      return;
    }
    try {
      await apiFetch(`/trade-ai/outreach-drafts/${draftId}/approve`, {
        method: "POST",
        body: JSON.stringify({
          action,
          approval_confirmed: action === "approve",
        }),
      });
      setNotice(`Draft ${action === "approve" ? "approved" : "rejected"}.`);
      setApprovalChecks((current) => ({ ...current, [draftId]: false }));
      void loadAuthenticatedIntel();
    } catch (err) {
      setError(err);
    }
  };

  const handleSendDraft = async (draftId: string) => {
    setError(null);
    try {
      await apiFetch(`/trade-ai/outreach-drafts/${draftId}/send`, {
        method: "POST",
      });
      setNotice("Approved single-recipient outreach dispatched via configured email transport.");
      void loadAuthenticatedIntel();
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            Understand your next market
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Explore available trade statistics, research sourcing opportunities and prepare outreach to contacts who have opted in.
          </p>
        </div>
        {aiStatus && (
          <div className="inline-flex items-center gap-2 rounded-lg border border-[#00d084]/40 bg-[#141d2e] px-3 py-1.5 text-xs">
            <Cpu className="h-4 w-4 text-[#00d084]" />
            <span>
              AI Provider: <strong className="text-[#00d084]">{aiStatus.active_provider}</strong>{" "}
              (Zero-Key Core Ready: {aiStatus.deterministic_fallback_ready ? "Yes" : "No"})
            </span>
          </div>
        )}
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}
      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      <section className="panel mt-6 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Database className="h-4 w-4 text-[#00d084]" /> Trade flow observations
            </h2>
            <p className="text-xs text-slate-400">
              Market-level import and export records, with their source and reporting period.
            </p>
          </div>
          <input
            type="text"
            aria-label="Filter observations by HS code"
            value={obsHs}
            onChange={(e) => {
              setObservationsLoading(true);
              setObservationError(null);
              setObsHs(e.target.value);
            }}
            placeholder="Filter HS (e.g. 1006)"
            className="input-dark max-w-[200px] font-mono"
          />
        </div>

        <div className="mt-4">
          <TrustBoundaryNotice title="Aggregate market data, not counterparties">
            These records are government or authorized aggregate statistics by HS code and country. They do not
            identify a buyer or supplier, prove a product listing, or create evidence of current demand.
          </TrustBoundaryNotice>
        </div>

        <div className="mt-4 overflow-x-auto">
          {observationsLoading ? (
            <LoadingSkeleton rows={2} label="Loading trade observations" />
          ) : observationError ? (
            <ErrorBanner error={observationError} onRetry={() => {
              setObservationError(null);
              setObservationsLoading(true);
              setAttempt((value) => value + 1);
            }} />
          ) : observations.length === 0 ? (
            <EmptyState
              title="No trade data available yet"
              description="Authorized trade flow records imported from UN Comtrade, FAOSTAT, APEDA, or DGFT appear here."
            />
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#25334d] text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Commodity / HS</th>
                  <th className="py-2 pr-3">Corridor</th>
                  <th className="py-2 pr-3">Year</th>
                  <th className="py-2 pr-3">Value (USD)</th>
                  <th className="py-2">Provenance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#25334d]/60 text-slate-200">
                {observations.map((o) => (
                  <tr key={o.id}>
                    <td className="py-2 pr-3">
                      <span className="font-medium text-white">{o.commodity_name || o.category}</span>{" "}
                      <span className="font-mono text-[#00d084]">({o.hs_code})</span>
                    </td>
                    <td className="py-2 pr-3">
                      {o.reporter_country} → {o.partner_country} ({o.trade_flow || "export"})
                    </td>
                    <td className="py-2 pr-3">{o.period_year}</td>
                    <td className="py-2 pr-3 text-[#f59e0b]">
                      {o.value_usd != null ? `$${o.value_usd.toLocaleString()}` : "—"}
                    </td>
                    <td className="py-2 text-slate-400">
                      {o.provenance?.source_name || "Authorized Source"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {!isAuthenticated ? (
        <div className="panel mt-6 p-6 text-center text-xs text-slate-300">
          <p>Sign in to research markets, discover suppliers and prepare outreach drafts.</p>
          <Link href="/auth/login" className="btn-primary mt-3 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      ) : (
        <>
          {sources.length > 0 && (
            <section className="mt-6">
              <h2 className="mb-3 text-base font-semibold text-white">Authorized Source Adapters</h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {sources.map((src) => (
                  <div key={src.source_id} className="panel p-4 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-white">{src.source_name}</span>
                      <StatusPill
                        label={src.provides_contact_data ? "Opt-In Contacts" : "Aggregate Stats"}
                        tone={src.provides_contact_data ? "amber" : "emerald"}
                      />
                    </div>
                    <p className="mt-1 text-slate-400">
                      Mode: <strong className="text-slate-200">{src.active_mode}</strong> · License: {src.license_name}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <section className="panel p-5">
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Sparkles className="h-4 w-4 text-[#00d084]" /> Research & supplier discovery
              </h2>
              <form onSubmit={handleCreateJob} className="mt-3 space-y-3">
                <label className="block min-w-0 space-y-1.5 text-xs"><span>Research job title</span><input
                  type="text"
                  required
                  value={jobTitle}
                  onChange={(e) => setJobTitle(e.target.value)}
                  placeholder="Research job title"
                  className="input-dark"
                /></label>
                <div className="grid grid-cols-2 gap-2.5">
                  <select
                    aria-label="Job type"
                    value={jobType}
                    onChange={(e) => setJobType(e.target.value)}
                    className="input-dark"
                  >
                    <option value="aggregate_trade_flow">Aggregate Trade Flow</option>
                    <option value="rfq_supplier_discovery">Supplier Discovery</option>
                    <option value="hs_corridor_analysis">HS Corridor Analysis</option>
                  </select>
                  <select
                    aria-label="Category"
                    value={jobCategory}
                    onChange={(e) => setJobCategory(e.target.value)}
                    className="input-dark"
                  >
                    {AG_CATEGORIES.map((c) => (
                      <option key={c.slug} value={c.slug}>{c.name}</option>
                    ))}
                  </select>
                  <label className="block min-w-0 space-y-1.5 text-xs"><span>HS Code</span><input
                    type="text"
                    value={jobHs}
                    onChange={(e) => setJobHs(e.target.value)}
                    placeholder="HS Code"
                    className="input-dark font-mono"
                  /></label>
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block min-w-0 space-y-1.5 text-xs"><span>Origin (IN)</span><input
                      type="text"
                      value={jobOrigin}
                      onChange={(e) => setJobOrigin(e.target.value)}
                      placeholder="Origin (IN)"
                      className="input-dark"
                    /></label>
                    <label className="block min-w-0 space-y-1.5 text-xs"><span>Dest (AE)</span><input
                      type="text"
                      value={jobDest}
                      onChange={(e) => setJobDest(e.target.value)}
                      placeholder="Dest (AE)"
                      className="input-dark"
                    /></label>
                  </div>
                </div>
                {jobOrigin.trim().toUpperCase() === "IN" && jobDest.trim().toUpperCase() === "AE" &&
                  jobHs.trim() === "100630" && jobCategory.trim().toLowerCase() === "rice" && (
                    <details className="rounded-lg border border-emerald-600/50 p-3 text-sm">
                      <summary className="cursor-pointer font-semibold">India to UAE · Basmati rice shipment checks</summary>
                      <p className="mt-2">HS 100630 covers milled rice beyond basmati. Confirm the tariff line and processing method before filing.</p>
                      <ol className="mt-2 list-decimal space-y-2 pl-5">
                        <li>Review <a className="underline" href="https://apeda.gov.in/FAQs_Related_RCAC" target="_blank" rel="noopener noreferrer">APEDA contract registration</a> and obtain the applicable RCAC for the export contract.</li>
                        <li>For Dubai local sale, check product registration, label assessment and consignment release with <a className="underline" href="https://www.dm.gov.ae/dubai-municipality-services/" target="_blank" rel="noopener noreferrer">Dubai Municipality</a>. For other emirates, confirm the local process with the importer.</li>
                      </ol>
                      <p className="mt-2">These checks do not establish clearance or certify the shipment.</p>
                    </details>
                  )}
                <div className="flex flex-wrap gap-2">
                  <button type="submit" className="btn-primary px-4 py-2 text-xs">
                    Run Research Job
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleRunMatch()}
                    className="btn-secondary px-4 py-2 text-xs"
                  >
                    Run Instant Discovery Match
                  </button>
                </div>
              </form>

              {matches.length > 0 && (
                <div className="mt-4 space-y-2 border-t border-[#25334d] pt-3">
                  <h3 className="text-xs font-semibold text-[#00d084]">Match Results</h3>
                  {matches.map((m, idx) => (
                    <div key={idx} className="rounded bg-[#0a0f1e] p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-white">{m.company_name}</span>
                        <DemoBadge isDemo={m.is_demo} />
                      </div>
                      <p className="text-slate-400">
                        {m.product_name || m.product_title} · HS {m.hs_code} ·{" "}
                        <VerificationBadge status={m.verification_tier} scope="Supplier" />
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <div className="mt-4 space-y-2 border-t border-[#25334d] pt-3">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Recent Research Jobs ({jobs.length})
                </h3>
                {loading ? (
                  <LoadingSkeleton rows={2} />
                ) : jobs.length === 0 ? (
                  <p className="text-xs text-slate-500">No research jobs queued yet.</p>
                ) : (
                  jobs.slice(0, 5).map((j) => (
                    <div key={j.job_id || j.id} className="rounded bg-[#0a0f1e] p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">{j.title || j.job_type}</span>
                        <StatusPill label={j.status} tone={j.status === "completed" ? "emerald" : "amber"} />
                      </div>
                      {j.ai_summary && <p className="mt-1 text-slate-300">{j.ai_summary}</p>}
                      <p className="mt-1 text-[11px] text-slate-500">
                        Provider: {j.ai_provider_used || "deterministic"}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </section>

            <section id="outreach-drafts" className="panel scroll-mt-24 p-5">
              <h2 className="text-base font-semibold text-white">
                Outreach drafts
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                A public email is not proof of opt-in. Enter the actual product and HS code, and confirm the recipient opted in before creating a draft.
              </p>
              <div className="mt-2 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-[11px] text-amber-200">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#f59e0b]" />
                <p>{OUTREACH_DISCLAIMER}</p>
              </div>

              <form onSubmit={handleCreateDraft} className="mt-4 space-y-2.5 text-xs">
                <div className="grid grid-cols-2 gap-2.5">
                  <label className="block min-w-0 space-y-1.5 text-xs"><span>Recipient Company</span><input
                    type="text"
                    required
                    placeholder="Recipient Company"
                    value={recCompany}
                    onChange={(e) => setRecCompany(e.target.value)}
                    className="input-dark"
                  /></label>
                  <label className="block min-w-0 space-y-1.5 text-xs"><span>Opt-in Business Email</span><input
                    type="email"
                    required
                    placeholder="Opt-in Business Email"
                    value={recContact}
                    onChange={(e) => setRecContact(e.target.value)}
                    className="input-dark"
                  /></label>
                  <label className="block min-w-0 space-y-1.5 text-xs"><span>Product Name</span><input
                    type="text"
                    required
                    placeholder="Product Name"
                    value={draftProduct}
                    onChange={(e) => setDraftProduct(e.target.value)}
                    className="input-dark"
                  /></label>
                  <label className="block min-w-0 space-y-1.5 text-xs"><span>HS Code</span><input
                    type="text"
                    required
                    placeholder="HS Code"
                    value={draftHs}
                    onChange={(e) => setDraftHs(e.target.value)}
                    className="input-dark font-mono"
                  /></label>
                </div>
                <label className="block min-w-0 space-y-1.5 text-xs"><span>Consent Basis (e.g. Marketplace opt-in inquiry)</span><input
                  type="text"
                  required
                  placeholder="Consent Basis (e.g. Marketplace opt-in inquiry)"
                  value={consentBasis}
                  onChange={(e) => setConsentBasis(e.target.value)}
                  className="input-dark"
                /></label>
                <label className="flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={optInVerified}
                    onChange={(e) => setOptInVerified(e.target.checked)}
                    className="h-4 w-4 accent-[#00d084]"
                  />
                  Recipient opt-in verified & opt-out checked
                </label>
                <button type="submit" disabled={!optInVerified} className="btn-primary px-4 py-2 text-xs">
                  Generate Outreach Draft
                </button>
              </form>

              <div className="mt-5 space-y-3 border-t border-[#25334d] pt-4">
                {drafts.length === 0 ? (
                  <p className="text-xs text-slate-500">No outreach drafts created yet.</p>
                ) : (
                  drafts.map((d) => {
                    const id = d.draft_id || d.id || "";
                    const st = d.status || "pending_approval";
                    return (
                      <div key={id} className="rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-white">
                            {d.recipient_company} — {d.subject}
                          </span>
                          <StatusPill
                            label={st}
                            tone={st === "approved" || st === "sent" ? "emerald" : st === "rejected" ? "rose" : "amber"}
                          />
                        </div>
                        <p className="mt-1.5 whitespace-pre-wrap text-slate-300">{d.body}</p>
                        <div className="mt-3 flex flex-wrap gap-2">
                          {(st === "pending_approval" || st === "draft") && (
                            <>
                              <label className="flex basis-full items-start gap-2 rounded border border-[#d6a84f]/40 bg-[#d6a84f]/10 p-2 text-[11px] text-slate-300">
                                <input
                                  type="checkbox"
                                  checked={Boolean(approvalChecks[id])}
                                  onChange={(event) =>
                                    setApprovalChecks((current) => ({
                                      ...current,
                                      [id]: event.target.checked,
                                    }))
                                  }
                                  className="mt-0.5 h-4 w-4 shrink-0 accent-[#254b35]"
                                />
                                <span>
                                  I reviewed the recipient, opt-in basis and full message. Approve this single-recipient draft for manual sending.
                                </span>
                              </label>
                              <button
                                type="button"
                                onClick={() => void handleApproveDraft(id, "approve")}
                                disabled={!approvalChecks[id]}
                                className="btn-primary inline-flex items-center gap-1 px-2.5 py-1 text-xs disabled:cursor-not-allowed disabled:opacity-45"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" /> Approve Draft
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleApproveDraft(id, "reject")}
                                className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-2.5 py-1 text-xs text-rose-200"
                              >
                                <XCircle className="h-3.5 w-3.5" /> Reject
                              </button>
                            </>
                          )}
                          {st === "approved" && (
                            <div className="flex w-full flex-wrap items-center gap-2">
                              <span className="text-[11px] text-slate-400">
                                Approved manually. This action sends to this recipient only.
                              </span>
                              <button
                                type="button"
                                onClick={() => void handleSendDraft(id)}
                                className="btn-amber inline-flex items-center gap-1 px-3 py-1 text-xs"
                              >
                                <Send className="h-3.5 w-3.5" /> Send approved draft
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
