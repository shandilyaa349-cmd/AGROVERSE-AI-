"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Download, Filter, Search, SlidersHorizontal } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { API_BASE_URL, AG_CATEGORIES, COMMON_COUNTRIES, COMMON_UNITS } from "@/lib/constants";
import { trackEvent } from "@/lib/analytics";
import { useAuth } from "@/lib/auth";
import type { PaginatedResponse, ProductOut } from "@/lib/types";
import { ProductCard } from "@/components/ProductCard";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

function ProductsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const searchParamsString = searchParams.toString();
  const { isAuthenticated } = useAuth();

  const [q, setQ] = useState(searchParams.get("q") || "");
  const [category, setCategory] = useState(searchParams.get("category") || "");
  const [originCountry, setOriginCountry] = useState(searchParams.get("origin_country") || "");
  const [destinationCountry, setDestinationCountry] = useState(searchParams.get("destination_country") || "");
  const [hsCode, setHsCode] = useState(searchParams.get("hs_code") || "");
  const [minMoq, setMinMoq] = useState("");
  const [maxMoq, setMaxMoq] = useState("");
  const [unit, setUnit] = useState("");
  const [availability, setAvailability] = useState("");
  const [verificationStatus, setVerificationStatus] = useState("");
  const [includeDemo, setIncludeDemo] = useState(true);
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<ProductOut[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [showFilters, setShowFilters] = useState(false);
  const selectedProducts = useRef(new Map<string, ProductOut>());
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<string | null>(null);
  const requestSequence = useRef(0);
  const syncingFromUrl = useRef(false);

  useEffect(() => {
    const params = new URLSearchParams(searchParamsString);
    syncingFromUrl.current = true;
    let active = true;
    Promise.resolve().then(() => {
      if (!active) return;
      setQ(params.get("q") || "");
      setCategory(params.get("category") || "");
      setOriginCountry(params.get("origin_country") || "");
      setDestinationCountry(params.get("destination_country") || "");
      setHsCode(params.get("hs_code") || "");
      setMinMoq(params.get("min_moq") || "");
      setMaxMoq(params.get("max_moq") || "");
      setUnit(params.get("unit") || "");
      setAvailability(params.get("availability") || "");
      setVerificationStatus(params.get("verification_status") || "");
      setIncludeDemo(params.get("include_demo") !== "false");
      setSort(params.get("sort") || "newest");
      const nextPage = Number(params.get("page") || "1");
      setPage(Number.isFinite(nextPage) && nextPage > 0 ? Math.floor(nextPage) : 1);
    });
    return () => {
      active = false;
    };
  }, [searchParamsString]);

  useEffect(() => {
    if (syncingFromUrl.current) {
      syncingFromUrl.current = false;
      return;
    }

    const params = new URLSearchParams(searchParamsString);
    const setOrDelete = (key: string, value: string | undefined) => {
      if (value) params.set(key, value);
      else params.delete(key);
    };
    setOrDelete("q", q.trim() || undefined);
    setOrDelete("category", category || undefined);
    setOrDelete("origin_country", originCountry || undefined);
    setOrDelete("destination_country", destinationCountry || undefined);
    setOrDelete("hs_code", hsCode.trim() || undefined);
    setOrDelete("min_moq", minMoq || undefined);
    setOrDelete("max_moq", maxMoq || undefined);
    setOrDelete("unit", unit || undefined);
    setOrDelete("availability", availability || undefined);
    setOrDelete("verification_status", verificationStatus || undefined);
    setOrDelete("include_demo", includeDemo ? undefined : "false");
    setOrDelete("sort", sort === "newest" ? undefined : sort);
    setOrDelete("page", page > 1 ? String(page) : undefined);

    const nextQuery = params.toString();
    if (nextQuery !== searchParamsString) {
      router.replace(`/products${nextQuery ? `?${nextQuery}` : ""}`, { scroll: false });
    }
  }, [
    availability,
    category,
    destinationCountry,
    hsCode,
    includeDemo,
    maxMoq,
    minMoq,
    originCountry,
    page,
    q,
    router,
    searchParamsString,
    sort,
    unit,
    verificationStatus,
  ]);

  const queryParams = useCallback(
    () => ({
      q: q.trim() || undefined,
      category: category || undefined,
      origin_country: originCountry || undefined,
      destination_country: destinationCountry || undefined,
      hs_code: hsCode.trim() || undefined,
      min_moq: minMoq || undefined,
      max_moq: maxMoq || undefined,
      unit: unit || undefined,
      availability: availability || undefined,
      verification_status: verificationStatus || undefined,
      include_demo: includeDemo,
      sort,
      page,
      page_size: 12,
    }),
    [
      q,
      category,
      originCountry,
      destinationCountry,
      hsCode,
      minMoq,
      maxMoq,
      unit,
      availability,
      verificationStatus,
      includeDemo,
      sort,
      page,
    ]
  );

  const fetchProducts = useCallback(async (signal?: AbortSignal) => {
    const requestId = ++requestSequence.current;
    setLoading(true);
    try {
      const qs = buildQueryString(queryParams());
      const res = await apiFetch<PaginatedResponse<ProductOut>>(`/products${qs}`, {
        auth: false,
        signal,
      });
      if (signal?.aborted || requestId !== requestSequence.current) return;
      setItems(res.items || []);
      setTotal(res.total || 0);
      setError(null);
      void trackEvent({
        event_name: "search_executed",
        category_slug: category || undefined,
        country_code: originCountry || undefined,
        metadata: { scope: "products", result_count: res.total || 0 },
      });
    } catch (err) {
      if (signal?.aborted || requestId !== requestSequence.current) return;
      setError(err);
    } finally {
      if (!signal?.aborted && requestId === requestSequence.current) {
        setLoading(false);
      }
    }
  }, [queryParams, category, originCountry]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    Promise.resolve().then(() => {
      if (active) void fetchProducts(controller.signal);
    });
    return () => {
      active = false;
      controller.abort();
    };
  }, [fetchProducts]);

  const toggleSelect = (id: string) => {
    const product = items.find((item) => item.id === id);
    if (product) selectedProducts.current.set(id, product);
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleExportCsv = () => {
    if (selectedIds.length) {
      const rows = selectedIds.map((id) => selectedProducts.current.get(id)).filter((p): p is ProductOut => Boolean(p));
      const cell = (value: unknown) => {
        const raw = String(value ?? "");
        const safe = /^[\s]*[=+@-]/.test(raw) ? "'" + raw : raw;
        return '"' + safe.replaceAll('"', '""') + '"';
      };
      const csv = [
        ["Product", "HS code", "Origin", "MOQ", "Unit", "Minimum price USD", "Maximum price USD", "Supplier", "Verification", "Demo"],
        ...rows.map((p) => [p.title, p.hs_code, p.origin_country, p.moq, p.unit, p.price_min_usd, p.price_max_usd, p.supplier_name, p.supplier_verification_status, p.is_demo ? "Yes" : "No"]),
      ].map((row) => row.map(cell).join(",")).join("\r\n");
      const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "agroverse-shortlist.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setFeedback(`Exported ${rows.length} selected products.`);
      return;
    }
    const qs = buildQueryString({
      ...queryParams(),
      page: undefined,
      page_size: undefined,
    });
    void trackEvent({
      event_name: "shortlist_exported",
      category_slug: category || undefined,
      metadata: { selected_count: selectedIds.length },
    });
    window.open(`${API_BASE_URL}/products/export${qs}`, "_blank", "noopener");
  };

  const handleSaveLead = async (product: ProductOut) => {
    if (!isAuthenticated) {
      setFeedback("Sign in to save products to Saved Leads.");
      return;
    }
    try {
      await apiFetch("/leads", {
        method: "POST",
        body: JSON.stringify({
          target_type: "product",
          target_id: product.id,
          notes: `Shortlisted product: ${product.title} (HS ${product.hs_code})`,
          tags: [product.category_slug, product.origin_country],
        }),
      });
      setFeedback(`Saved "${product.title}" to Saved Leads.`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not save lead.");
    }
  };

  const resetFilters = () => {
    setQ("");
    setCategory("");
    setOriginCountry("");
    setDestinationCountry("");
    setHsCode("");
    setMinMoq("");
    setMaxMoq("");
    setUnit("");
    setAvailability("");
    setVerificationStatus("");
    setIncludeDemo(true);
    setSort("newest");
    setPage(1);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            Find the right product
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Compare specifications, minimum orders and supplier details. Photography illustrates the commodity; request actual batch photos from the supplier.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowFilters((v) => !v)}
            aria-expanded={showFilters}
            aria-controls="product-filters"
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs lg:hidden"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            Filters
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="btn-amber inline-flex items-center gap-1.5 px-3.5 py-2 text-xs"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {selectedIds.length > 0 ? `Export shortlist (${selectedIds.length})` : "Export search results"}
          </button>
        </div>
      </div>

      {feedback && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2.5 text-xs text-[#00d084]">
          {feedback}
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[280px_1fr]">
        <aside
          id="product-filters"
          aria-label="Product filters"
          className={`panel h-fit space-y-4 p-4 ${showFilters ? "block" : "hidden lg:block"}`}
        >
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-white">
              <Filter className="h-4 w-4 text-[#00d084]" aria-hidden="true" />
              Search Filters
            </h2>
            <button
              type="button"
              onClick={resetFilters}
              className="text-xs text-[#00d084] hover:underline"
            >
              Reset
            </button>
          </div>

          <div>
            <label htmlFor="filter-q" className="mb-1 block text-xs text-slate-300">
              Keyword / Product
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
              <input
                id="filter-q"
                type="search"
                value={q}
                onChange={(e) => { setQ(e.target.value); setPage(1); }}
                placeholder="Basmati, cumin, sesame..."
                className="input-dark pl-8"
              />
            </div>
          </div>

          <div>
            <label htmlFor="filter-category" className="mb-1 block text-xs text-slate-300">
              Agricultural Category
            </label>
            <select
              id="filter-category"
              value={category}
              onChange={(e) => { setCategory(e.target.value); setPage(1); }}
              className="input-dark"
            >
              <option value="">All 10 Categories</option>
              {AG_CATEGORIES.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name}</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-hs" className="mb-1 block text-xs text-slate-300">
              HS Code Prefix
            </label>
            <input
              id="filter-hs"
              type="text"
              value={hsCode}
              onChange={(e) => { setHsCode(e.target.value); setPage(1); }}
              placeholder="e.g. 100630"
              className="input-dark font-mono"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-origin" className="mb-1 block text-xs text-slate-300">
                Origin Country
              </label>
              <select
                id="filter-origin"
                value={originCountry}
                onChange={(e) => { setOriginCountry(e.target.value); setPage(1); }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="filter-dest" className="mb-1 block text-xs text-slate-300">
                Destination
              </label>
              <select
                id="filter-dest"
                value={destinationCountry}
                onChange={(e) => { setDestinationCountry(e.target.value); setPage(1); }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-min-moq" className="mb-1 block text-xs text-slate-300">
                Min MOQ
              </label>
              <input
                id="filter-min-moq"
                type="number"
                min="0"
                value={minMoq}
                onChange={(e) => { setMinMoq(e.target.value); setPage(1); }}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="filter-max-moq" className="mb-1 block text-xs text-slate-300">
                Max MOQ
              </label>
              <input
                id="filter-max-moq"
                type="number"
                min="0"
                value={maxMoq}
                onChange={(e) => { setMaxMoq(e.target.value); setPage(1); }}
                className="input-dark"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-unit" className="mb-1 block text-xs text-slate-300">
                Unit
              </label>
              <select
                id="filter-unit"
                value={unit}
                onChange={(e) => { setUnit(e.target.value); setPage(1); }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_UNITS.map((u) => (
                  <option key={u} value={u}>{u}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="filter-avail" className="mb-1 block text-xs text-slate-300">
                Availability
              </label>
              <select
                id="filter-avail"
                value={availability}
                onChange={(e) => { setAvailability(e.target.value); setPage(1); }}
                className="input-dark"
              >
                <option value="">Any</option>
                <option value="in_stock">In Stock</option>
                <option value="seasonal">Seasonal</option>
                <option value="made_to_order">Made to Order</option>
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="filter-verif" className="mb-1 block text-xs text-slate-300">
              Verification Status
            </label>
            <select
              id="filter-verif"
              value={verificationStatus}
              onChange={(e) => { setVerificationStatus(e.target.value); setPage(1); }}
              className="input-dark"
            >
              <option value="">All</option>
              <option value="verified">Verified Only</option>
              <option value="pending">Pending</option>
              <option value="unverified">Unverified</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-sort" className="mb-1 block text-xs text-slate-300">
              Sort By
            </label>
            <select
              id="filter-sort"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
              className="input-dark"
            >
              <option value="newest">Newest</option>
              <option value="moq_asc">MOQ: Low to High</option>
              <option value="moq_desc">MOQ: High to Low</option>
            </select>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeDemo}
              onChange={(e) => { setIncludeDemo(e.target.checked); setPage(1); }}
              className="h-4 w-4 accent-[#00d084]"
            />
            Include demo listings
          </label>
        </aside>

        <section>
          <div className="mb-4 flex items-center justify-between text-xs text-slate-400">
            <span>{loading ? "Searching..." : `${total} listings found`}</span>
            {selectedIds.length > 0 && (
              <button
                type="button"
                onClick={() => setSelectedIds([])}
                className="text-[#f59e0b] hover:underline"
              >
                Clear selection ({selectedIds.length})
              </button>
            )}
          </div>

          {loading ? (
            <LoadingSkeleton rows={4} />
          ) : error ? (
            <ErrorBanner
              error={error}
              onRetry={() => {
                setLoading(true);
                void fetchProducts();
              }}
            />
          ) : items.length === 0 ? (
            <EmptyState
              title="No matching agricultural products"
              description="Try broadening your HS code, origin country, MOQ range, or include demo listings."
              action={
                <button type="button" onClick={resetFilters} className="btn-primary px-4 py-2 text-xs">
                  Clear Filters
                </button>
              }
            />
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((product) => (
                  <ProductCard
                    key={product.id}
                    product={product}
                    selected={selectedIds.includes(product.id)}
                    onToggleSelect={toggleSelect}
                    onSaveLead={(p) => void handleSaveLead(p)}
                  />
                ))}
              </div>
              {total > 12 && (
                <div className="mt-6 flex items-center justify-center gap-3">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="btn-secondary px-3 py-1.5 text-xs disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <span className="text-xs text-slate-300">Page {page}</span>
                  <button
                    type="button"
                    disabled={page * 12 >= total}
                    onClick={() => setPage((p) => p + 1)}
                    className="btn-secondary px-3 py-1.5 text-xs disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}

export default function ProductsPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-7xl px-4 py-8"><LoadingSkeleton rows={4} /></div>}>
      <ProductsContent />
    </Suspense>
  );
}
