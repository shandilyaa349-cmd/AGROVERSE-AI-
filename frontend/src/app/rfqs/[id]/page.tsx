"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  Bookmark,
  Building2,
  Calendar,
  CheckCircle2,
  Edit3,
  Package,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useTradeSubmission } from "@/components/trade/useTradeSubmission";
import { localToday, validTradeDecimal } from "@/lib/trade-validation";
import { apiFetch } from "@/lib/api";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";
import { WorkspaceReviewButton } from "@/components/WorkspaceReviewButton";
import { useAuth } from "@/lib/auth";
import { getCountryName } from "@/lib/constants";
import { trackEvent } from "@/lib/analytics";
import type {
  MatchResultOut,
  PaginatedResponse,
  ProductOut,
  PublicRFQOut,
  QuoteOut,
  RFQOut,
  SavedLeadOut,
} from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

export default function RfqDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { role, org, user, isAuthenticated, loading: authLoading, canSupply } = useAuth();

  const [rfq, setRfq] = useState<RFQOut | null>(null);
  const [publicRfq, setPublicRfq] = useState<PublicRFQOut | null>(null);
  const [quotes, setQuotes] = useState<QuoteOut[]>([]);
  const [matches, setMatches] = useState<MatchResultOut[]>([]);
  const [supplierProducts, setSupplierProducts] = useState<ProductOut[]>([]);
  const [savedLeadId, setSavedLeadId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [quoteSort, setQuoteSort] = useState<"price_asc" | "lead_asc" | "qty_desc">("price_asc");

  // Buyer edit state
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editQty, setEditQty] = useState("");
  const [editTargetPrice, setEditTargetPrice] = useState("");
  const [editTimeline, setEditTimeline] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [savingRfq, setSavingRfq] = useState(false);

  // Supplier quote state
  const [productId, setProductId] = useState("");
  const [unitPrice, setUnitPrice] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [specifications, setSpecifications] = useState("");
  const [revisionQuote, setRevisionQuote] = useState<QuoteOut | null>(null);
  const [qtyOffered, setQtyOffered] = useState("50");
  const [moqQty, setMoqQty] = useState("20");
  const [leadDays, setLeadDays] = useState("14");
  const [incoterm, setIncoterm] = useState("FOB");
  const [validUntil, setValidUntil] = useState("");
  const [notes, setNotes] = useState("");
  const [submittingQuote, setSubmittingQuote] = useState(false);

  const { busy: mutating, run } = useTradeSubmission();
  const [navigating, setNavigating] = useState(false);
  const orgId = org?.id;

  const loadAll = useCallback(async () => {
    if (authLoading) return;
    setLoading(true);
    if (!isAuthenticated || new URLSearchParams(window.location.search).get("public") === "1") {
      try {
        const found = await apiFetch<PublicRFQOut>(`/rfqs/public/${encodeURIComponent(id)}`, {
          auth: false,
        });
        setPublicRfq(found);
        setRfq(null);
        setError(null);
      } catch (err) {
        setPublicRfq(null);
        setError(err);
      } finally {
        setLoading(false);
      }
      return;
    }

    try {
      const rfqData = await apiFetch<RFQOut>(`/rfqs/${id}`);
      setRfq(rfqData);
      setPublicRfq(null);
      setQtyOffered(String(rfqData.quantity || "50"));
      setIncoterm(rfqData.incoterm || "FOB");
      setEditTitle(rfqData.title);
      setEditQty(String(rfqData.quantity));
      setEditTargetPrice(rfqData.target_price_usd != null ? String(rfqData.target_price_usd) : "");
      setEditTimeline(rfqData.delivery_timeline || "");
      setEditDescription(rfqData.description || "");
      setError(null);

      const quoteRes = await apiFetch<QuoteOut[] | { items: QuoteOut[] }>(`/rfqs/${id}/quotes`);
      setQuotes(Array.isArray(quoteRes) ? quoteRes : quoteRes.items || []);

      const leadsRes = await apiFetch<SavedLeadOut[] | PaginatedResponse<SavedLeadOut>>(
        "/leads?target_type=rfq"
      ).catch(() => []);
      const leadsList = Array.isArray(leadsRes) ? leadsRes : leadsRes.items || [];
      setSavedLeadId(leadsList.find((l) => l.target_id === id)?.id ?? null);

      if (orgId === rfqData.buyer_org_id || role === "admin") {
        const matchRes = await apiFetch<
          MatchResultOut[] | { matches?: MatchResultOut[]; items?: MatchResultOut[] }
        >(`/rfqs/${id}/matches`);
        const list = Array.isArray(matchRes)
          ? matchRes
          : matchRes.matches || matchRes.items || [];
        setMatches(list);
      }

      if (canSupply && orgId) {
        const prodRes = await apiFetch<PaginatedResponse<ProductOut>>(
          "/products?page=1&page_size=50"
        );
        setSupplierProducts(
          (prodRes.items || []).filter((p) => p.organization_id === orgId)
        );
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id, isAuthenticated, authLoading, orgId, role, canSupply]);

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

  const sortedQuotes = useMemo(() => {
    const copy = [...quotes];
    copy.sort((a, b) => {
      if (quoteSort === "lead_asc") return a.lead_time_days - b.lead_time_days;
      if (quoteSort === "qty_desc") {
        return Number(b.quantity_offered) - Number(a.quantity_offered);
      }
      return (a.currency || "USD").localeCompare(b.currency || "USD") ||
        Number(a.unit_price ?? a.unit_price_usd) - Number(b.unit_price ?? b.unit_price_usd);
    });
    return copy;
  }, [quotes, quoteSort]);
  const comparisonNotes = useMemo(() => {
    const groups = new Map<string, QuoteOut[]>();
    for (const q of quotes.filter(q => ["submitted", "under_review", "accepted"].includes(q.status))) {
      const key = [q.currency || "USD", q.unit, q.incoterm].join(" · ");
      groups.set(key, [...(groups.get(key) || []), q]);
    }
    return [...groups.entries()].map(([terms, rows]) => {
      const lowest = rows.reduce((a, b) => Number(a.unit_price ?? a.unit_price_usd) <= Number(b.unit_price ?? b.unit_price_usd) ? a : b);
      const missing = rows.filter(q => !q.specifications || !q.valid_until).length;
      const shortest = Math.min(...rows.map(q => q.lead_time_days));
      return { terms, lowest, count: rows.length, missing, shortest };
    });
  }, [quotes]);

  const handleToggleSaveRfq = async () => {
    if (!rfq) return;
    if (!isAuthenticated) {
      router.push(`/auth/login?next=${encodeURIComponent(`/rfqs/${rfq.id}`)}`);
      return;
    }
    try {
      if (savedLeadId) {
        await apiFetch(`/leads/${savedLeadId}`, { method: "DELETE" });
        setSavedLeadId(null);
        setNotice("Removed RFQ from Shortlist.");
      } else {
        const created = await apiFetch<SavedLeadOut>("/leads", {
          method: "POST",
          body: JSON.stringify({
            target_type: "rfq",
            target_id: rfq.id,
            notes: `Buying lead: ${rfq.title}`,
            tags: [rfq.category_slug, rfq.destination_country],
          }),
        });
        setSavedLeadId(created.id);
        setNotice("Saved RFQ to your Shortlist.");
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update shortlist.");
    }
  };

  const handlePatchRfq = async (payload: Record<string, unknown>, successMsg: string) => {
    if (!rfq) return;
    setSavingRfq(true);
    setNotice(null);
    try {
      const updated = await apiFetch<RFQOut>(`/rfqs/${rfq.id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      setRfq(updated);
      setEditing(false);
      setNotice(successMsg);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update RFQ.");
    } finally {
      setSavingRfq(false);
    }
  };

  const handleSaveEdit = (e: React.FormEvent) => {
    e.preventDefault();
    if (editTitle.trim().length < 4 || !validTradeDecimal(editQty, 3, 11) ||
      (editTargetPrice && !validTradeDecimal(editTargetPrice, 2, 10, true))) {
      setNotice("Enter a title of at least 4 characters, a positive quantity (up to 3 decimals) and a nonnegative price (up to 2 decimals).");
      return;
    }
    void run(() => handlePatchRfq(
      {
        title: editTitle.trim(),
        quantity: Number(editQty),
        target_price_usd: editTargetPrice ? Number(editTargetPrice) : null,
        delivery_timeline: editTimeline.trim() || null,
        description: editDescription.trim() || null,
      },
      "RFQ details updated."
    ));
  };

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rfq || submittingQuote) return;
    if (!validTradeDecimal(unitPrice, 2, 10) || !validTradeDecimal(qtyOffered, 3, 11) ||
      !validTradeDecimal(moqQty, 3, 11) || !/^\d+$/.test(leadDays) || Number(leadDays) < 1 ||
      Number(leadDays) > 365 || Number(moqQty) > Number(qtyOffered) ||
      Number(unitPrice) * Number(qtyOffered) > 999999999999.99 || !validUntil || validUntil < localToday() || notes.length > 2000) {
      setNotice("Check the price, quantities, quotation total, lead time (1–365 days) and validity date. MOQ cannot exceed the offered quantity.");
      return;
    }
    setSubmittingQuote(true);
    setNotice(null);
    try {
      await apiFetch(revisionQuote ? `/quotes/${revisionQuote.id}/revision` : `/rfqs/${rfq.id}/quotes`, {
        method: revisionQuote ? "PATCH" : "POST",
        body: JSON.stringify({
          product_id: productId || null,
          unit_price: Number(unitPrice), currency, specifications: specifications.trim() || null,
          ...(revisionQuote ? { expected_revision: revisionQuote.revision || 1 } : {}),
          quantity_offered: Number(qtyOffered),
          unit: rfq.unit,
          moq_offered: Number(moqQty),
          incoterm,
          lead_time_days: Number(leadDays),
          valid_until: validUntil || null,
          notes: notes.trim() || null,
        }),
      });
      void trackEvent({
        event_name: "quote_submitted",
        category_slug: rfq.category_slug,
        country_code: rfq.destination_country,
      });
      setNotice(revisionQuote ? "Quotation revised." : "Quotation submitted.");
      setRevisionQuote(null); setSpecifications(""); setCurrency("USD");
      setUnitPrice("");
      setProductId("");
      setValidUntil("");
      setNotes("");
      await loadAll();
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
    if (status === "accepted" && !window.confirm("Accept this quotation and award the RFQ? Other pending quotations will be declined.")) return;
    try {
      await apiFetch(`/quotes/${quoteId}`, {
        method: "PATCH",
        body: JSON.stringify({ status, confirmed: status === "accepted" }),
      });
      setNotice(`Quote updated to ${status.replaceAll("_", " ")}.`);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update quote.");
    }
  };

  const handleCreateOrder = async (quote: QuoteOut) => {
    if (!rfq || !window.confirm("Create an agreed order from this accepted quotation?")) return;
    try {
      const created = await apiFetch<{ id: string }>("/orders", {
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
      setNavigating(true);
      router.push(created?.id ? `/orders/${created.id}` : "/orders");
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

  // Anonymous public buying lead view via GET /rfqs/public/{id}
  if (publicRfq && (!isAuthenticated || (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("public") === "1"))) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <Link href="/rfqs" className="inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Buying Leads
        </Link>

        <section className="panel mt-4 p-6">
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill label={publicRfq.category_slug} tone="emerald" />
            {publicRfq.hs_code && (
              <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-xs text-ink">
                HS {publicRfq.hs_code}
              </span>
            )}
            <StatusPill label={publicRfq.status || "open"} tone="amber" />
            {publicRfq.buyer_verification_status && (
              <VerificationBadge status={publicRfq.buyer_verification_status} scope="Buyer" />
            )}
            <DemoBadge isDemo={publicRfq.is_demo} />
          </div>

          <h1 className="mt-3 text-2xl font-bold text-ink">{publicRfq.title}</h1>

          <dl className="mt-4 grid grid-cols-2 gap-3 rounded-lg border border-line bg-canvas p-4 text-xs sm:grid-cols-4">
            <div>
              <dt className="text-muted">Quantity</dt>
              <dd className="font-semibold text-ink">{publicRfq.quantity} {publicRfq.unit}</dd>
            </div>
            <div>
              <dt className="text-muted">Destination</dt>
              <dd className="font-semibold text-ink">{getCountryName(publicRfq.destination_country)}</dd>
            </div>
            <div>
              <dt className="text-muted">Incoterm</dt>
              <dd className="font-semibold text-ink">{publicRfq.incoterm || "Negotiable"}</dd>
            </div>
            <div>
              <dt className="text-muted">Target Price</dt>
              <dd className="font-semibold text-warning">
                {publicRfq.target_price_usd != null
                  ? `$${publicRfq.target_price_usd} / ${publicRfq.unit}`
                  : "Open"}
              </dd>
            </div>
          </dl>

          {publicRfq.delivery_timeline && (
            <p className="mt-2 text-xs text-muted">
              Delivery Timeline: <strong className="text-ink">{publicRfq.delivery_timeline}</strong>
            </p>
          )}

          {(publicRfq.specifications || publicRfq.description) && (
            <p className="mt-4 text-sm text-muted">
              {publicRfq.specifications || publicRfq.description}
            </p>
          )}

          <div className="panel-elevated mt-6 flex flex-wrap items-center justify-between gap-3 p-4">
            <div className="text-xs text-muted">
              <p className="font-semibold text-ink">Want to quote this buyer requirement?</p>
              <p className="mt-0.5">Sign in or join free as an agricultural supplier to submit a structured quotation.</p>
            </div>
            <div className="flex gap-2">
              <Link href={`/auth/login?next=${encodeURIComponent(`/rfqs/${id}`)}`} className="btn-secondary min-h-[44px] sm:min-h-[36px] px-3.5 py-2 text-xs">
                Sign In
              </Link>
              <Link href="/auth/register" className="btn-primary min-h-[44px] sm:min-h-[36px] px-3.5 py-2 text-xs">
                Join Free to Quote
              </Link>
            </div>
          </div>
        </section>
      </div>
    );
  }

  if (error || !rfq) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <Link href="/rfqs" className="mb-4 inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to RFQs
        </Link>
        <ErrorBanner error={error || new Error("RFQ not found or unauthorized")} />
      </div>
    );
  }

  const isBuyerOwner = org?.id === rfq.buyer_org_id || role === "admin";
  const canSubmitQuote =
    canSupply &&
    org?.id !== rfq.buyer_org_id &&
    ["open", "quoted", "negotiating"].includes(rfq.status);
  const canEditOrClose =
    isBuyerOwner && !["awarded", "closed", "cancelled"].includes(rfq.status);

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link href="/rfqs" className="inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to RFQs
      </Link>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}

      <section className="panel mt-4 p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill label={rfq.category_slug} tone="emerald" />
              {rfq.hs_code && (
                <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-xs text-ink">
                  HS {rfq.hs_code}
                </span>
              )}
              <StatusPill
                label={rfq.status}
                tone={rfq.status === "awarded" ? "emerald" : rfq.status === "cancelled" ? "rose" : "amber"}
              />
              <DemoBadge isDemo={rfq.is_demo} />
            </div>
            <h1 className="mt-3 text-2xl font-bold text-ink">{rfq.title}</h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {user?.id === rfq.buyer_user_id && org?.id === rfq.buyer_org_id &&
              <WorkspaceShareButton kind="rfq" id={rfq.id} title={rfq.title} />}
            <button
              type="button"
              disabled={mutating || navigating} onClick={() => void run(handleToggleSaveRfq)}
              className={`inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 rounded-md border px-3 py-1.5 text-xs font-medium ${
                savedLeadId
                  ? "border-[#00d084]/40 bg-[#00d084]/15 text-brand"
                  : "border-line bg-elevated text-ink hover:border-[#00d084]/40 hover:text-ink"
              }`}
            >
              <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
              {savedLeadId ? "Shortlisted" : "Save Lead"}
            </button>
            {canEditOrClose && (
              <>
                <button
                  type="button"
                  disabled={savingRfq || mutating}
                  onClick={() => setEditing((v) => !v)}
                  className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 px-3 py-1.5 text-xs"
                >
                  <Edit3 className="h-3.5 w-3.5" /> {editing ? "Cancel Edit" : "Edit RFQ"}
                </button>
                <button
                  type="button"
                  disabled={savingRfq || mutating}
                  onClick={() => void run(() => handlePatchRfq({ status: "closed" }, "RFQ marked as closed."))}
                  className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs"
                >
                  Close RFQ
                </button>
                <button
                  type="button"
                  disabled={savingRfq || mutating}
                  onClick={() => { if (window.confirm("Cancel this RFQ?")) void run(() => handlePatchRfq({ status: "cancelled" }, "RFQ cancelled.")); }}
                  className="min-h-[44px] sm:min-h-[34px] rounded-md border border-rose-500/40 bg-rose-950/50 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-900/50"
                >
                  Cancel RFQ
                </button>
              </>
            )}
          </div>
        </div>

        {editing ? (
          <form onSubmit={handleSaveEdit} className="mt-4 space-y-3 rounded-lg border border-line bg-canvas p-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="sm:col-span-2">
                <label htmlFor="edit-rfq-title" className="mb-1 block text-xs text-muted">
                  RFQ Title
                </label>
                <input
                  id="edit-rfq-title"
                  required
                  minLength={4}
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="edit-rfq-qty" className="mb-1 block text-xs text-muted">
                  Quantity ({rfq.unit})
                </label>
                <input
                  id="edit-rfq-qty"
                  type="number"
                  required
                  min="0.001" step="0.001"
                  value={editQty}
                  onChange={(e) => setEditQty(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="edit-rfq-price" className="mb-1 block text-xs text-muted">
                  Target Price (USD)
                </label>
                <input
                  id="edit-rfq-price"
                  type="number" min="0"
                  step="0.01"
                  value={editTargetPrice}
                  onChange={(e) => setEditTargetPrice(e.target.value)}
                  className="input-dark"
                />
              </div>
            </div>
            <div>
              <label htmlFor="edit-rfq-timeline" className="mb-1 block text-xs text-muted">
                Delivery Timeline
              </label>
              <input
                id="edit-rfq-timeline"
                value={editTimeline}
                onChange={(e) => setEditTimeline(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="edit-rfq-desc" className="mb-1 block text-xs text-muted">
                Specifications
              </label>
              <textarea
                id="edit-rfq-desc"
                rows={3}
                value={editDescription}
                onChange={(e) => setEditDescription(e.target.value)}
                className="input-dark"
              />
            </div>
            <div className="flex gap-2">
              <button type="submit" disabled={savingRfq || mutating} className="btn-primary min-h-[44px] sm:min-h-[34px] px-4 py-1.5 text-xs">
                {savingRfq ? "Saving…" : "Save Changes"}
              </button>
              <button type="button" onClick={() => setEditing(false)} className="btn-secondary min-h-[44px] sm:min-h-[34px] px-4 py-1.5 text-xs">
                Discard
              </button>
            </div>
          </form>
        ) : (
          <>
            <dl className="mt-4 grid grid-cols-2 gap-3 rounded-lg border border-line bg-canvas p-4 text-xs sm:grid-cols-4">
              <div>
                <dt className="text-muted">Quantity</dt>
                <dd className="font-semibold text-ink">{rfq.quantity} {rfq.unit}</dd>
              </div>
              <div>
                <dt className="text-muted">Destination</dt>
                <dd className="font-semibold text-ink">{getCountryName(rfq.destination_country)}</dd>
              </div>
              <div>
                <dt className="text-muted">Incoterm</dt>
                <dd className="font-semibold text-ink">{rfq.incoterm || "Negotiable"}</dd>
              </div>
              <div>
                <dt className="text-muted">Target Price</dt>
                <dd className="font-semibold text-warning">
                  {rfq.target_price_usd != null ? `$${rfq.target_price_usd} / ${rfq.unit}` : "Open"}
                </dd>
              </div>
            </dl>
            {rfq.delivery_timeline && (
              <p className="mt-2 text-xs text-muted">
                Delivery Timeline: <strong className="text-ink">{rfq.delivery_timeline}</strong>
              </p>
            )}
            {rfq.description && (
              <p className="mt-3 text-sm text-muted">{rfq.description}</p>
            )}
          </>
        )}
      </section>

      {/* Side-by-Side Quote Comparison Table */}
      {sortedQuotes.length > 0 && (
        <section className="panel mt-6 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-ink">
                Side-by-Side Quote Comparison ({sortedQuotes.length})
              </h2>
              <p className="text-xs text-muted">
                Compare price, delivery, specifications and verification. Prices are grouped by currency without conversion.
              </p>
            </div>
            <select
              aria-label="Sort quotes"
              value={quoteSort}
              onChange={(e) =>
                setQuoteSort(e.target.value as "price_asc" | "lead_asc" | "qty_desc")
              }
              className="input-dark max-w-[200px] text-xs"
            >
              <option value="price_asc">Price within currency</option>
              <option value="lead_asc">Shortest Lead Time</option>
              <option value="qty_desc">Highest Quantity Offered</option>
            </select>
          </div>
          {isBuyerOwner && comparisonNotes.length > 0 && <div className="mb-4 rounded-lg bg-elevated p-3 text-sm">
            <h3 className="font-semibold text-brand">Comparison summary</h3>
            {comparisonNotes.map(({ terms, lowest, count, missing, shortest }) => <p key={terms} className="mt-1">
              {terms} · {count} quote{count === 1 ? "" : "s"} · Lowest unit price {lowest.currency || "USD"} {lowest.unit_price ?? lowest.unit_price_usd}
              {lowest.supplier_company_name ? " from " + lowest.supplier_company_name : ""} · Shortest lead {shortest} days.
              {missing > 0 ? " " + missing + " quote(s) lack specifications or validity." : ""}
            </p>)}
            <p className="mt-1 text-xs">Based on submitted terms. Check quantity, delivery and specifications before accepting.</p>
          </div>}
          <div className="quote-comparison overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-xs">
              <thead className="border-b border-line text-[11px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="py-2 pr-3">Supplier</th>
                  <th className="py-2 pr-3">Unit Price</th>
                  <th className="py-2 pr-3">Qty / MOQ</th>
                  <th className="py-2 pr-3">Incoterm</th>
                  <th className="py-2 pr-3">Lead Time</th>
                  <th className="py-2 pr-3">Specifications</th>
                  <th className="py-2 pr-3">Valid Until</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#25334d]">
                {sortedQuotes.map((q) => (
                  <tr key={q.id}>
                    <td data-label="Supplier" className="py-2.5 pr-3">
                      {q.supplier_company_id ? (
                        <Link
                          href={`/companies/${q.supplier_company_id}`}
                          className="font-semibold text-brand hover:underline"
                        >
                          {q.supplier_company_name || "Supplier"}
                        </Link>
                      ) : (
                        <span className="font-semibold text-ink">
                          {q.supplier_company_name || "Supplier"}
                        </span>
                      )}
                      {q.supplier_verification_status && (
                        <div className="mt-1">
                          <VerificationBadge status={q.supplier_verification_status} />
                        </div>
                      )}
                    </td>
                    <td data-label="Unit price" className="py-2.5 pr-3 font-mono font-semibold text-warning">
                      {q.currency || "USD"} {q.unit_price ?? q.unit_price_usd}/{q.unit}
                    </td>
                    <td data-label="Quantity" className="py-2.5 pr-3 text-ink">
                      {q.quantity_offered} {q.unit}
                      <span className="block text-[11px] text-muted">
                        MOQ {q.moq_offered} {q.unit}
                      </span>
                    </td>
                    <td data-label="Trade term" className="py-2.5 pr-3 text-ink">{q.incoterm}</td>
                    <td data-label="Lead time" className="py-2.5 pr-3 text-ink">{q.lead_time_days} days</td>
                    <td data-label="Specifications" className="max-w-[220px] py-2.5 pr-3">{q.specifications || "Not provided"}</td>
                    <td data-label="Valid until" className="py-2.5 pr-3 text-muted">{q.valid_until || "—"}</td>
                    <td data-label="Status" className="py-2.5 pr-3">
                      <StatusPill
                        label={q.status}
                        tone={q.status === "accepted" ? "emerald" : q.status === "rejected" || q.status === "withdrawn" ? "rose" : "amber"}
                      />
                    </td>
                    <td data-label="Action" className="py-2.5">
                      {isBuyerOwner && (q.status === "submitted" || q.status === "under_review") ? (
                        <div className="flex gap-1">
                          <button
                            type="button"
                            disabled={mutating || navigating} onClick={() => void run(() => handleQuoteStatus(q.id, "accepted"))}
                            className="btn-primary min-h-[40px] sm:min-h-[30px] px-2.5 py-1 text-[11px]"
                          >
                            Accept
                          </button>
                          <button
                            type="button"
                            disabled={mutating || navigating} onClick={() => void run(() => handleQuoteStatus(q.id, "rejected"))}
                            className="min-h-[40px] sm:min-h-[30px] rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-900/50"
                          >
                            Reject
                          </button>
                        </div>
                      ) : isBuyerOwner && q.status === "accepted" ? (
                        <button
                          type="button"
                          disabled={mutating || navigating} onClick={() => void run(() => handleCreateOrder(q))}
                          className="btn-amber min-h-[40px] sm:min-h-[30px] px-2.5 py-1 text-[11px]"
                        >
                          Create Order →
                        </button>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="panel p-5">
          <h2 className="text-base font-semibold text-ink">
            Quotations ({quotes.length})
          </h2>

          {((canSubmitQuote && !quotes.some(q => q.supplier_org_id === org?.id && ["submitted", "under_review", "accepted"].includes(q.status))) || revisionQuote) && (
            <form onSubmit={e => { e.preventDefault(); void run(() => handleSubmitQuote(e)); }} className="mt-4 space-y-3 rounded-lg border border-line bg-canvas p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-brand">
                {revisionQuote ? "Revise quotation" : "Submit Supplier Quote"}
              </h3>
              <div className="grid grid-cols-2 gap-2.5">
                {supplierProducts.length > 0 && (
                  <div className="col-span-2">
                    <label htmlFor="q-prod" className="mb-1 block text-xs text-muted">
                      Link Catalog Product (optional)
                    </label>
                    <select
                      id="q-prod"
                      value={productId}
                      onChange={(e) => setProductId(e.target.value)}
                      className="input-dark"
                    >
                      <option value="">Custom quote (no linked listing)</option>
                      {supplierProducts.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.title} (HS {p.hs_code})
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <div>
                  <label htmlFor="q-price" className="mb-1 block text-xs text-muted">
                    Unit price / {rfq.unit}
                  </label>
                  <input
                    id="q-price"
                    min="0.01"
                    type="number"
                    step="0.01"
                    required
                    value={unitPrice}
                    onChange={(e) => setUnitPrice(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-currency" className="mb-1 block text-xs">Currency</label>
                  <select id="q-currency" className="input-dark" value={currency} onChange={e => setCurrency(e.target.value)}>
                    {["USD", "EUR", "GBP", "INR", "AED"].map(c => <option key={c}>{c}</option>)}
                  </select>
                </div>
                <div>
                  <label htmlFor="q-qty" className="mb-1 block text-xs text-muted">
                    Quantity Offered ({rfq.unit})
                  </label>
                  <input
                    id="q-qty"
                    type="number" min="0.001" step="0.001"
                    required
                    value={qtyOffered}
                    onChange={(e) => setQtyOffered(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-moq" className="mb-1 block text-xs text-muted">
                    MOQ ({rfq.unit})
                  </label>
                  <input
                    id="q-moq"
                    type="number" min="0.001" step="0.001"
                    required
                    value={moqQty}
                    onChange={(e) => setMoqQty(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-lead" className="mb-1 block text-xs text-muted">
                    Lead Time (days)
                  </label>
                  <input
                    id="q-lead"
                    type="number" min="1" max="365" step="1"
                    required
                    value={leadDays}
                    onChange={(e) => setLeadDays(e.target.value)}
                    className="input-dark"
                  />
                </div>
                <div>
                  <label htmlFor="q-inco" className="mb-1 block text-xs text-muted">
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
                    <option value="CFR">CFR</option>
                    <option value="EXW">EXW</option>
                    <option value="FCA">FCA</option>
                    <option value="DDP">DDP</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="q-valid" className="mb-1 block text-xs text-muted">
                    Valid until
                  </label>
                  <input
                    id="q-valid"
                    min={localToday()} required
                    type="date"
                    value={validUntil}
                    onChange={(e) => setValidUntil(e.target.value)}
                    className="input-dark"
                  />
                </div>
              </div>
              <label className="block text-xs">Available specifications
                <textarea className="input-dark" rows={3} maxLength={4000} value={specifications}
                  onChange={e => setSpecifications(e.target.value)} placeholder="Grade, moisture, packaging and certificates" />
              </label>
              <textarea
                aria-label="Additional quotation notes"
                rows={2} maxLength={2000}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Origin port, grade, packing, phytosanitary terms..."
                className="input-dark"
              />
              <button type="submit" disabled={submittingQuote || mutating} className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs">
                {submittingQuote ? "Saving…" : revisionQuote ? "Save revision" : "Submit Quotation"}
              </button>
              {revisionQuote && <button type="button" className="btn-secondary" onClick={() => setRevisionQuote(null)}>Cancel revision</button>}
            </form>
          )}

          <div className="mt-4 space-y-3">
            {sortedQuotes.length === 0 ? (
              <EmptyState
                title="No quotes submitted yet"
                description="Supplier quotes will appear here once submitted."
              />
            ) : (
              sortedQuotes.map((q) => (
                <div key={q.id} className="rounded-lg border border-line bg-canvas p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-bold text-warning">
                      {q.currency || "USD"} {q.unit_price ?? q.unit_price_usd} / {q.unit}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {q.supplier_verification_status && (
                        <VerificationBadge status={q.supplier_verification_status} />
                      )}
                      <StatusPill
                        label={q.status}
                        tone={q.status === "accepted" ? "emerald" : q.status === "rejected" || q.status === "withdrawn" ? "rose" : "amber"}
                      />
                    </div>
                  </div>

                  {(q.supplier_company_name || q.supplier_company_id) && (
                    <p className="mt-1.5 flex items-center gap-1.5 text-xs font-semibold text-brand">
                      <Building2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      {q.supplier_company_id ? (
                        <Link href={`/companies/${q.supplier_company_id}`} className="hover:underline">
                          {q.supplier_company_name || "View Supplier Storefront"}
                        </Link>
                      ) : (
                        <span>{q.supplier_company_name}</span>
                      )}
                      {q.supplier_country && (
                        <span className="font-normal text-muted">
                          ({getCountryName(q.supplier_country)})
                        </span>
                      )}
                    </p>
                  )}

                  {q.product_id && (
                    <p className="mt-1 flex items-center gap-1 text-xs text-muted">
                      <Package className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
                      Linked listing:{" "}
                      <Link href={`/products/${q.product_id}`} className="font-medium text-brand hover:underline">
                        {q.product_title || "View Product"}
                      </Link>
                    </p>
                  )}

                  <p className="mt-1.5 text-muted">
                    Offered: {q.quantity_offered} {q.unit} · MOQ: {q.moq_offered} {q.unit} · Lead: {q.lead_time_days}d · {q.incoterm}
                  </p>
                  {q.valid_until && (
                    <p className="mt-1 inline-flex items-center gap-1 text-[11px] text-muted">
                      <Calendar className="h-3 w-3" aria-hidden="true" />
                      Valid until: {q.valid_until}
                    </p>
                  )}
                  <p className="mt-1">Revision {q.revision || 1} · Specifications: {q.specifications || "Not provided"}</p>
                  {q.notes && <p className="mt-1 text-muted">{q.notes}</p>}

                  <div className="mt-3 flex flex-wrap gap-2">
                    {isBuyerOwner && <Link className="btn-secondary" href={`/inquiries?compose=1&rfq_id=${rfq.id}&supplier_org_id=${q.supplier_org_id}`}>Message supplier</Link>}
                    {q.supplier_org_id === org?.id && ["submitted", "under_review"].includes(q.status) && <button type="button" className="btn-secondary" onClick={() => {
                      setRevisionQuote(q); setUnitPrice(String(q.unit_price ?? q.unit_price_usd)); setCurrency(q.currency || "USD");
                      setQtyOffered(String(q.quantity_offered)); setMoqQty(String(q.moq_offered)); setLeadDays(String(q.lead_time_days));
                      setIncoterm(q.incoterm); setValidUntil(q.valid_until || ""); setNotes(q.notes || "");
                      setSpecifications(q.specifications || ""); setProductId(q.product_id || "");
                    }}>Revise quote</button>}
                    {q.supplier_org_id === org?.id && <Link className="btn-secondary" href={`/inquiries?compose=1&rfq_id=${rfq.id}`}>Message buyer</Link>}
                    {isBuyerOwner && (q.status === "submitted" || q.status === "under_review") && (
                      <>
                        <WorkspaceReviewButton action="quote_accept" target={q.id} />
                        <button
                          type="button"
                          disabled={mutating || navigating} onClick={() => void run(() => handleQuoteStatus(q.id, "accepted"))}
                          className="btn-primary inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 px-3 py-1 text-xs"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                        </button>
                        <button
                          type="button"
                          disabled={mutating || navigating || q.status === "under_review"} onClick={() => void run(() => handleQuoteStatus(q.id, "under_review"))}
                          className="btn-secondary min-h-[44px] sm:min-h-[32px] px-3 py-1 text-xs"
                        >
                          Under Review
                        </button>
                        <button
                          type="button"
                          disabled={mutating || navigating} onClick={() => void run(() => handleQuoteStatus(q.id, "rejected"))}
                          className="inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 rounded border border-rose-500/40 bg-rose-950/50 px-3 py-1 text-xs font-medium text-rose-200 hover:bg-rose-900/50"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </>
                    )}
                    {isBuyerOwner && q.status === "accepted" && (
                      <button
                        type="button"
                        disabled={mutating || navigating} onClick={() => void run(() => handleCreateOrder(q))}
                        className="btn-amber min-h-[44px] sm:min-h-[32px] px-3 py-1.5 text-xs"
                      >
                        Create Agreed Order Record →
                      </button>
                    )}
                    {q.supplier_org_id === org?.id &&
                      (q.status === "submitted" || q.status === "under_review") && (
                        <button
                          type="button"
                          disabled={mutating || navigating} onClick={() => void run(() => handleQuoteStatus(q.id, "withdrawn"))}
                          className="btn-secondary min-h-[44px] sm:min-h-[32px] px-3 py-1 text-xs"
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
          <h2 className="flex items-center gap-1.5 text-base font-semibold text-ink">
            <Sparkles className="h-4 w-4 text-brand" /> Explainable Supplier Matches
          </h2>
          <p className="mt-1 text-xs text-muted">
            Powered by the deterministic/AI matching engine across HS code, origin corridor, MOQ, and verification tier.
          </p>

          <div className="mt-4 space-y-3">
            {!isBuyerOwner ? (
              <p className="text-xs text-muted">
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
                  <div key={idx} className="rounded-lg border border-line bg-canvas p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-ink">
                        {m.company_name || "Matched Supplier"} — {m.product_name || m.product_title}
                      </span>
                      <span className="rounded-full border border-[#00d084]/40 bg-[#00d084]/15 px-2.5 py-0.5 font-mono font-semibold text-brand">
                        Score {(scoreVal <= 1 ? scoreVal * 100 : scoreVal).toFixed(0)}%
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <DemoBadge isDemo={m.is_demo} />
                      <VerificationBadge status={m.verification_tier} scope="Supplier" />
                      {m.hs_code && <span className="font-mono text-muted">HS {m.hs_code}</span>}
                    </div>
                    {m.reasons && m.reasons.length > 0 && (
                      <ul className="mt-2 list-disc space-y-0.5 pl-4 text-muted">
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
