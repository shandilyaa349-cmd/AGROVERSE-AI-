"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Search,
  ShieldCheck,
  Sprout,
  ArrowRight,
  FileSpreadsheet,
  Globe2,
  ClipboardCheck,
  TrendingUp,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AG_CATEGORIES } from "@/lib/constants";
import type { CompanyPublicOut, PaginatedResponse, ProductOut } from "@/lib/types";
import { ProductCard } from "@/components/ProductCard";
import { CompanyCard } from "@/components/CompanyCard";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

export default function HomePage() {
  const router = useRouter();
  const [searchQuery, setSearchQuery] = useState("");
  const [searchTarget, setSearchTarget] = useState<"products" | "suppliers" | "buyers">("products");
  const [products, setProducts] = useState<ProductOut[]>([]);
  const [companies, setCompanies] = useState<CompanyPublicOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadFeatured = useCallback(async () => {
    try {
      const [prodRes, compRes] = await Promise.all([
        apiFetch<PaginatedResponse<ProductOut>>("/products?page=1&page_size=6", {
          auth: false,
        }),
        apiFetch<PaginatedResponse<CompanyPublicOut>>(
          "/companies?company_type=supplier&page=1&page_size=3",
          { auth: false }
        ),
      ]);
      setProducts(prodRes.items || []);
      setCompanies(compRes.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadFeatured();
    });
    return () => {
      active = false;
    };
  }, [loadFeatured]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const q = searchQuery.trim();
    const qs = q ? `?q=${encodeURIComponent(q)}` : "";
    router.push(`/${searchTarget}${qs}`);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:py-12">
      {/* Hero Section */}
      <section className="panel relative overflow-hidden p-6 sm:p-10">
        <div className="max-w-3xl">
          <div className="inline-flex items-center gap-2 rounded-full border border-[#00d084]/40 bg-[#00d084]/10 px-3 py-1 text-xs font-semibold text-[#00d084]">
            <Sprout className="h-3.5 w-3.5" aria-hidden="true" />
            Agriculture-Only B2B Trade · India-First Suppliers & Global Buyers
          </div>
          <h1 className="mt-4 text-3xl font-bold tracking-tight text-white sm:text-4xl lg:text-5xl">
            Verified Bulk Agricultural Trade, Built for Real Sourcing
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
            Connect directly with India-first agricultural exporters and international bulk buyers across grains, basmati rice, pulses, spices, oilseeds, fruits, and nuts. Zero compulsory membership—free core search, RFQs, and direct inquiries.
          </p>

          <form
            onSubmit={handleSearch}
            className="mt-6 flex flex-col gap-2.5 rounded-xl border border-[#2a3a57] bg-[#0a0f1e] p-2.5 sm:flex-row sm:items-center"
          >
            <div className="flex flex-1 items-center gap-2 px-2">
              <Search className="h-4 w-4 shrink-0 text-[#00d084]" aria-hidden="true" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="Search agricultural products, HS codes, or companies"
                placeholder="Search Basmati rice, turmeric, HS 100630, sesame..."
                className="w-full bg-transparent py-1.5 text-sm text-white placeholder:text-slate-500 focus:outline-none"
              />
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Search scope"
                value={searchTarget}
                onChange={(e) =>
                  setSearchTarget(e.target.value as "products" | "suppliers" | "buyers")
                }
                className="rounded-lg border border-[#2a3a57] bg-[#141d2e] px-3 py-2 text-xs font-medium text-slate-200"
              >
                <option value="products">Products</option>
                <option value="suppliers">Suppliers</option>
                <option value="buyers">Buyers</option>
              </select>
              <button type="submit" className="btn-primary px-4 py-2 text-sm">
                Search
              </button>
            </div>
          </form>

          <div className="mt-5 flex flex-wrap items-center gap-3 text-xs">
            <Link href="/rfqs" className="btn-amber inline-flex items-center gap-1.5 px-3.5 py-2">
              Post a Bulk RFQ
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
            <Link href="/suppliers" className="btn-secondary inline-flex items-center gap-1.5 px-3.5 py-2">
              Browse Suppliers
            </Link>
            <Link href="/trade-intelligence" className="btn-secondary inline-flex items-center gap-1.5 px-3.5 py-2">
              <TrendingUp className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
              Trade Intelligence
            </Link>
          </div>
        </div>
      </section>

      {/* Value Pillars */}
      <section className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="panel p-4">
          <ShieldCheck className="h-5 w-5 text-[#00d084]" aria-hidden="true" />
          <h2 className="mt-2 text-sm font-semibold text-white">Evidence-Backed Verification</h2>
          <p className="mt-1 text-xs text-slate-400">
            IEC/DGFT, GSTIN, and APEDA e-RCMC compliance records reviewed with private evidence vaulting.
          </p>
        </div>
        <div className="panel p-4">
          <Sprout className="h-5 w-5 text-[#f59e0b]" aria-hidden="true" />
          <h2 className="mt-2 text-sm font-semibold text-white">100% Agriculture Enforced</h2>
          <p className="mt-1 text-xs text-slate-400">
            10 canonical agricultural categories & HS chapters enforced server-side. Non-agricultural listings are blocked.
          </p>
        </div>
        <div className="panel p-4">
          <FileSpreadsheet className="h-5 w-5 text-[#00d084]" aria-hidden="true" />
          <h2 className="mt-2 text-sm font-semibold text-white">Shortlist & CSV Export</h2>
          <p className="mt-1 text-xs text-slate-400">
            Filter by HS code, origin/destination, MOQ, and verification status, then export formula-safe CSV shortlists.
          </p>
        </div>
        <div className="panel p-4">
          <ClipboardCheck className="h-5 w-5 text-[#f59e0b]" aria-hidden="true" />
          <h2 className="mt-2 text-sm font-semibold text-white">Structured Bulk Workflow</h2>
          <p className="mt-1 text-xs text-slate-400">
            RFQ → Matching → Quotation → Negotiation → Agreed Order Record → Manual Shipment Milestones.
          </p>
        </div>
      </section>

      {/* 10 Canonical Categories */}
      <section className="mt-10">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-white">Agricultural Categories</h2>
            <p className="text-xs text-slate-400">
              Strict HS-mapped commodity taxonomy
            </p>
          </div>
          <Link href="/categories" className="text-xs font-semibold text-[#00d084] hover:underline">
            View HS Matrix →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {AG_CATEGORIES.map((cat) => (
            <Link
              key={cat.slug}
              href={`/products?category=${cat.slug}`}
              className="panel flex flex-col justify-between p-4 transition-colors hover:border-[#00d084]"
            >
              <div>
                <p className="text-sm font-semibold text-white">{cat.name}</p>
                <p className="mt-1 font-mono text-[11px] text-[#00d084]">
                  HS {cat.hsPrefixes.join(", ")}
                </p>
              </div>
              <p className="mt-2 line-clamp-2 text-[11px] text-slate-400">
                {cat.examples}
              </p>
            </Link>
          ))}
        </div>
      </section>

      {/* Featured Listings */}
      <section className="mt-10">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-white">Approved Bulk Produce Listings</h2>
            <p className="text-xs text-slate-400">
              Public approved commodities only; demo records carry a visible DEMO badge.
            </p>
          </div>
          <Link href="/products" className="text-xs font-semibold text-[#00d084] hover:underline">
            All Products →
          </Link>
        </div>

        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : error ? (
          <ErrorBanner
            error={error}
            onRetry={() => {
              setLoading(true);
              void loadFeatured();
            }}
          />
        ) : products.length === 0 ? (
          <EmptyState
            title="No approved products published yet"
            description="Once suppliers publish approved agricultural listings or demo fixtures are seeded, they will appear here."
            action={
              <Link href="/products" className="btn-primary px-4 py-2 text-xs">
                Open Product Search
              </Link>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {products.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </div>
        )}
      </section>

      {/* Featured Suppliers */}
      <section className="mt-10">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Globe2 className="h-5 w-5 text-[#00d084]" aria-hidden="true" />
            <h2 className="text-xl font-bold text-white">Supplier Directory Highlights</h2>
          </div>
          <Link href="/suppliers" className="text-xs font-semibold text-[#00d084] hover:underline">
            Browse Suppliers →
          </Link>
        </div>
        {!loading && !error && companies.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {companies.map((c) => (
              <CompanyCard key={c.id} company={c} />
            ))}
          </div>
        ) : !loading && !error ? (
          <EmptyState
            title="No suppliers listed yet"
            description="Explore the supplier finder or register your agricultural export organization."
          />
        ) : null}
      </section>
    </div>
  );
}
