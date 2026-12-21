"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  Bookmark,
  ClipboardList,
  FileText,
  MapPin,
  Plus,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import { AG_CATEGORIES, COMMON_COUNTRIES, getCountryName } from "@/lib/constants";
import type { PaginatedResponse, PublicRFQOut, QuoteOut, RFQOut, SavedLeadOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { useTradeSubmission } from "@/components/trade/useTradeSubmission";
import { localToday } from "@/lib/trade-validation";
import { useRouter } from "next/navigation";
import { RfqWizard } from "@/components/trade/RfqWizard";
import { readAskRfqFields } from "@/lib/trade-draft";

function RfqsContent() {
  const { t } = useI18n();
  const searchParams = useSearchParams();
  const router = useRouter();
  const { busy: mutating, run } = useTradeSubmission();
  const { isAuthenticated, loading: authLoading, role, org, canBuy, canSupply } = useAuth();

  const initialCompose =
    searchParams.get("compose") === "1" ||
    Boolean(searchParams.get("title")) ||
    Boolean(searchParams.get("hs_code"));
  const initialTab = searchParams.get("tab") === "quotes" ? "quotes" : searchParams.get("tab") === "public" ? "public" : "workspace";

  const [viewMode, setViewMode] = useState<"workspace" | "public" | "quotes">(initialTab);
  const [rfqs, setRfqs] = useState<(RFQOut | PublicRFQOut)[]>([]);
  const [myQuotes, setMyQuotes] = useState<QuoteOut[]>([]);
  const [savedRfqLeadMap, setSavedRfqLeadMap] = useState<Record<string, string>>({});
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [qFilter, setQFilter] = useState(searchParams.get("q") || "");
  const [categoryFilter, setCategoryFilter] = useState(searchParams.get("category") || "");
  const [hsFilter, setHsFilter] = useState(searchParams.get("hs_code") || "");
  const [destFilter, setDestFilter] = useState(searchParams.get("destination_country") || "");
  const [statusFilter, setStatusFilter] = useState("");
  const [sortFilter, setSortFilter] = useState("newest");
  const [includeDemo, setIncludeDemo] = useState(searchParams.get("include_demo") === "true");
  const [showFilters, setShowFilters] = useState(false);
  const [page, setPage] = useState(1);

  const [showForm, setShowForm] = useState(initialCompose);
  const [askFields, setAskFields] = useState<ReturnType<typeof readAskRfqFields>>({});
  const fromAsk = searchParams.get("from_ask") === "1";
  useEffect(() => {
    let active = true;
    if (fromAsk) Promise.resolve().then(() => { if (active) setAskFields(readAskRfqFields()); });
    return () => { active = false; };
  }, [fromAsk]);
  const [createNotice, setCreateNotice] = useState<string | null>(null);

  // My Quotes inline editing
  const [editingQuoteId, setEditingQuoteId] = useState<string | null>(null);
  const [editQuoteNotes, setEditQuoteNotes] = useState("");
  const [editQuoteValidUntil, setEditQuoteValidUntil] = useState("");
  const [savingQuoteId, setSavingQuoteId] = useState<string | null>(null);

  function changeTab(tab: "workspace" | "public" | "quotes") {
    const params = new URLSearchParams(searchParams.toString());
    if (tab === "workspace") params.delete("tab"); else params.set("tab", tab);
    setViewMode(tab); setPage(1); setStatusFilter("");
    router.push("/rfqs" + (params.size ? "?" + params.toString() : ""), { scroll: false });
  }
  const tab = searchParams.get("tab");
  useEffect(() => {
    const next = tab === "quotes" ? "quotes" : tab === "public" ? "public" : "workspace";
    void Promise.resolve().then(() => { setViewMode(next); setPage(1); });
  }, [tab]);

  const effectivePublicMode = !isAuthenticated || viewMode === "public";

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    apiFetch<SavedLeadOut[] | PaginatedResponse<SavedLeadOut>>("/leads?target_type=rfq")
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res) ? res : res.items || [];
        const map: Record<string, string> = {};
        for (const lead of list) map[lead.target_id] = lead.id;
        setSavedRfqLeadMap(map);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [isAuthenticated]);

  const loadData = useCallback(async () => {
    if (authLoading) return;
    setLoading(true);
    try {
      if (isAuthenticated && viewMode === "quotes") {
        const res = await apiFetch<QuoteOut[] | PaginatedResponse<QuoteOut>>(
          `/quotes${buildQueryString({ scope: "submitted", status: statusFilter || undefined })}`
        );
        const list = Array.isArray(res) ? res : res.items || [];
        setMyQuotes(list);
        setTotal(list.length);
        setError(null);
        return;
      }

      const qs = buildQueryString({
        q: qFilter.trim() || undefined,
        category: categoryFilter || undefined,
        hs_code: hsFilter.trim() || undefined,
        destination_country: destFilter || undefined,
        status: !effectivePublicMode && statusFilter ? statusFilter : undefined,
        include_demo: includeDemo,
        sort: sortFilter,
        page,
        page_size: 12,
      });
      const endpoint = effectivePublicMode ? `/rfqs/public${qs}` : `/rfqs${qs}`;
      const res = await apiFetch<
        PaginatedResponse<RFQOut | PublicRFQOut> | (RFQOut | PublicRFQOut)[]
      >(endpoint, { auth: !effectivePublicMode });
      const list = Array.isArray(res) ? res : res.items || [];
      setRfqs(list);
      setTotal(Array.isArray(res) ? list.length : res.total ?? list.length);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [
    authLoading,
    isAuthenticated,
    viewMode,
    effectivePublicMode,
    qFilter,
    categoryFilter,
    hsFilter,
    destFilter,
    statusFilter,
    includeDemo,
    sortFilter,
    page,
  ]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadData();
    });
    return () => {
      active = false;
    };
  }, [loadData]);

  const handleSaveRfqLead = async (rfq: RFQOut | PublicRFQOut) => {
    if (!isAuthenticated) {
      setCreateNotice("Sign in to shortlist buying leads.");
      return;
    }
    const existingId = savedRfqLeadMap[rfq.id];
    try {
      if (existingId) {
        await apiFetch(`/leads/${existingId}`, { method: "DELETE" });
        setSavedRfqLeadMap((prev) => {
          const next = { ...prev };
          delete next[rfq.id];
          return next;
        });
        setCreateNotice(`Removed "${rfq.title}" from Shortlist.`);
      } else {
        const created = await apiFetch<SavedLeadOut>("/leads", {
          method: "POST",
          body: JSON.stringify({
            target_type: "rfq",
            target_id: rfq.id,
            notes: `Buying lead: ${rfq.title} (${rfq.quantity} ${rfq.unit})`,
            tags: [rfq.category_slug, rfq.destination_country],
          }),
        });
        setSavedRfqLeadMap((prev) => ({ ...prev, [rfq.id]: created.id }));
        setCreateNotice(`Saved "${rfq.title}" to Shortlist.`);
      }
    } catch (err) {
      setCreateNotice(err instanceof Error ? err.message : "Failed to update shortlist.");
    }
  };

  const handleWithdrawQuote = async (quoteId: string) => {
    setSavingQuoteId(quoteId);
    setCreateNotice(null);
    try {
      await apiFetch(`/quotes/${quoteId}`, {
        method: "PATCH",
        body: JSON.stringify({ status: "withdrawn" }),
      });
      setCreateNotice("Quotation withdrawn.");
      await loadData();
    } catch (err) {
      setCreateNotice(err instanceof Error ? err.message : "Failed to withdraw quote.");
    } finally {
      setSavingQuoteId(null);
    }
  };

  const handleSaveQuoteRevision = async (quoteId: string) => {
    setSavingQuoteId(quoteId);
    setCreateNotice(null);
    try {
      await apiFetch(`/quotes/${quoteId}`, {
        method: "PATCH",
        body: JSON.stringify({
          notes: editQuoteNotes.trim(),
          valid_until: editQuoteValidUntil || null,
        }),
      });
      setEditingQuoteId(null);
      setCreateNotice("Quotation details updated.");
      await loadData();
    } catch (err) {
      setCreateNotice(err instanceof Error ? err.message : "Failed to update quote.");
    } finally {
      setSavingQuoteId(null);
    }
  };

  const resetFilters = () => {
    setQFilter("");
    setCategoryFilter("");
    setHsFilter("");
    setDestFilter("");
    setStatusFilter("");
    setSortFilter("newest");
    setIncludeDemo(false);
    setPage(1);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="directory-heading">
          <h1 className="text-2xl font-bold text-ink sm:text-3xl">
            {viewMode === "quotes"
              ? t("My Submitted Quotations")
              : effectivePublicMode
                ? t("Public Agricultural Buying Leads")
                : t("RFQ & Sourcing Workspace")}
          </h1>
          <p className="mt-1 text-xs text-muted">
            {viewMode === "quotes"
              ? "Track, update validity/notes, or withdraw your supplier quotations across RFQs."
              : effectivePublicMode
                ? "Browse open international agricultural buying requests. Sign in or join free to submit quotes or post a bulk RFQ."
                : "Strictly agricultural bulk RFQs. Suppliers see open RFQs to quote; buyers see their own RFQs, AI matches, and incoming quotes."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {viewMode !== "quotes" && (
            <button
              type="button"
              onClick={() => setShowFilters((v) => !v)}
              aria-expanded={showFilters}
              aria-controls="rfq-filters"
              className="btn-secondary inline-flex min-h-[44px] items-center gap-1.5 px-3 py-2 text-xs lg:hidden"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              {showFilters ? "Hide Filters" : "Filters"}
            </button>
          )}
          {isAuthenticated && (
            <div className="inline-flex rounded-lg border border-line bg-paper p-0.5 text-xs">
              <button
                type="button"
                onClick={() => {
                  changeTab("workspace");
                }}
                className={`min-h-[40px] sm:min-h-[32px] rounded-md px-3 py-1.5 font-medium transition-colors ${
                  viewMode === "workspace"
                    ? "bg-[#00d084]/15 font-semibold text-brand"
                    : "text-muted hover:text-ink"
                }`}
              >
                Workspace RFQs
              </button>
              <button
                type="button"
                onClick={() => {
                  changeTab("public");
                }}
                className={`min-h-[40px] sm:min-h-[32px] rounded-md px-3 py-1.5 font-medium transition-colors ${
                  viewMode === "public"
                    ? "bg-[#00d084]/15 font-semibold text-brand"
                    : "text-muted hover:text-ink"
                }`}
              >
                Public Buying Leads
              </button>
              {canSupply && (
                <button
                  type="button"
                  onClick={() => {
                    changeTab("quotes");
                  }}
                  className={`inline-flex min-h-[40px] sm:min-h-[32px] items-center gap-1 rounded-md px-3 py-1.5 font-medium transition-colors ${
                    viewMode === "quotes"
                      ? "bg-[#00d084]/15 font-semibold text-brand"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                  My Quotes
                </button>
              )}
            </div>
          )}

          {!isAuthenticated ? (
            <>
              <Link href="/auth/login?next=/rfqs" className="btn-secondary min-h-[44px] sm:min-h-[36px] px-3.5 py-2 text-xs">
                Sign In to Quote or Post
              </Link>
              <Link href="/auth/register" className="btn-primary min-h-[44px] sm:min-h-[36px] px-3.5 py-2 text-xs">
                Join Free
              </Link>
            </>
          ) : canBuy ? (
            <button
              type="button"
              onClick={() => setShowForm((v) => !v)}
              className="btn-primary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-4 py-2 text-xs"
            >
              <Plus className="h-4 w-4" /> New Agricultural RFQ
            </button>
          ) : null}
        </div>
      </div>

      {!isAuthenticated && (
        <div className="panel-elevated mt-4 flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="flex items-start gap-2.5">
            <ClipboardList className="mt-0.5 h-5 w-5 shrink-0 text-brand" aria-hidden="true" />
            <div className="text-xs text-muted">
              <p className="font-semibold text-ink">
                Sign in or Join Free to Quote or Post Bulk RFQs
              </p>
              <p className="mt-0.5">
                Buyer contact details stay protected until you register and engage on-platform.
              </p>
            </div>
          </div>
          <div className="flex gap-2">
            <Link href="/auth/login?next=%2Frfqs%3Fcompose%3D1" className="btn-secondary min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs">
              Sign In
            </Link>
            <Link href="/auth/register" className="btn-primary min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs">
              Join Free
            </Link>
          </div>
        </div>
      )}

      <details className="mt-4 rounded-lg border border-line bg-paper px-4 py-2.5 text-xs text-muted">
        <summary className="cursor-pointer font-medium text-brand">
          How RFQs, quotes, and orders work
        </summary>
        <p className="mt-2 leading-relaxed">
          An RFQ is a buyer request. A supplier quote is a proposal. After accepting a quote, the buyer can create an agreed order record.
          Confirm each party’s ability to complete the trade separately.
        </p>
      </details>

      {createNotice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2 text-xs font-medium text-brand">
          {createNotice}
        </div>
      )}

      {isAuthenticated && canBuy && showForm && (
        <RfqWizard key={fromAsk ? JSON.stringify(askFields) : "standard"} initial={{
          title: searchParams.get("title") || "",
          category_slug: searchParams.get("category") || "",
          hs_code: searchParams.get("hs_code") || "",
          quantity: searchParams.get("quantity") || "",
          unit: searchParams.get("unit") || "mt",
          origin_country_preference: searchParams.get("origin") || "",
          destination_country: searchParams.get("destination") || "",
          description: searchParams.get("description") || "",
          ...(fromAsk ? askFields : {}),
        }} onCancel={() => setShowForm(false)} onPublished={() => {
          setShowForm(false); setViewMode("workspace");
          setCreateNotice("Agricultural RFQ published."); void loadData();
        }} />
      )}

      {/* Search & Filters */}
      {viewMode !== "quotes" && (
        <div id="rfq-filters" className={`panel mt-6 p-4 ${showFilters ? "block" : "hidden lg:block"}`}>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="relative lg:col-span-2">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted" />
              <input
                type="search"
                aria-label="Search RFQs"
                value={qFilter}
                onChange={(e) => {
                  setQFilter(e.target.value);
                  setPage(1);
                }}
                placeholder="Search title, commodity, or specs..."
                className="input-dark pl-8"
              />
            </div>
            <select
              aria-label="Filter RFQs by category"
              value={categoryFilter}
              onChange={(e) => {
                setCategoryFilter(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="">All Categories</option>
              {AG_CATEGORIES.map((c) => (
                <option key={c.slug} value={c.slug}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              type="text"
              aria-label="Filter by HS code"
              value={hsFilter}
              onChange={(e) => {
                setHsFilter(e.target.value);
                setPage(1);
              }}
              placeholder="HS code (e.g. 1006)"
              className="input-dark font-mono"
            />
            <select
              aria-label="Filter by destination country"
              value={destFilter}
              onChange={(e) => {
                setDestFilter(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="">Any Destination</option>
              {COMMON_COUNTRIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {c.name}
                </option>
              ))}
            </select>
            {!effectivePublicMode ? (
              <select
                aria-label="Filter RFQs by status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              >
                <option value="">All Statuses</option>
                <option value="open">Open</option>
                <option value="quoted">Quoted</option>
                <option value="negotiating">Negotiating</option>
                <option value="awarded">Awarded</option>
                <option value="closed">Closed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            ) : (
              <select
                aria-label="Sort buying leads"
                value={sortFilter}
                onChange={(e) => {
                  setSortFilter(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              >
                <option value="newest">Newest First</option>
                <option value="quality_desc">Highest Quality Score</option>
                <option value="quantity_desc">Largest Quantity</option>
              </select>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-xs">
            <label className="flex cursor-pointer items-center gap-2 text-muted">
              <input
                type="checkbox"
                checked={includeDemo}
                onChange={(e) => {
                  setIncludeDemo(e.target.checked);
                  setPage(1);
                }}
                className="h-4 w-4 accent-[#00d084]"
              />
              Show sample fixtures
            </label>
            <button
              type="button"
              onClick={resetFilters}
              className="min-h-[36px] font-semibold text-brand hover:underline"
            >
              Reset Filters
            </button>
          </div>
        </div>
      )}

      {/* Results */}
      <div className="mt-6">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : error ? (
          <ErrorBanner error={error} onRetry={() => void loadData()} />
        ) : viewMode === "quotes" ? (
          myQuotes.length === 0 ? (
            <EmptyState
              title="No quotations submitted yet"
              description="Browse open agricultural buying leads and submit a quotation to manage it here."
              action={
                <button
                  type="button"
                  onClick={() => changeTab("public")}
                  className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
                >
                  Browse Public Buying Leads
                </button>
              }
            />
          ) : (
            <div className="space-y-3">
              {myQuotes.map((q) => {
                const canModify = q.status === "submitted" || q.status === "under_review";
                const isEditing = editingQuoteId === q.id;
                return (
                  <article key={q.id} className="panel p-5 text-xs">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusPill
                            label={q.status}
                            tone={q.status === "accepted" ? "emerald" : q.status === "rejected" || q.status === "withdrawn" ? "rose" : "amber"}
                          />
                          {q.rfq_status && <StatusPill label={`RFQ: ${q.rfq_status}`} tone="neutral" />}
                          <DemoBadge isDemo={q.is_demo} />
                        </div>
                        <h2 className="mt-2 text-sm font-semibold text-ink">
                          <Link href={`/rfqs/${q.rfq_id}`} className="hover:text-brand hover:underline">
                            {q.rfq_title || `RFQ ${q.rfq_id.slice(0, 8)}`}
                          </Link>
                        </h2>
                        <p className="mt-1 text-muted">
                          <strong className="text-warning">{q.currency || "USD"} {q.unit_price ?? q.unit_price_usd}/{q.unit}</strong> · Offered{" "}
                          {q.quantity_offered} {q.unit} (MOQ {q.moq_offered}) · {q.incoterm} · Lead {q.lead_time_days}d
                          {q.destination_country ? ` · Dest ${getCountryName(q.destination_country)}` : ""}
                        </p>
                        {q.valid_until && (
                          <p className="mt-1 text-muted">Valid until: {q.valid_until}</p>
                        )}
                        {q.notes && !isEditing && (
                          <p className="mt-1 text-muted">{q.notes}</p>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Link href={`/rfqs/${q.rfq_id}`} className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs">
                          Open RFQ
                        </Link>
                        {canModify && (
                          <>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingQuoteId(isEditing ? null : q.id);
                                setEditQuoteNotes(q.notes || "");
                                setEditQuoteValidUntil(q.valid_until || "");
                              }}
                              className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs"
                            >
                              {isEditing ? "Cancel" : "Revise Notes / Validity"}
                            </button>
                            <button
                              type="button"
                              disabled={mutating || savingQuoteId === q.id}
                              onClick={() => void run(() => handleWithdrawQuote(q.id))}
                              className="min-h-[44px] sm:min-h-[34px] rounded-md border border-rose-500/40 bg-rose-950/50 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-900/50"
                            >
                              Withdraw
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {isEditing && (
                      <div className="mt-3 grid gap-2 border-t border-line pt-3 sm:grid-cols-[180px_1fr_auto]">
                        <input
                          type="date"
                          aria-label="Quote valid until" min={localToday()}
                          value={editQuoteValidUntil}
                          onChange={(e) => setEditQuoteValidUntil(e.target.value)}
                          className="input-dark"
                        />
                        <input
                          type="text"
                          aria-label="Quote notes" maxLength={2000}
                          value={editQuoteNotes}
                          onChange={(e) => setEditQuoteNotes(e.target.value)}
                          placeholder="Updated terms, port, or packing notes..."
                          className="input-dark"
                        />
                        <button
                          type="button"
                          disabled={mutating || savingQuoteId === q.id}
                          onClick={() => void run(() => handleSaveQuoteRevision(q.id))}
                          className="btn-primary min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs"
                        >
                          Save Revision
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )
        ) : rfqs.length === 0 ? (
          <EmptyState
            title="No matching live RFQs or buying leads"
            description={
              canBuy && !effectivePublicMode
                ? "Create your first agricultural RFQ above or enable sample fixtures."
                : "Try broadening your filters or enable sample fixtures to preview demonstration buying leads."
            }
            action={
              !includeDemo ? (
                <button
                  type="button"
                  onClick={() => {
                    setIncludeDemo(true);
                    setPage(1);
                  }}
                  className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
                >
                  Show sample fixtures
                </button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-2">
              {rfqs.map((rfq) => {
                const isPrivateRfq = "buyer_org_id" in rfq;
                const status = isPrivateRfq ? rfq.status : rfq.status || "open";
                const buyerVerification =
                  "buyer_verification_status" in rfq ? rfq.buyer_verification_status : undefined;
                const isSaved = Boolean(isAuthenticated && savedRfqLeadMap[rfq.id]);
                return (
                  <article key={rfq.id} className="panel flex flex-col justify-between p-5">
                    <div>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusPill label={rfq.category_slug} tone="emerald" />
                          {rfq.hs_code && (
                            <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-xs text-ink">
                              HS {rfq.hs_code}
                            </span>
                          )}
                          <DemoBadge isDemo={rfq.is_demo} />
                        </div>
                        <div className="flex items-center gap-1.5">
                          {buyerVerification && <VerificationBadge status={buyerVerification} />}
                          <StatusPill
                            label={status}
                            tone={status === "awarded" ? "emerald" : status === "cancelled" ? "rose" : "amber"}
                          />
                        </div>
                      </div>
                      <h2 className="mt-3 text-base font-semibold text-ink">
                        <Link href={`/rfqs/${rfq.id}`} className="hover:text-brand hover:underline">
                          {rfq.title}
                        </Link>
                      </h2>
                      <p className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted">
                        <span>
                          Qty: <strong className="text-ink">{rfq.quantity} {rfq.unit}</strong>
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="h-3 w-3 text-brand" aria-hidden="true" />
                          Dest: <strong className="text-ink">{getCountryName(rfq.destination_country)}</strong>
                        </span>
                        {rfq.incoterm ? `· ${rfq.incoterm}` : ""}
                        {rfq.target_price_usd != null
                          ? `· Target $${rfq.target_price_usd}/${rfq.unit}`
                          : ""}
                      </p>
                      {(rfq.description || ("specifications" in rfq && rfq.specifications)) && (
                        <p className="mt-2 line-clamp-2 text-xs text-muted">
                          {rfq.description || ("specifications" in rfq ? rfq.specifications : "")}
                        </p>
                      )}
                    </div>
                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs">
                      <div className="flex items-center gap-3 text-muted">
                        {typeof rfq.quote_count === "number" && (
                          <span>{rfq.quote_count} {rfq.quote_count === 1 ? "quote" : "quotes"}</span>
                        )}
                        {typeof rfq.quality_score === "number" && (
                          <span className="font-mono text-warning">
                            Quality {rfq.quality_score}%
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void handleSaveRfqLead(rfq)}
                          className={`inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium ${
                            isSaved
                              ? "border-[#00d084]/40 bg-[#00d084]/15 text-brand"
                              : "border-line bg-elevated text-ink hover:border-[#00d084]/40 hover:text-ink"
                          }`}
                        >
                          <Bookmark className="h-3 w-3" aria-hidden="true" />
                          {isSaved ? "Saved" : "Save"}
                        </button>
                        <Link href={`/rfqs/${rfq.id}`} className="btn-primary min-h-[44px] sm:min-h-[34px] px-3.5 py-1.5 text-xs">
                          {!isAuthenticated
                            ? "View Lead"
                            : canSupply && (!isPrivateRfq || rfq.buyer_org_id !== org?.id)
                              ? "Review RFQ & Quote"
                              : role === "supplier"
                                ? "Review RFQ & Quote"
                                : "View Matches & Quotes"}
                        </Link>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
            {(page > 1 || total > 12) && (
              <nav aria-label="RFQ pagination" className="mt-6 flex items-center justify-center gap-3 text-xs">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 disabled:opacity-40"
                >
                  Previous
                </button>
                <span className="text-muted">Page {page}</span>
                <button
                  type="button"
                  disabled={page * 12 >= total}
                  onClick={() => setPage((p) => p + 1)}
                  className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 disabled:opacity-40"
                >
                  Next
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default function RfqsPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-7xl px-4 py-8"><LoadingSkeleton rows={3} /></div>}>
      <RfqsContent />
    </Suspense>
  );
}
