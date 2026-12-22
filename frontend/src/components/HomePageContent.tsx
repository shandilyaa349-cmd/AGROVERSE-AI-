"use client";

import React, { useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ChevronRight,
  ClipboardCheck,
  FileSpreadsheet,
  Globe2,
  MapPin,
  ShieldCheck,
  Sprout,
} from "lucide-react";
import { usePublicData } from "@/lib/use-public-data";
import { useAuth } from "@/lib/auth";
import { AG_CATEGORIES, getCountryName } from "@/lib/constants";
import type {
  CompanyPublicOut,
  PaginatedResponse,
  ProductOut,
  PublicRFQOut,
} from "@/lib/types";
import { ProductCard } from "@/components/ProductCard";
import { CompanyCard } from "@/components/CompanyCard";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton, ListingGridSkeleton } from "@/components/StateFeedback";
import { categoryPhoto, commodityThumbnail } from "@/components/CommodityImage";
import { HomeSourcingSearch } from "@/components/HomeSourcingSearch";
import { PublicMarketListings, usePublicMarketPreview } from "@/components/PublicMarketListings";
import { HomeMarketingIntro } from "@/components/MarketingPage";
import { useI18n } from "@/components/LocaleProvider";
import { categoryName } from "@/lib/i18n";

const SPOTLIGHT_SLUGS = ["spices", "rice", "pulses"] as const;
const HOME_CATEGORIES = [
  { slug: "rice", label: "Rice" },
  { slug: "spices", label: "Spices" },
  { slug: "pulses", label: "Pulses" },
  { slug: "grains", label: "Grains & cereals" },
  { slug: "fruits", label: "Fruit" },
] as const;

