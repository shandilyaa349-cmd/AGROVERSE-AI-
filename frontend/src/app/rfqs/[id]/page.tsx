"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Sparkles, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { trackEvent } from "@/lib/analytics";
import type { MatchResultOut, QuoteOut, RFQOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

export default function RfqDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { role, org, isAuthenticated } = useAuth();
  const [rfq, setRfq] = useState<RFQOut | null>(null);
  const [quotes, setQuotes] = useState<QuoteOut[]>([]);
  const [matches, setMatches] = useState<MatchResultOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [unitPrice, setUnitPrice] = useState("");
  const [qtyOffered, setQtyOffered] = useState("50");
  const [moqQty, setMoqQty] = useState("20");
  const [leadDays, setLeadDays] = useState("14");
  const [incoterm, setIncoterm] = useState("FOB");
  const [notes, setNotes] = useState("");
  const [submittingQuote, setSubmittingQuote] = useState(false);

  const orgId = org?.id;

  const loadAll = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const rfqData = await apiFetch<RFQOut>(`/rfqs/${id}`);
      setRfq(rfqData);
      setQtyOffered(String(rfqData.quantity || "50"));
      setError(null);
      const quoteRes = await apiFetch<QuoteOut[] | { items: QuoteOut[] }>(
        `/rfqs/${id}/quotes`
      ).catch(() => []);
      setQuotes(Array.isArray(quoteRes) ? quoteRes : quoteRes.items || []);

      if (orgId === rfqData.buyer_org_id || role === "admin") {
        const matchRes = await apiFetch<
          MatchResultOut[] | { matches?: MatchResultOut[]; items?: MatchResultOut[] }
        >(`/rfqs/${id}/matches`).catch(() => []);
        const list = Array.isArray(matchRes)
          ? matchRes
          : matchRes.matches || matchRes.items || [];
        setMatches(list);
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id, isAuthenticated, orgId, role]);

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadAll();
    });
    return () => {
      active = false;
    };
  }, [id, loadAll]);

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rfq) return;
    setSubmittingQuote(true);
    setNotice(null);
    try {
      await apiFetch(`/rfqs/${rfq.id}/quotes`, {
        method: "POST",
        body: JSON.stringify({
          unit_price_usd: Number(unitPrice),
          quantity_offered: Number(qtyOffered),
          unit: rfq.unit,
          moq_offered: Number(moqQty),
          incoterm,
          lead_time_days: Number(leadDays),
          notes: notes.trim() || null,
        }),
      });
      void trackEvent({
        event_name: "quote_submitted",
        category_slug: rfq.category_slug,
        country_code: rfq.destination_country,
      });
      setNotice("Quotation submitted.");
      setUnitPrice("");
      setNotes("");
      void loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to submit quote.");
    } finally {
      setSubmittingQuote(false);
    }
  };

  const handleQuoteStatus = async (
    quoteId: string,
    status: "accepted" | "rejected" | "under_review" | "withdrawn"
  ) => {
    try {
      await apiFetch(`/quotes/${quoteId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setNotice(`Quote updated to ${status}.`);
      void loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update quote.");
    }
  };

  const handleCreateOrder = async (quote: QuoteOut) => {
    if (!rfq) return;
    try {
      await apiFetch("/orders", {
        method: "POST",
        body: JSON.stringify({
          quote_id: quote.id,
          payment_terms_note:
            "Offline bank-to-bank settlement (no live escrow or payment processing on AGROVERSE AI)",
        }),
      });
      void trackEvent({
        event_name: "order_agreed",
        category_slug: rfq.category_slug,
        country_code: rfq.destination_country,
      });
      router.push("/orders");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to create agreed order.");
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (error || !rfq) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <Link href="/rfqs" className="mb-4 inline-flex items-center gap-1.5 text-xs text-[#00d084]">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to RFQs
        </Link>
        <ErrorBanner error={error || new Error("RFQ not found or unauthorized")} />
      </div>
    );
  }

  const isBuyerOwner = org?.id === rfq.buyer_org_id || role === "admin";

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link href="/rfqs" className="inline-flex items-center gap-1.5 text-xs text-[#00d084] hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to RFQs
      </Link>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}

      <section className="panel mt-4 p-6">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill label={rfq.category_slug} tone="emerald" />
          {rfq.hs_code && (
            <span className="rounded bg-[#0a0f1e] px-2 py-0.5 font-mono text-xs text-slate-300">
              HS {rfq.hs_code}
            </span>
          )}
          <StatusPill label={rfq.status} tone="amber" />
          <DemoBadge isDemo={rfq.is_demo} />
        </div>
        <h1 className="mt-3 text-2xl font-bold text-white">{rfq.title}</h1>
        <dl className="mt-4 grid grid-cols-2 gap-3 rounded-lg bg-[#0a0f1e] p-4 text-xs sm:grid-cols-4">
          <div>
            <dt className="text-slate-400">Quantity</dt>
            <dd className="font-semibold text-white">{rfq.quantity} {rfq.unit}</dd>
          </div>
          <div>
            <dt className="text-slate-400">Destination</dt>
            <dd className="font-semibold text-white">{rfq.destination_country}</dd>
          </div>
          <div>
            <dt className="text-slate-400">Incoterm</dt>
            <dd className="font-semibold text-white">{rfq.incoterm || "Negotiable"}</dd>
          </div>
          <div>
            <dt className="text-slate-400">Target Price</dt>
            <dd className="font-semibold text-[#f59e0b]">
              {rfq.target_price_usd != null ? `$${rfq.target_price_usd} / ${rfq.unit}` : "Open"}
            </dd>
          </div>
        </dl>
        {rfq.description && (
          <p className="mt-3 text-sm text-slate-300">{rfq.description}</p>
        )}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="panel p-5">
          <h2 className="text-base font-semibold text-white">
            Quotations ({quotes.length})
          </h2>

          {role === "supplier" && (
            <form onSubmit={handleSubmitQuote} className="mt-4 space-y-3 rounded-lg border border-[#25334d] bg-[#0a0f1e] p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#00d084]">
                Submit Supplier Quote
              </h3>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label htmlFor="q-price" className="mb-1 block text-xs text-slate-300">
                    Unit Price (USD / {rfq.unit})
                  </label>
                  <input
                    id="q-price"
                    type="number"
                    step="0.01"
                    required
                    value={unitPrice}
                    onChange={(e) => setUnitPrice(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-qty" className="mb-1 block text-xs text-slate-300">
                    Quantity Offered ({rfq.unit})
                  </label>
                  <input
                    id="q-qty"
                    type="number"
                    required
                    value={qtyOffered}
                    onChange={(e) => setQtyOffered(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-moq" className="mb-1 block text-xs text-slate-300">
                    MOQ ({rfq.unit})
                  </label>
                  <input
                    id="q-moq"
                    type="number"
                    required
                    value={moqQty}
                    onChange={(e) => setMoqQty(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-lead" className="mb-1 block text-xs text-slate-300">
                    Lead Time (days)
                  </label>
                  <input
                    id="q-lead"
                    type="number"
                    required
                    value={leadDays}
                    onChange={(e) => setLeadDays(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div className="col-span-2">
                  <label htmlFor="q-inco" className="mb-1 block text-xs text-slate-300">
                    Incoterm
                  </label>
                  <select
                    id="q-inco"
                    value={incoterm}
                    onChange={(e) => setIncoterm(e.target.value)}
                    className="input-dark"
                  >
                    <option value="FOB">FOB</option>
                    <option value="CIF">CIF</option>
                    <option value="EXW">EXW</option>
                    <option value="FCA">FCA</option>
                  </select>
                </div>
              </div>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Origin port, grade, packing, validity..."
                className="input-dark"
              />
              <button type="submit" disabled={submittingQuote} className="btn-primary px-4 py-2 text-xs">
                {submittingQuote ? "Submitting..." : "Submit Quotation"}
              </button>
            </form>
          )}

          <div className="mt-4 space-y-3">
            {quotes.length === 0 ? (
              <EmptyState
                title="No quotes submitted yet"
                description="Supplier quotes will appear here once submitted."
              />
            ) : (
              quotes.map((q) => (
                <div key={q.id} className="rounded-lg border border-[#25334d] bg-[#0a0f1e] p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-bold text-[#f59e0b]">
                      ${q.unit_price_usd} USD / {q.unit}
                    </span>
                    <StatusPill
                      label={q.status}
                      tone={q.status === "accepted" ? "emerald" : q.status === "rejected" ? "rose" : "amber"}
                    />
                  </div>
                  <p className="mt-1 text-slate-300">
                    Offered: {q.quantity_offered} {q.unit} · MOQ: {q.moq_offered} {q.unit} · Lead: {q.lead_time_days}d · {q.incoterm}
                  </p>
                  {q.notes && <p className="mt-1 text-slate-400">{q.notes}</p>}

                  <div className="mt-3 flex flex-wrap gap-2">
                    {isBuyerOwner && (q.status === "submitted" || q.status === "under_review") && (
                      <>
                        <button
                          type="button"
                          onClick={() => void handleQuoteStatus(q.id, "accepted")}
                          className="btn-primary inline-flex items-center gap-1 px-3 py-1 text-xs"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleQuoteStatus(q.id, "under_review")}
                          className="btn-secondary px-3 py-1 text-xs"
                        >
                          Under Review
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleQuoteStatus(q.id, "rejected")}
                          className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-3 py-1 text-xs text-rose-200"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </>
                    )}
                    {isBuyerOwner && q.status === "accepted" && (
                      <button
                        type="button"
                        onClick={() => void handleCreateOrder(q)}
                        className="btn-amber px-3 py-1.5 text-xs"
                      >
                        Create Agreed Order Record →
                      </button>
                    )}
                    {role === "supplier" && q.status === "submitted" && (
                      <button
                        type="button"
                        onClick={() => void handleQuoteStatus(q.id, "withdrawn")}
                        className="btn-secondary px-3 py-1 text-xs"
                      >
                        Withdraw Quote
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="panel p-5">
          <h2 className="flex items-center gap-1.5 text-base font-semibold text-white">
            <Sparkles className="h-4 w-4 text-[#00d084]" /> Explainable Supplier Matches
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Powered by the deterministic/AI matching engine across HS code, origin corridor, MOQ, and verification tier.
          </p>

          <div className="mt-4 space-y-3">
            {!isBuyerOwner ? (
              <p className="text-xs text-slate-400">
                Ranked match lists are visible to the RFQ buyer organization.
              </p>
            ) : matches.length === 0 ? (
              <EmptyState
                title="No ranked matches returned"
                description="Matches appear when approved supplier products align with this RFQ's HS code and category."
              />
            ) : (
              matches.map((m, idx) => {
                const scoreVal = m.breakdown?.total_score ?? m.score ?? 0;
                return (
                  <div key={idx} className="rounded-lg border border-[#25334d] bg-[#0a0f1e] p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-white">
                        {m.company_name || "Matched Supplier"} — {m.product_name || m.product_title}
                      </span>
                      <span className="rounded-full bg-[#00d084]/15 px-2.5 py-0.5 font-mono text-[#00d084]">
                        Score {(scoreVal <= 1 ? scoreVal * 100 : scoreVal).toFixed(0)}%
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <DemoBadge isDemo={m.is_demo} />
                      <VerificationBadge status={m.verification_tier} scope="Supplier" />
                      {m.hs_code && <span className="font-mono text-slate-400">HS {m.hs_code}</span>}
                    </div>
                    {m.reasons && m.reasons.length > 0 && (
                      <ul className="mt-2 list-disc space-y-0.5 pl-4 text-slate-400">
                        {m.reasons.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
