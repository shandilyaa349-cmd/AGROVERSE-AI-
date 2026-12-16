import React from "react";
import Link from "next/link";
import { AG_CATEGORIES, TRADE_DISCLAIMER } from "@/lib/constants";
import { InstallAppButton } from "./PwaProvider";
import { BrandMark } from "./BrandMark";
import { languageNames, locales } from "@/lib/i18n";
import { TranslationNotice } from "./TranslationNotice";

const SOURCING_REGIONS = [
  { code: "IN", label: "India" },
  { code: "AE", label: "UAE" },
  { code: "SA", label: "Saudi Arabia" },
  { code: "US", label: "United States" },
  { code: "GB", label: "United Kingdom" },
  { code: "DE", label: "Germany" },
  { code: "NL", label: "Netherlands" },
  { code: "SG", label: "Singapore" },
  { code: "VN", label: "Vietnam" },
  { code: "EG", label: "Egypt" },
  { code: "KE", label: "Kenya" },
  { code: "JP", label: "Japan" },
];

export function Footer() {
  return (
    <footer className="mt-auto border-t border-line bg-elevated text-sm text-muted">
      <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-6">
        <details className="mb-6 rounded-lg border border-line bg-paper px-4 py-3 text-xs leading-relaxed text-muted">
          <summary className="cursor-pointer font-semibold text-brand">
            Platform scope and service status
          </summary>
          <p className="mt-2 max-w-4xl text-muted">{TRADE_DISCLAIMER}</p>
        </details>
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <Link href="/" className="inline-flex items-center gap-2 font-semibold text-ink">
              <BrandMark size={32} /> AGROVERSE <span className="text-brand">AI</span>
            </Link>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              Agricultural B2B sourcing and trade research for buyers and suppliers, with evidence and verification details to review.
            </p>
            <InstallAppButton />
          </div>
          <div>
            <p className="font-semibold text-ink">Marketplace</p>
            <ul className="mt-1 space-y-1 text-xs">
              <li><Link prefetch={false} href="/categories" className="inline-flex min-h-[36px] items-center hover:text-brand">Agricultural Categories</Link></li>
              <li><Link prefetch={false} href="/products" className="inline-flex min-h-[36px] items-center hover:text-brand">Product Search &amp; CSV</Link></li>
              <li><Link prefetch={false} href="/suppliers" className="inline-flex min-h-[36px] items-center hover:text-brand">Supplier Finder</Link></li>
              <li><Link prefetch={false} href="/buyers" className="inline-flex min-h-[36px] items-center hover:text-brand">Buyer Finder</Link></li>
            </ul>
          </div>
          <div>
            <p className="font-semibold text-ink">Trade &amp; Compliance</p>
            <ul className="mt-1 space-y-1 text-xs">
              <li><Link prefetch={false} href="/rfqs" className="inline-flex min-h-[36px] items-center hover:text-brand">Buying Leads &amp; RFQs</Link></li>
              <li><Link prefetch={false} href="/orders" className="inline-flex min-h-[36px] items-center hover:text-brand">Orders &amp; Shipments</Link></li>
              <li><Link prefetch={false} href="/verification" className="inline-flex min-h-[36px] items-center hover:text-brand">IEC / GSTIN / APEDA</Link></li>
              <li><Link prefetch={false} href="/trade-intelligence" className="inline-flex min-h-[36px] items-center hover:text-brand">Trade Intelligence</Link></li>
            </ul>
          </div>
          <div>
            <p className="font-semibold text-ink">Governance &amp; AI</p>
            <ul className="mt-1 space-y-1 text-xs">
              <li><Link prefetch={false} href="/ask" className="inline-flex min-h-[36px] items-center hover:text-brand">ASK Copilot</Link></li>
              <li><Link prefetch={false} href="/outreach" className="inline-flex min-h-[36px] items-center hover:text-brand">Sales &amp; Outreach CRM</Link></li>
              <li><Link prefetch={false} href="/privacy" className="inline-flex min-h-[36px] items-center hover:text-brand">Privacy &amp; Data Export/Deletion</Link></li>
              <li><Link prefetch={false} href="/auth/recovery" className="inline-flex min-h-[36px] items-center hover:text-brand">Account Recovery</Link></li>
              <li><Link prefetch={false} href="/offline" className="inline-flex min-h-[36px] items-center hover:text-brand">Offline PWA Shell</Link></li>
            </ul>
          </div>
        </div>

        <div className="mt-6 grid gap-4 border-t border-line pt-5 text-xs md:grid-cols-2">
          <div>
            <p className="mb-2 font-semibold text-ink">Browse by Agricultural Sector</p>
            <div className="flex flex-wrap gap-1.5">
              {AG_CATEGORIES.map((cat) => (
                <Link
                  key={cat.slug}
                  href={`/products?category=${cat.slug}`}
                  className="rounded border border-line bg-paper px-2.5 py-1 text-[11px] text-muted hover:border-[#00d084] hover:text-brand"
                >
                  {cat.name}
                </Link>
              ))}
            </div>
          </div>
          <div>
            <p className="mb-2 font-semibold text-ink">Suppliers by Key Trade Region</p>
            <div className="flex flex-wrap gap-1.5">
              {SOURCING_REGIONS.map((r) => (
                <Link
                  key={r.code}
                  href={`/suppliers?country_code=${r.code}`}
                  className="rounded border border-line bg-paper px-2.5 py-1 text-[11px] text-muted hover:border-[#00d084] hover:text-brand"
                >
                  {r.code} · {r.label}
                </Link>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-6 border-t border-line pt-4 text-xs text-muted">
          <TranslationNotice />
          <nav aria-label="Languages" className="mb-4 flex flex-wrap gap-3">
            {locales.map(locale => <Link key={locale} href={`/language/${locale}`} lang={locale}>{languageNames[locale]}</Link>)}
          </nav>
          <nav aria-label="Company and support" className="mb-4 flex flex-wrap gap-4 text-sm text-brand">
            <Link href="/features">Features</Link><Link href="/solutions/buyers">Buyer solutions</Link>
            <Link href="/solutions/suppliers">Supplier solutions</Link><Link href="/solutions/trade-intelligence">Trade intelligence guide</Link>
            <Link href="/about">About</Link><Link href="/faq">FAQ</Link><Link href="/help">Help center</Link>
            <Link href="/contact">Contact support</Link><Link href="/privacy-policy">Privacy information</Link>
          </nav>
          AGROVERSE AI — Agriculture-Only B2B Bulk Trade Platform. Sample records are explicitly marked with a Sample badge.
        </div>
      </div>
    </footer>
  );
}