export default function HomePage() {
  const { locale } = useI18n();
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const publicPreview = usePublicMarketPreview();
  const [includeDemo, setIncludeDemo] = useState(false);

  const [quickRfqTitle, setQuickRfqTitle] = useState("");
  const [quickRfqQty, setQuickRfqQty] = useState("25");
  const [quickRfqCategory, setQuickRfqCategory] = useState("rice");

  const catalogue = usePublicData<PaginatedResponse<ProductOut>>(
    `/products?include_demo=${includeDemo}&page=1&page_size=12`
  );
  const suppliers = usePublicData<PaginatedResponse<CompanyPublicOut>>(
    `/companies?company_type=supplier&include_demo=${includeDemo}&page=1&page_size=6`
  );
  const publicLeads = usePublicData<PaginatedResponse<PublicRFQOut> | PublicRFQOut[]>(
    `/rfqs/public?include_demo=${includeDemo}&page=1&page_size=6`
  );

  const allProducts = catalogue.data?.items ?? [];
  const products = allProducts.slice(0, 6);
  const companies = (suppliers.data?.items ?? []).slice(0, 3);
  const leadsList: PublicRFQOut[] = Array.isArray(publicLeads.data)
    ? publicLeads.data
    : publicLeads.data?.items ?? [];

  const handleQuickRfq = (e: React.FormEvent) => {
    e.preventDefault();
    const params = new URLSearchParams();
    params.set("compose", "1");
    if (quickRfqTitle.trim()) params.set("title", quickRfqTitle.trim());
    if (quickRfqQty.trim()) params.set("quantity", quickRfqQty.trim());
    if (quickRfqCategory) params.set("category", quickRfqCategory);
    router.push(`/rfqs?${params.toString()}`);
  };

  return (
    <div className="wrap mx-auto max-w-[1440px] px-4 py-5 sm:px-8 lg:py-8">
      {/* Sourcing hero, category navigation and trade actions */}
      <section className="home-sourcing grid gap-4">
        <HomeSourcingSearch />
        <HomeMarketingIntro />
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-paper p-4 text-sm text-muted">
          <span>New to agricultural sourcing?</span>
          <Link href="/about" className="font-semibold text-brand underline">How AGROVERSE works</Link>
          <Link href="/help" className="font-semibold text-brand underline">Explore help guides</Link>
        </div>

        <section className="home-category-gallery" aria-labelledby="category-gallery-title">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 id="category-gallery-title" className="text-2xl font-semibold text-ink">Browse commodities</h2>
              <p className="mt-1 text-sm text-muted">Explore agricultural categories by product type.</p>
            </div>
            <Link href="/categories" className="inline-flex min-h-[40px] items-center gap-1 text-sm font-semibold text-brand hover:underline">
              All categories <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          </div>
          <ul className="home-category-grid">
            {HOME_CATEGORIES.map((category) => (
              <li key={category.slug}>
                <Link href={`/products?category=${category.slug}`} className="category-tile">
                  <span className="category-tile-image">
                    <Image src={commodityThumbnail(categoryPhoto[category.slug])} alt="" width={384} height={384} unoptimized />
                  </span>
                  <span className="category-tile-label">{categoryName(category.slug, locale)}<ChevronRight className="h-4 w-4" aria-hidden="true" /></span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        {/* Trade actions */}
        <aside className="trade-actions" aria-label="Trade actions">
          <div>
            <h2>Request a bulk quote</h2>
            <p>Publish a requirement and compare supplier quotations.</p>
            <div className="trade-action-links">
              <Link href="/rfqs?compose=1">Post an RFQ <ArrowRight aria-hidden="true" /></Link>
              <Link href="/products">Browse products</Link>
            </div>
          </div>
          <div>
            <h2>Sell agricultural products</h2>
            <p>Register your organization and respond to buying requirements.</p>
            <div className="trade-action-links">
              <Link href={isAuthenticated ? "/dashboard#product-manager" : "/auth/login?next=%2Fdashboard%23product-manager"}>List a product <ArrowRight aria-hidden="true" /></Link>
              <Link href="/buyers">Browse buyers</Link>
            </div>
          </div>
        </aside>
      </section>

      {/* Value Pillars */}
      <section className="mt-7 grid gap-0 divide-y divide-[#25334d] border-y border-line sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4">
        <div className="p-4 lg:px-5">
          <ShieldCheck className="h-5 w-5 text-warning" aria-hidden="true" />
          <h2 className="mt-2 text-lg font-semibold text-ink">Company Verification</h2>
          <p className="mt-1 text-xs text-muted">
            Review the scope and date of available verification evidence before engaging.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <Sprout className="h-5 w-5 text-brand" aria-hidden="true" />
          <h2 className="mt-2 text-lg font-semibold text-ink">Agricultural Catalogue</h2>
          <p className="mt-1 text-xs text-muted">
            10 strict agricultural categories with HS code taxonomy and certification filtering.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <FileSpreadsheet className="h-5 w-5 text-warning" aria-hidden="true" />
          <h2 className="mt-2 text-lg font-semibold text-ink">Product Shortlists</h2>
          <p className="mt-1 text-xs text-muted">
            Compare origin, MOQ, and indicative pricing. Save leads and export shortlists to CSV.
          </p>
        </div>
        <div className="p-4 lg:px-5">
          <ClipboardCheck className="h-5 w-5 text-brand" aria-hidden="true" />
          <h2 className="mt-2 text-lg font-semibold text-ink">Bulk RFQ Workflow</h2>
          <p className="mt-1 text-xs text-muted">
            Receive competitive supplier quotes, negotiate in private threads, and track order milestones.
          </p>
        </div>
      </section>

      {/* Live Public Buying Leads */}
      <section className="mt-10 pb-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-ink">Live Public Buying Leads</h2>
            <p className="text-xs text-muted">
              Published buying requirements from AGROVERSE and checked public procurement sources.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex min-h-[38px] cursor-pointer items-center gap-1.5 rounded-md border border-line bg-paper px-2.5 py-1 text-xs text-muted">
              <input
                type="checkbox"
                checked={includeDemo}
                onChange={(e) => setIncludeDemo(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#00d084]"
              />
              Include demo data across homepage
            </label>
            <Link href="/rfqs" className="text-xs font-semibold text-brand hover:underline">
              View all buying leads →
            </Link>
          </div>
        </div>

        {publicLeads.loading ? (
          <LoadingSkeleton rows={2} />
        ) : publicLeads.error ? (
          <ErrorBanner error={publicLeads.error} onRetry={publicLeads.retry} autoRetry />
        ) : leadsList.length === 0 && publicPreview.data?.notices.length ? (
          <PublicMarketListings kind="notices" data={publicPreview.data} />
        ) : leadsList.length === 0 && (!publicPreview.data || publicPreview.data.status === "refreshing") && !publicPreview.failed ? (
          <p role="status" className="text-sm text-muted">Checking public procurement sources…</p>
        ) : leadsList.length === 0 ? (
          <EmptyState
            title="No verified public buying leads found"
            description="No current matching notice was verified in the checked sources. Buyers can also post an AGROVERSE RFQ."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                {!includeDemo && (
                  <button
                    type="button"
                    onClick={() => setIncludeDemo(true)}
                    className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
                  >
                    Show sample fixtures
                  </button>
                )}
                <Link href="/rfqs?compose=1" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                  Post a Buying Lead
                </Link>
                <a href="https://www.ungm.org/Public/Notice" target="_blank" rel="noopener noreferrer"
                  className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">Browse UNGM notices ↗</a>
              </div>
            }
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {leadsList.slice(0, 6).map((lead) => (
              <article key={lead.id} className="panel flex flex-col justify-between p-4">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusPill label={lead.category_slug} tone="emerald" />
                      {lead.hs_code && (
                        <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-[11px] text-ink">
                          HS {lead.hs_code}
                        </span>
                      )}
                      <DemoBadge isDemo={lead.is_demo} />
                    </div>
                    {lead.buyer_verification_status && (
                      <VerificationBadge status={lead.buyer_verification_status} />
                    )}
                  </div>
                  <h3 className="mt-2.5 text-sm font-semibold text-ink">
                    <Link href={`/rfqs/${lead.id}`} className="hover:text-brand hover:underline">
                      {lead.title}
                    </Link>
                  </h3>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
                    <span>
                      Qty: <strong className="text-ink">{lead.quantity} {lead.unit}</strong>
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3 text-brand" aria-hidden="true" />
                      Dest: {getCountryName(lead.destination_country)}
                    </span>
                    {lead.incoterm && <span>{lead.incoterm}</span>}
                  </div>
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-line pt-2.5 text-xs">
                  <span className="text-muted">
                    {typeof lead.quote_count === "number"
                      ? `${lead.quote_count} ${lead.quote_count === 1 ? "quote" : "quotes"}`
                      : "Open for quotes"}
                  </span>
                  <Link
                    href={`/rfqs/${lead.id}`}
                    className="font-semibold text-brand hover:text-brand hover:underline"
                  >
                    Review &amp; Quote →
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Featured suppliers */}
      <section className="mt-8 pb-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Globe2 className="h-5 w-5 text-warning" aria-hidden="true" />
            <div>
              <h2 className="text-xl font-semibold text-ink">Featured suppliers</h2>
              <p className="mt-1 text-sm text-muted">
                Inspect supplier profiles, export markets, and active product catalogs.
              </p>
            </div>
          </div>
          <Link href="/suppliers" className="text-xs font-semibold text-brand hover:underline">
            Browse Suppliers →
          </Link>
        </div>
        {suppliers.loading ? (
          <LoadingSkeleton rows={2} />
        ) : suppliers.error ? (
          <ErrorBanner error={suppliers.error} onRetry={suppliers.retry} autoRetry />
        ) : companies.length === 0 && publicPreview.data?.suppliers.length ? (
          <PublicMarketListings kind="suppliers" data={publicPreview.data} />
        ) : companies.length === 0 && (!publicPreview.data || publicPreview.data.status === "refreshing") && !publicPreview.failed ? (
          <p role="status" className="text-sm text-muted">Checking public supplier pages…</p>
        ) : companies.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {companies.map((c) => (
              <CompanyCard key={c.id} company={c} />
            ))}
          </div>
        ) : (
          <EmptyState
            title="No live suppliers listed yet"
            description="Explore the supplier finder, register your organization, or preview sample fixtures."
            action={
              !includeDemo ? (
                <button
                  type="button"
                  onClick={() => setIncludeDemo(true)}
                  className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
                >
                  Show sample fixtures
                </button>
              ) : undefined
            }
          />
        )}
      </section>

      {/* Featured Products */}
      <section className="mt-8 pb-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-ink">Featured Agricultural Products</h2>
            <p className="mt-1 text-sm text-muted">
              Compare listing specifications, minimum order quantities, and indicative pricing.
            </p>
          </div>
          <Link href="/products" className="text-xs font-semibold text-brand hover:underline">
            All Products →
          </Link>
        </div>

        {catalogue.loading ? (
          <ListingGridSkeleton />
        ) : catalogue.error ? (
          <ErrorBanner error={catalogue.error} onRetry={catalogue.retry} autoRetry />
        ) : products.length === 0 && publicPreview.data?.products.length ? (
          <PublicMarketListings kind="products" data={publicPreview.data} />
        ) : products.length === 0 && (!publicPreview.data || publicPreview.data.status === "refreshing") && !publicPreview.failed ? (
          <p role="status" className="text-sm text-muted">Checking public product pages…</p>
        ) : products.length === 0 ? (
          <EmptyState
            title="No live agricultural listings yet"
            description="New public listings will appear here as suppliers publish them."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                {!includeDemo && (
                  <button
                    type="button"
                    onClick={() => setIncludeDemo(true)}
                    className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
                  >
                    Show sample fixtures
                  </button>
                )}
                <Link href="/products" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                  Open Product Search
                </Link>
              </div>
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

      {/* Category Spotlights */}
      <section className="mt-8 pb-6">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-ink">Category Spotlights</h2>
            <p className="text-xs text-muted">
              Deep-dive into core Indian export corridors and sample HS headings.
            </p>
          </div>
          <Link href="/categories" className="text-xs font-semibold text-brand hover:underline">
            All 10 categories →
          </Link>
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          {SPOTLIGHT_SLUGS.map((slug) => {
            const cat = AG_CATEGORIES.find((c) => c.slug === slug);
            if (!cat) return null;
            const catProds = allProducts.filter((p) => p.category_slug === slug).slice(0, 2);
            return (
              <div key={cat.slug} className="panel flex flex-col justify-between p-5">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-base font-semibold text-ink">{cat.name}</h3>
                    <span className="rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 font-mono text-[11px] font-medium text-warning">
                      HS {cat.hsPrefixes[0]}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-muted">{cat.examples}</p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {cat.subcategories.map((sub) => (
                      <Link
                        key={sub.label}
                        href={`/products?category=${cat.slug}&q=${encodeURIComponent(sub.query)}`}
                        className="rounded border border-line bg-canvas px-2 py-1 text-[11px] text-ink hover:border-[#00d084] hover:text-brand"
                      >
                        {sub.label}
                      </Link>
                    ))}
                  </div>
                  {catProds.length > 0 && (
                    <div className="mt-3 space-y-1.5 border-t border-line pt-3">
                      {catProds.map((p) => (
                        <Link
                          key={p.id}
                          href={`/products/${p.id}`}
                          className="flex items-center justify-between gap-2 rounded-md border border-line bg-canvas px-2.5 py-1.5 text-xs hover:border-[#00d084]/50 hover:bg-elevated"
                        >
                          <span className="truncate font-medium text-ink">{p.title}</span>
                          <span className="shrink-0 font-mono text-[11px] text-brand">
                            {p.moq} {p.unit}
                          </span>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
                <Link
                  href={`/products?category=${cat.slug}`}
                  className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline"
                >
                  Explore {cat.name} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            );
          })}
        </div>
      </section>

      {/* Instant Post Agricultural RFQ CTA */}
      <section className="panel-elevated mt-8 p-6 sm:p-8">
        <div className="grid items-center gap-6 lg:grid-cols-[1.1fr_1fr]">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-brand">
              Request for Quotation
            </p>
            <h2 className="mt-1 text-2xl font-semibold text-ink">
              Let verified agricultural exporters quote your exact specification.
            </h2>
            <p className="mt-2 text-xs leading-relaxed text-muted sm:text-sm">
              Start with a commodity and quantity, then review the full RFQ details before publishing.
            </p>
          </div>
          <form onSubmit={handleQuickRfq} className="panel space-y-3 p-4">
            <div className="grid gap-2.5 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label htmlFor="quick-rfq-title" className="mb-1 block text-xs font-medium text-muted">
                  Commodity / Grade Needed
                </label>
                <input
                  id="quick-rfq-title"
                  type="text"
                  value={quickRfqTitle}
                  onChange={(e) => setQuickRfqTitle(e.target.value)}
                  placeholder="e.g. 1121 Basmati Sella Rice — 25 MT"
                  className="input-dark text-xs"
                />
              </div>
              <div>
                <label htmlFor="quick-rfq-qty" className="mb-1 block text-xs font-medium text-muted">
                  Quantity (MT)
                </label>
                <input
                  id="quick-rfq-qty"
                  type="number"
                  min="1"
                  value={quickRfqQty}
                  onChange={(e) => setQuickRfqQty(e.target.value)}
                  className="input-dark text-xs"
                />
              </div>
            </div>
            <div className="grid items-center gap-2.5 sm:grid-cols-[minmax(0,1fr)_auto]">
              <select
                aria-label="Quick RFQ Category"
                value={quickRfqCategory}
                onChange={(e) => setQuickRfqCategory(e.target.value)}
                className="input-dark w-full min-w-0 text-xs"
              >
                {AG_CATEGORIES.map((c) => (
                  <option key={c.slug} value={c.slug}>{c.name}</option>
                ))}
              </select>
              <button type="submit" className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs">
                Continue to Post RFQ →
              </button>
            </div>
          </form>
        </div>
      </section>
    </div>
  );
}
