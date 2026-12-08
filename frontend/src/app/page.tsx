"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { useRouter } from "next/navigation";
import {
  Search,
  ShieldCheck,
  Sprout,
  ArrowRight,
  FileSpreadsheet,
  Globe2,
  ClipboardCheck,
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
        apiFetch<PaginatedResponse<ProductOut>>("/products?page=1&page_size=60", {
          auth: false,
        }),
        apiFetch<PaginatedResponse<CompanyPublicOut>>(
          "/companies?company_type=supplier&page=1&page_size=3",
          { auth: false }
        ),
      ]);
      setProducts((prodRes.items || []).filter((item, index, all) => all.findIndex((other) => other.title === item.title) === index).slice(0, 6));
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
    <div className="wrap mx-auto max-w-[1440px] px-4 py-5 sm:px-8 lg:py-8">
      {/* Hero Section */}
      <section data-enter className="hero-scene relative isolate min-h-[620px] overflow-hidden rounded-xl border border-[#dedfd4] bg-[#f7f6f1] lg:min-h-[680px]">
        <Image
          src="/agroverse-hero-wide.png"
          alt="Basmati rice, turmeric, cardamom and cumin prepared in an export sample tray"
          fill
          sizes="100vw"
          className="hero-scene-image object-cover object-[58%_56%]"
          priority
        />
        <div className="hero-scene-wash" aria-hidden="true" />
        <div className="relative z-10 flex min-h-[620px] items-center p-6 sm:min-h-[680px] sm:p-10 lg:min-h-[680px] lg:p-14">
          <div className="max-w-[660px]">
          <p className="mb-5 text-xs font-semibold uppercase tracking-[0.14em] text-[#254b35]">India-first agricultural sourcing</p>
          <h1 className="max-w-2xl text-4xl font-medium tracking-tight text-[#20291f] sm:text-5xl lg:text-[58px] lg:leading-[1.04]">
            Source agriculture from India, with every detail in view.
          </h1>
          <p className="mt-4 max-w-xl text-base leading-7 text-[#465043]">
            Search across 10 agriculture-only categories, compare public trade details, and review each supplier’s verification status before sending a bulk RFQ.
          </p>

          <label htmlFor="home-search" className="mt-7 block text-sm font-medium">What are you sourcing?</label>
          <form
            onSubmit={handleSearch}
            className="mt-2 flex max-w-[620px] flex-col gap-2.5 rounded-lg border border-[#cfd3c7] bg-[#fffefa]/95 p-2 shadow-[0_8px_24px_rgb(36_49_34/8%)] backdrop-blur-sm sm:flex-row sm:items-center"
          >
            <div className="flex flex-1 items-center gap-2 px-2">
              <Search className="h-4 w-4 shrink-0 text-[#d6a84f]" aria-hidden="true" />
              <input
                id="home-search"
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="Search agricultural products, HS codes, or companies"
                placeholder="Search rice, turmeric, HS code…"
                className="w-full bg-transparent py-1.5 text-sm text-[#20291f] placeholder:text-[#7a8276] focus-visible:outline-2"
              />
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Search scope"
                value={searchTarget}
                onChange={(e) =>
                  setSearchTarget(e.target.value as "products" | "suppliers" | "buyers")
                }
                className="rounded-md border border-[#cfd3c7] bg-[#fffefa] px-3 py-2 text-xs font-medium text-[#20291f]"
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

          <div className="mt-5 flex flex-wrap items-center gap-4 text-sm">
            <Link href="/rfqs" className="inline-flex items-center gap-1.5 font-semibold text-[#254b35] hover:underline">
              Post a bulk RFQ <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link href="/suppliers" className="text-sm font-medium text-[#465043] hover:text-[#183b29]">Browse suppliers</Link>
          </div>
          </div>
        </div>
      </section>

      {/* Value Pillars */}
      <section className="mt-7 grid gap-0 divide-y divide-[#dedfd4] border-y border-[#dedfd4] pb-5 sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4">
        <div className="p-4 lg:px-5">
          <ShieldCheck className="h-5 w-5 text-[#d6a84f]" aria-hidden="true" />
          <h2 className="mt-2 text-xl font-semibold text-white">Company Verification</h2>
          <p className="mt-1 text-xs text-slate-400">
            Review a supplier’s verification status and the business records available on their profile.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <Sprout className="h-5 w-5 text-[#8fbd77]" aria-hidden="true" />
          <h2 className="mt-2 text-xl font-semibold text-white">Agricultural Catalogue</h2>
          <p className="mt-1 text-xs text-slate-400">
            Browse 10 agricultural categories, with HS codes to help you find the right commodity.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <FileSpreadsheet className="h-5 w-5 text-[#d6a84f]" aria-hidden="true" />
          <h2 className="mt-2 text-xl font-semibold text-white">Product Shortlists</h2>
          <p className="mt-1 text-xs text-slate-400">
            Compare origin, minimum order and indicative price. Save products and export your search results.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <ClipboardCheck className="h-5 w-5 text-[#8fbd77]" aria-hidden="true" />
          <h2 className="mt-2 text-xl font-semibold text-white">Bulk RFQ Workflow</h2>
          <p className="mt-1 text-xs text-slate-400">
            Share your requirements, review quotations and keep agreed orders and shipment updates together.
          </p>
        </div>
      </section>

      {/* 10 Canonical Categories */}
      <section className="mt-10 pb-8">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-white">Agricultural Categories</h2>
            <p className="text-xs text-slate-400">
              Find your commodity, then compare the specifications.
            </p>
          </div>
          <Link href="/categories" className="text-xs font-semibold text-[#d6a84f] hover:underline">
            Explore categories →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {AG_CATEGORIES.map((cat) => (
            <Link
              key={cat.slug}
              href={`/products?category=${cat.slug}`}
              className="panel flex min-w-0 flex-col justify-between p-4 transition-colors hover:border-[#d6a84f]"
            >
              <div>
                <span className="mb-3 flex h-9 w-9 items-center justify-center rounded-md bg-[#d6a84f]/15 text-[#d6a84f]">
                  <Sprout className="h-5 w-5" aria-hidden="true" />
                </span>
                <p className="text-sm font-semibold text-white">{cat.name}</p>
                <p className="mt-1 font-mono text-[11px] text-[#d6a84f]">
                  HS {cat.hsPrefixes.join(", ")}
                </p>
              </div>
              <p className="mt-2 break-words text-[11px] leading-4 text-slate-400">
                {cat.examples}
              </p>
            </Link>
          ))}
        </div>
      </section>

      {/* Featured Listings */}
      <section className="mt-10 pb-8">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-white">Explore the catalogue</h2>
            <p className="text-xs text-slate-400">
              Compare listing details, then review each supplier’s verification status before you enquire.
            </p>
          </div>
          <Link href="/products" className="text-xs font-semibold text-[#d6a84f] hover:underline">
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
            title="No agricultural listings yet"
            description="New public listings will appear here as suppliers publish them."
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
      <section className="mt-10 pb-8">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Globe2 className="h-5 w-5 text-[#d6a84f]" aria-hidden="true" />
            <h2 className="text-xl font-bold text-white">Meet the suppliers</h2>
          </div>
          <Link href="/suppliers" className="text-xs font-semibold text-[#d6a84f] hover:underline">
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
