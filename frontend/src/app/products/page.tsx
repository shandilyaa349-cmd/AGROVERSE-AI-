"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Bookmark, Download, Filter, Search, SlidersHorizontal, X } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import {
  AGRI_CERTIFICATIONS,
  AG_CATEGORIES,
  COMMON_COUNTRIES,
  COMMON_UNITS,
} from "@/lib/constants";
import { trackEvent } from "@/lib/analytics";
import { usePublicData } from "@/lib/use-public-data";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import type { PaginatedResponse, ProductOut, SavedLeadOut } from "@/lib/types";
import { ProductCard } from "@/components/ProductCard";
import { PublicMarketListings, usePublicMarketPreview } from "@/components/PublicMarketListings";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { HsSuggestInput } from "@/components/HsSuggestInput";
import { PremiumServicesBanner } from "@/components/PremiumServicesBanner";
import { downloadMarkdownReport } from "@/lib/export-utils";

function liveCertification(value: string, includeDemo: boolean) {
  const key = value.toLowerCase().replace(/[^a-z0-9]/g, "");
  return !includeDemo && (key === "globalgapdemo" || key === "globalgap") ? "GLOBALG.A.P." : value;
}

function ProductsContent() {
  const { t } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const searchParamsString = searchParams.toString();
  const { isAuthenticated, canSupply } = useAuth();

  const [q, setQ] = useState(searchParams.get("q") || "");
  const [category, setCategory] = useState(searchParams.get("category") || "");
  const [originCountry, setOriginCountry] = useState(searchParams.get("origin_country") || "");
  const [destinationCountry, setDestinationCountry] = useState(
    searchParams.get("destination_country") || ""
  );
  const [hsCode, setHsCode] = useState(searchParams.get("hs_code") || "");
  const [minMoq, setMinMoq] = useState(searchParams.get("min_moq") || "");
  const [maxMoq, setMaxMoq] = useState(searchParams.get("max_moq") || "");
  const [minPriceUsd, setMinPriceUsd] = useState(searchParams.get("min_price_usd") || "");
  const [maxPriceUsd, setMaxPriceUsd] = useState(searchParams.get("max_price_usd") || "");
  const [certification, setCertification] = useState(liveCertification(
    searchParams.get("certification") || "", searchParams.get("include_demo") === "true"));
  const [legacyCertificationNotice, setLegacyCertificationNotice] = useState(
    () => /global\s*gap[\s._-]*demo/i.test(searchParams.get("certification") || "") && searchParams.get("include_demo") !== "true");
  const [unit, setUnit] = useState(searchParams.get("unit") || "");
  const [availability, setAvailability] = useState(searchParams.get("availability") || "");
  const [verificationStatus, setVerificationStatus] = useState(
    searchParams.get("verification_status") || ""
  );
  const [includeDemo, setIncludeDemo] = useState(searchParams.get("include_demo") === "true");
  const [sort, setSort] = useState(searchParams.get("sort") || "newest");
  const [page, setPage] = useState(() => {
    const p = Number(searchParams.get("page") || "1");
    return Number.isFinite(p) && p > 0 ? Math.floor(p) : 1;
  });

  const [showFilters, setShowFilters] = useState(false);
  const [savedProductLeadMap, setSavedProductLeadMap] = useState<Record<string, string>>({});
  const [exporting, setExporting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const syncingFromUrl = useRef(false);
  const resultsRef = useRef<HTMLElement>(null);
  const activeFilters = [
    { label: "Category", value: category, clear: () => setCategory("") },
    { label: "Origin", value: originCountry, clear: () => setOriginCountry("") },
    { label: "Destination", value: destinationCountry, clear: () => setDestinationCountry("") },
    { label: "HS code", value: hsCode, clear: () => setHsCode("") },
    { label: "Min order", value: minMoq, clear: () => setMinMoq("") },
    { label: "Max order", value: maxMoq, clear: () => setMaxMoq("") },
    { label: "Min USD", value: minPriceUsd, clear: () => setMinPriceUsd("") },
    { label: "Max USD", value: maxPriceUsd, clear: () => setMaxPriceUsd("") },
    { label: "Certification", value: certification, clear: () => setCertification("") },
    { label: "Unit", value: unit, clear: () => setUnit("") },
    { label: "Availability", value: availability, clear: () => setAvailability("") },
    { label: "Verification", value: verificationStatus, clear: () => setVerificationStatus("") },
    { label: "Sample fixtures", value: includeDemo ? "Included" : "", clear: () => setIncludeDemo(false) },
  ].filter((filter) => filter.value.trim());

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
      setMinPriceUsd(params.get("min_price_usd") || "");
      setMaxPriceUsd(params.get("max_price_usd") || "");
      const incomingCert = params.get("certification") || "";
      const demoEnabled = params.get("include_demo") === "true";
      if (/global\s*gap[\s._-]*demo/i.test(incomingCert) && !demoEnabled) {
        setLegacyCertificationNotice(true);
        params.set("certification", "GLOBALG.A.P.");
        params.delete("page");
        router.replace(`/products?${params.toString()}`, { scroll: false });
      }
      setCertification(liveCertification(incomingCert, demoEnabled));
      setUnit(params.get("unit") || "");
      setAvailability(params.get("availability") || "");
      setVerificationStatus(params.get("verification_status") || "");
      setIncludeDemo(params.get("include_demo") === "true");
      setSort(params.get("sort") || "newest");
      const nextPage = Number(params.get("page") || "1");
      setPage(Number.isFinite(nextPage) && nextPage > 0 ? Math.floor(nextPage) : 1);
    });
    return () => {
      active = false;
    };
  }, [searchParamsString, router]);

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
    setOrDelete("min_price_usd", minPriceUsd || undefined);
    setOrDelete("max_price_usd", maxPriceUsd || undefined);
    setOrDelete("certification", certification || undefined);
    setOrDelete("unit", unit || undefined);
    setOrDelete("availability", availability || undefined);
    setOrDelete("verification_status", verificationStatus || undefined);
    setOrDelete("include_demo", includeDemo ? "true" : undefined);
    setOrDelete("sort", sort === "newest" ? undefined : sort);
    setOrDelete("page", page > 1 ? String(page) : undefined);

    const nextQuery = params.toString();
    if (nextQuery !== searchParamsString) {
      const timer = window.setTimeout(() => {
        router.replace(`/products${nextQuery ? `?${nextQuery}` : ""}`, { scroll: false });
      }, 250);
      return () => window.clearTimeout(timer);
    }
  }, [
    availability,
    category,
    certification,
    destinationCountry,
    hsCode,
    includeDemo,
    maxMoq,
    maxPriceUsd,
    minMoq,
    minPriceUsd,
    originCountry,
    page,
    q,
    router,
    searchParamsString,
    sort,
    unit,
    verificationStatus,
  ]);

  // Load persisted product shortlist from PostgreSQL
  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    apiFetch<SavedLeadOut[] | PaginatedResponse<SavedLeadOut>>("/leads?target_type=product")
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res) ? res : res.items || [];
        const map: Record<string, string> = {};
        for (const lead of list) {
          map[lead.target_id] = lead.id;
        }
        setSavedProductLeadMap(map);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [isAuthenticated]);

  const queryParams = useCallback(
    () => ({
      q: q.trim() || undefined,
      category: category || undefined,
      origin_country: originCountry || undefined,
      destination_country: destinationCountry || undefined,
      hs_code: hsCode.trim() || undefined,
      min_moq: minMoq || undefined,
      max_moq: maxMoq || undefined,
      min_price_usd: minPriceUsd || undefined,
      max_price_usd: maxPriceUsd || undefined,
      certification: certification || undefined,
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
      minPriceUsd,
      maxPriceUsd,
      certification,
      unit,
      availability,
      verificationStatus,
      includeDemo,
      sort,
      page,
    ]
  );

  const { data, loading, error, retry } = usePublicData<PaginatedResponse<ProductOut>>(
    `/products${buildQueryString(queryParams())}`,
    250
  );
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  // Public price pages cannot substantiate certification, stock, geography or MOQ filters.
  const showPublicAlternatives = !loading && !error && items.length === 0 && !includeDemo &&
    (!q.trim() || /^(?:basmati\s+rice|rice|basmati)$/i.test(q.trim())) && (!category || category === "rice") &&
    !originCountry && !destinationCountry && !hsCode && !minMoq && !maxMoq && !minPriceUsd && !maxPriceUsd &&
    !unit && !availability && !verificationStatus;
  const publicPreview = usePublicMarketPreview(showPublicAlternatives);

  useEffect(() => {
    if (!data) return;
    void trackEvent({
      event_name: "search_executed",
      category_slug: category || undefined,
      country_code: originCountry || undefined,
      metadata: { scope: "products", result_count: data.total },
    });
  }, [data, category, originCountry]);

  const handleExportCsv = async () => {
    setExporting(true);
    setFeedback(null);
    const qs = buildQueryString({
      ...queryParams(),
      page: undefined,
      page_size: undefined,
    });
    void trackEvent({
      event_name: "shortlist_exported",
      category_slug: category || undefined,
      metadata: { result_count: total },
    });
    try {
      const blob = await apiFetch<Blob>(`/products/export${qs}`, {
        auth: isAuthenticated,
        responseType: "blob",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "agroverse-products.csv";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      setFeedback("Exported filtered agricultural listings to CSV.");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to export CSV.");
    } finally {
      setExporting(false);
    }
  };

  const handleExportMarkdown = () => {
    const lines = items
      .map((p) => {
        const price =
          p.price_min_usd != null
            ? `$${p.price_min_usd}${p.price_max_usd ? `–$${p.price_max_usd}` : ""} / ${p.unit}`
            : "Price on request";
        return `- **${p.title}** (HS ${p.hs_code}) · Origin: ${p.origin_country} · MOQ: ${p.moq} ${p.unit} · ${price} · Supplier Verification: ${p.supplier_verification_status || p.company_verification_status || "unverified"}`;
      })
      .join("\n");
    const md = [
      `# AGROVERSE Agricultural Product Search Report`,
      ``,
      `Page ${page} · Total Matching Listings: ${total} · Category: ${category || "All"} · HS: ${hsCode || "All"}`,
      ``,
      lines || "- No matching listings on this page.",
    ].join("\n");
    downloadMarkdownReport("agroverse-products-report.md", md);
    setFeedback(`Downloaded Markdown report for ${items.length} listed agricultural products.`);
  };

  const handleSaveLead = async (product: ProductOut) => {
    if (!isAuthenticated) {
      setFeedback("Sign in to save products to your PostgreSQL shortlist.");
      return;
    }
    const existingLeadId = savedProductLeadMap[product.id];
    try {
      if (existingLeadId) {
        await apiFetch(`/leads/${existingLeadId}`, { method: "DELETE" });
        setSavedProductLeadMap((prev) => {
          const next = { ...prev };
          delete next[product.id];
          return next;
        });
        setFeedback(`Removed "${product.title}" from Shortlist.`);
      } else {
        const created = await apiFetch<SavedLeadOut>("/leads", {
          method: "POST",
          body: JSON.stringify({
            target_type: "product",
            target_id: product.id,
            notes: `Shortlisted product: ${product.title} (HS ${product.hs_code})`,
            tags: [product.category_slug, product.origin_country],
          }),
        });
        setSavedProductLeadMap((prev) => ({ ...prev, [product.id]: created.id }));
        void trackEvent({ event_name: "shortlist_saved" }).catch(() => undefined);
        setFeedback(`Saved "${product.title}" to Shortlist.`);
      }
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not update shortlist.");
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
    setMinPriceUsd("");
    setMaxPriceUsd("");
    setCertification("");
    setUnit("");
    setAvailability("");
    setVerificationStatus("");
    setIncludeDemo(false);
    setSort("newest");
    setPage(1);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="directory-heading">
          <h1 className="text-2xl font-bold text-ink sm:text-3xl">
            {t("Agricultural products")}
          </h1>
          <p className="mt-1 text-sm text-muted">
            Compare product specifications, minimum orders, indicative prices and supplier profiles.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(!isAuthenticated || canSupply) && <Link
            href={isAuthenticated ? "/dashboard?workspace=manage#product-manager" : "/auth/login?next=%2Fdashboard%3Fworkspace%3Dmanage%23product-manager"}
            className="btn-primary inline-flex min-h-[44px] sm:min-h-[36px] items-center px-3 py-2 text-xs"
          >List a product</Link>}
          <button
            type="button"
            onClick={() => setShowFilters((v) => !v)}
            aria-expanded={showFilters}
            aria-controls="product-filters"
            className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3 py-2 text-xs lg:hidden"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            Filters{activeFilters.length > 0 ? ` (${activeFilters.length})` : ""}
          </button>
          <Link
            href="/shortlist"
            className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3 py-2 text-xs"
          >
            <Bookmark className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
            Shortlist
          </Link>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExportCsv()}
            className="btn-amber inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3.5 py-2 text-xs"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {exporting ? "Exporting…" : "Export search results"}
          </button>
          <button
            type="button"
            disabled={items.length === 0}
            onClick={handleExportMarkdown}
            className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3 py-2 text-xs disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Report MD
          </button>
        </div>
      </div>

      {feedback && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2.5 text-xs font-medium text-brand">
          {feedback}
        </div>
      )}

        <div className="mt-6 min-w-0">
          <label htmlFor="filter-q" className="mb-1.5 block text-sm font-semibold text-ink">
            Search products
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <input
              id="filter-q"
              type="search"
              maxLength={160}
              value={q}
              onChange={(e) => { setQ(e.target.value); setPage(1); }}
              placeholder="Basmati, cumin, sesame..."
              className="input-dark w-full"
              style={{ paddingLeft: "2.75rem" }}
            />
          </div>
        </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[290px_minmax(0,1fr)]">
        <aside
          id="product-filters"
          aria-label="Product filters"
          className={`panel min-w-0 h-fit space-y-4 p-4 ${showFilters ? "block" : "hidden lg:block"}`}
        >
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <Filter className="h-4 w-4 text-brand" aria-hidden="true" />
              Search Filters
            </h2>
            <button
              type="button"
              onClick={resetFilters}
              className="min-h-[32px] text-xs font-semibold text-brand hover:underline"
            >
              Reset
            </button>
          </div>

          <div>
            <label htmlFor="filter-category" className="mb-1 block text-xs text-muted">
              Agricultural Category
            </label>
            <select
              id="filter-category"
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="">All 10 Categories</option>
              {AG_CATEGORIES.map((c) => (
                <option key={c.slug} value={c.slug}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-hs" className="mb-1 block text-xs text-muted">
              HS Code Prefix (or type commodity)
            </label>
            <HsSuggestInput
              id="filter-hs"
              value={hsCode}
              onChange={(val) => {
                setHsCode(val);
                setPage(1);
              }}
              onSelectSuggestion={(s) => {
                if (s.mappedCategory && !category) {
                  setCategory(s.mappedCategory);
                }
                setPage(1);
              }}
              placeholder="100630 or 'turmeric'"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-origin" className="mb-1 block text-xs text-muted">
                Origin Country
              </label>
              <select
                id="filter-origin"
                value={originCountry}
                onChange={(e) => {
                  setOriginCountry(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="filter-dest" className="mb-1 block text-xs text-muted">
                Destination
              </label>
              <select
                id="filter-dest"
                value={destinationCountry}
                onChange={(e) => {
                  setDestinationCountry(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-min-price" className="mb-1 block text-xs text-muted">
                Min Price (USD)
              </label>
              <input
                id="filter-min-price"
                type="number"
                min="0"
                step="0.01"
                value={minPriceUsd}
                onChange={(e) => {
                  setMinPriceUsd(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="filter-max-price" className="mb-1 block text-xs text-muted">
                Max Price (USD)
              </label>
              <input
                id="filter-max-price"
                type="number"
                min="0"
                step="0.01"
                value={maxPriceUsd}
                onChange={(e) => {
                  setMaxPriceUsd(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-min-moq" className="mb-1 block text-xs text-muted">
                Min MOQ
              </label>
              <input
                id="filter-min-moq"
                type="number"
                min="0"
                value={minMoq}
                onChange={(e) => {
                  setMinMoq(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="filter-max-moq" className="mb-1 block text-xs text-muted">
                Max MOQ
              </label>
              <input
                id="filter-max-moq"
                type="number"
                min="0"
                value={maxMoq}
                onChange={(e) => {
                  setMaxMoq(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="filter-unit" className="mb-1 block text-xs text-muted">
                Unit
              </label>
              <select
                id="filter-unit"
                value={unit}
                onChange={(e) => {
                  setUnit(e.target.value);
                  setPage(1);
                }}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_UNITS.map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="filter-avail" className="mb-1 block text-xs text-muted">
                Availability
              </label>
              <select
                id="filter-avail"
                value={availability}
                onChange={(e) => {
                  setAvailability(e.target.value);
                  setPage(1);
                }}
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
            <label htmlFor="filter-cert" className="mb-1 block text-xs text-muted">
              Certification
            </label>
            <select
              id="filter-cert"
              value={certification}
              onChange={(e) => {
                setCertification(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="">Any Certification</option>
              {AGRI_CERTIFICATIONS.map((cert) => (
                <option key={cert} value={cert}>
                  {cert}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-verif" className="mb-1 block text-xs text-muted">
              Supplier Verification
            </label>
            <select
              id="filter-verif"
              value={verificationStatus}
              onChange={(e) => {
                setVerificationStatus(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="">All</option>
              <option value="verified">Verified Only</option>
              <option value="pending">Pending</option>
              <option value="unverified">Unverified</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-sort" className="mb-1 block text-xs text-muted">
              Sort By
            </label>
            <select
              id="filter-sort"
              value={sort}
              onChange={(e) => {
                setSort(e.target.value);
                setPage(1);
              }}
              className="input-dark"
            >
              <option value="newest">Newest</option>
              <option value="verified">Verified Suppliers First</option>
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
              <option value="moq_asc">MOQ: Low to High</option>
              <option value="moq_desc">MOQ: High to Low</option>
            </select>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-muted">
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
            className="btn-primary w-full min-h-[44px] lg:hidden"
            onClick={() => {
              setShowFilters(false);
              window.requestAnimationFrame(() => resultsRef.current?.focus());
            }}
          >
            View results
          </button>
        </aside>

        <section ref={resultsRef} tabIndex={-1} aria-label="Product results" className="min-w-0 scroll-mt-24">
          {legacyCertificationNotice && <p role="status" className="mb-4 rounded-lg border border-line bg-canvas p-3 text-sm text-muted">
            The sample-only GlobalGAP filter was changed to GLOBALG.A.P. for live search. Supplier declarations still require verification.
            <button type="button" className="ml-2 font-semibold text-brand underline" onClick={() => setLegacyCertificationNotice(false)}>Dismiss</button>
          </p>}
          {activeFilters.length > 0 && (
            <div className="mb-4 flex flex-wrap gap-2" aria-label="Applied filters">
              {activeFilters.map((filter) => (
                <button
                  key={filter.label}
                  type="button"
                  className="btn-secondary inline-flex min-h-[36px] max-w-full items-center gap-1.5 px-3 py-1 text-xs"
                  aria-label={`Remove ${filter.label} filter`}
                  onClick={() => { filter.clear(); setPage(1); }}
                >
                  <span className="break-words">{filter.label}: {filter.value.replaceAll("_", " ")}</span>
                  <X size={14} aria-hidden="true" />
                </button>
              ))}
            </div>
          )}
          <div className="mb-4 flex items-center justify-between text-xs text-muted">
            <span role="status">
              {loading
                ? "Searching..."
                : error
                  ? "Search unavailable"
                  : `${total} ${total === 1 ? "listing" : "listings"} found`}
            </span>
          </div>

          {loading ? (
            <LoadingSkeleton rows={4} />
          ) : error ? (
            <ErrorBanner error={error} onRetry={retry} />
          ) : items.length === 0 ? (
            <EmptyState
              title="No matching live agricultural products"
              description="Try broadening your filters, publish your own produce listing, or enable sample fixtures to preview demonstration records."
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  {q.trim() && (
                    <Link href={`/ask?mode=research&question=${encodeURIComponent(`Research suppliers for ${q.trim()}`)}`} className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                      Research in ASK AI
                    </Link>
                  )}
                  {!includeDemo && (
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
                  )}
                  <button type="button" onClick={resetFilters} className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                    Clear Filters
                  </button>
                </div>
              }
            />
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((product) => (
                  <ProductCard
                    key={product.id}
                    product={product}
                    saved={Boolean(isAuthenticated && savedProductLeadMap[product.id])}
                    onSaveLead={(p) => void handleSaveLead(p)}
                  />
                ))}
              </div>
              {total > 12 && (
                <div className="mt-6 flex items-center justify-center gap-3 text-xs">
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
                </div>
              )}
            </>
          )}
          {showPublicAlternatives && <div className="mt-6">
            <h2 className="text-lg font-semibold text-ink">Public basmati price references</h2>
            <p className="mt-1 text-sm text-muted">External supplier pages for comparison. These references do not satisfy the marketplace certification filter.</p>
            {publicPreview.data?.products.length ? <PublicMarketListings kind="products" data={publicPreview.data} /> :
              <p role="status" className="mt-2 text-sm text-muted">{publicPreview.failed || publicPreview.data?.status === "disabled"
                ? "Public source checks are unavailable." : publicPreview.data?.status === "checked" ? "No current public price references could be checked." : "Checking public supplier pages…"}</p>}
          </div>}
        </section>
      </div>

      <PremiumServicesBanner context="Core agricultural product search, HS filtering, supplier verification badges, shortlisting, and CSV/Markdown exports are 100% free." />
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
