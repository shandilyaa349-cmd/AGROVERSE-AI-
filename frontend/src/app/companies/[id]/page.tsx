"use client";

import React, { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  Bookmark,
  Building2,
  ExternalLink,
  Globe,
  Mail,
  MapPin,
  Package,
  Phone,
  ShieldCheck,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { getCountryName } from "@/lib/constants";
import { usePublicData, useSessionData } from "@/lib/use-public-data";
import { InquiryForm } from "@/components/InquiryForm";
import { safeExternalUrl } from "@/components/CompanyCard";
import type { CompanyPublicOut, PaginatedResponse, ProductOut, PublicRFQOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { ProductCard } from "@/components/ProductCard";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

type StorefrontTab = "overview" | "products" | "compliance" | "contact";

export default function CompanyProfilePage() {
  const { id } = useParams<{ id: string }>();
  return <CompanyProfile key={id} id={id} />;
}

function CompanyProfile({ id }: { id: string }) {
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const [tab, setTab] = useState<StorefrontTab>("overview");
  const [page, setPage] = useState(1);
  const [notice, setNotice] = useState<string | null>(null);
  const [reportReason, setReportReason] = useState("outdated_information");

  const { data: company, loading, error, retry } = useSessionData<CompanyPublicOut>(
    `/companies/${encodeURIComponent(id)}`
  );
  const catalogue = usePublicData<PaginatedResponse<ProductOut>>(
    `/products?company_id=${encodeURIComponent(id)}&page=${page}&page_size=24`
  );
  const buyerRfqs = usePublicData<PaginatedResponse<PublicRFQOut>>(
    company?.show_public_rfqs && company.company_type !== "supplier"
      ? `/companies/${encodeURIComponent(id)}/public-rfqs` : null
  );
  const products = catalogue.data?.items.filter((item) => item.company_id === id) ?? [];

  const reportProfile = async () => {
    if (!isAuthenticated) {
      router.push(`/auth/login?next=${encodeURIComponent(`/companies/${id}`)}`);
      return;
    }
    try {
      await apiFetch("/marketplace/quality-reports", {
        method: "POST", body: JSON.stringify({ target_type: "company", target_id: id, reason: reportReason }),
      });
      setNotice("Report submitted for moderator review.");
    } catch {
      setNotice("The report could not be submitted. Please try again.");
    }
  };

  const handleSaveLead = async () => {
    if (!company) return;
    if (!isAuthenticated) {
      router.push(`/auth/login?next=${encodeURIComponent(`/companies/${company.id}`)}`);
      return;
    }
    try {
      await apiFetch("/leads", {
        method: "POST",
        body: JSON.stringify({
          target_type: "company",
          target_id: company.id,
          notes: `Company storefront: ${company.display_name}`,
          tags: company.primary_categories || [],
        }),
      });
      setNotice(`Saved ${company.display_name} to your Saved Leads.`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to save lead.");
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (error || !company) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <Link href="/suppliers" className="mb-4 inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Directory
        </Link>
        <ErrorBanner error={error || new Error("Company not found")} onRetry={retry} />
      </div>
    );
  }

  const safeWebsite = safeExternalUrl(company.website);
  const exportMarkets = company.export_markets || [];
  const verifiedBadges = company.verified_badges || [];
  const productCount = company.product_count ?? catalogue.data?.total ?? products.length;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link
        href={company.company_type === "buyer" ? "/buyers" : "/suppliers"}
        className="inline-flex items-center gap-1.5 text-xs text-brand hover:underline"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Directory
      </Link>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2.5 text-xs font-medium text-brand">
          {notice}
        </div>
      )}

      {/* Storefront Header */}
      <section className="panel mt-4 break-words p-6 [overflow-wrap:anywhere]">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill
                label={company.company_type === "both" ? "buyer & supplier" : company.company_type}
                tone="emerald"
              />
              <VerificationBadge status={company.verification_status} scope="Company" />
              <DemoBadge isDemo={company.is_demo} />
              {verifiedBadges.map((b) => (
                <span
                  key={b}
                  className="inline-flex items-center gap-1 rounded border border-[#00d084]/40 bg-[#00d084]/12 px-2 py-0.5 text-xs font-semibold text-brand"
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  {b} Verified
                </span>
              ))}
            </div>
            <h1 className="mt-3 flex items-center gap-2.5 text-2xl font-bold text-ink">
              <Building2 className="h-6 w-6 text-brand" aria-hidden="true" />
              {company.display_name}
            </h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
                {[company.city, company.state_province, getCountryName(company.country)]
                  .filter(Boolean)
                  .join(", ")}
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-ink">
                <Package className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
                {productCount} published {productCount === 1 ? "listing" : "listings"}
              </span>
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handleSaveLead()}
              className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3.5 py-2 text-xs"
            >
              <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
              Save Lead
            </button>
            <a
              href="#inquiry"
              onClick={() => setTab("contact")}
              className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
            >
              Message / Inquire
            </a>
          </div>
        </div>

        {/* Storefront Navigation Tabs */}
        <div
          role="tablist"
          aria-label="Company storefront sections"
          className="mt-5 flex flex-wrap gap-1.5 border-t border-line pt-4"
        >
          {(
            [
              ["overview", "Overview"],
              ["products", `Products (${productCount})`],
              ["compliance", "Trade & Compliance"],
              ["contact", "Contact & Inquiry"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`min-h-[44px] sm:min-h-[36px] rounded-md px-3.5 py-2 text-xs font-semibold transition-colors ${
                tab === key
                  ? "border border-[#00d084]/40 bg-[#00d084]/15 text-brand"
                  : "border border-transparent text-muted hover:bg-elevated hover:text-ink"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </section>

      {/* Tab Content */}
      {tab === "overview" && (
        <div className="mt-6 space-y-6">
          <section className="panel p-6">
            <h2 className="text-base font-semibold text-ink">Company Overview</h2>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted">
              {company.description || "Agricultural trade organization active on AGROVERSE AI."}
            </p>

            <div className="mt-5 grid gap-4 border-t border-line pt-4 text-xs sm:grid-cols-3">
              <div>
                <span className="text-muted">Primary Agricultural Categories</span>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(company.primary_categories || []).length > 0 ? (
                    company.primary_categories.map((c) => (
                      <Link
                        key={c}
                        href={`/products?category=${encodeURIComponent(c)}`}
                        className="rounded border border-line bg-canvas px-2 py-0.5 capitalize text-ink hover:border-[#00d084] hover:text-brand"
                      >
                        {c.replaceAll("_", " ")}
                      </Link>
                    ))
                  ) : (
                    <span className="text-muted">Not specified</span>
                  )}
                </div>
              </div>

              <div>
                <span className="text-muted">Target Export / Import Markets</span>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {exportMarkets.length > 0 ? (
                    exportMarkets.map((m) => (
                      <span
                        key={m}
                        className="rounded border border-line bg-canvas px-2 py-0.5 text-ink"
                      >
                        {getCountryName(m)}
                      </span>
                    ))
                  ) : (
                    <span className="text-muted">Global</span>
                  )}
                </div>
              </div>

              <div>
                <span className="text-muted">Website</span>
                <p className="mt-1.5 flex items-center gap-1 text-ink">
                  <Globe className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
                  {safeWebsite ? (
                    <a
                      href={safeWebsite}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-brand hover:underline"
                    >
                      {company.website?.replace(/^https?:\/\//, "")}
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </a>
                  ) : (
                    <span className="text-muted">Not provided</span>
                  )}
                </p>
              </div>
            </div>
          </section>

          {company.show_public_rfqs && company.company_type !== "supplier" && (
            <section className="panel p-6">
              <h2 className="text-lg font-semibold text-ink">Public buying requests</h2>
              <p className="mt-1 text-sm text-muted">Shared by this company. Confirm requirements before quoting.</p>
              {buyerRfqs.loading ? <LoadingSkeleton rows={1} /> : buyerRfqs.error ? (
                <ErrorBanner error={buyerRfqs.error} onRetry={buyerRfqs.retry} />
              ) : !buyerRfqs.data?.items.length ? (
                <EmptyState title="No active public requests" description="This company has no current public RFQs." />
              ) : (
                <ul className="mt-4 space-y-3">
                  {buyerRfqs.data.items.map((rfq) => (
                    <li key={rfq.id} className="rounded-lg border border-line p-3">
                      <Link className="font-semibold text-brand hover:underline" href={`/rfqs/${rfq.id}?public=1`}>{rfq.title}</Link>
                      <p className="mt-1 text-sm text-muted">{rfq.quantity} {rfq.unit} · {getCountryName(rfq.destination_country)} · {rfq.status}</p>
                      <DemoBadge isDemo={!!rfq.is_demo} />
                    </li>
                  ))}
                  {buyerRfqs.data.total > buyerRfqs.data.items.length && <li><Link className="text-brand hover:underline" href="/rfqs">Browse all public RFQs</Link></li>}
                </ul>
              )}
            </section>
          )}

          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-ink">Featured Listings</h2>
              {products.length > 0 && (
                <button
                  type="button"
                  onClick={() => setTab("products")}
                  className="text-xs font-semibold text-brand hover:underline"
                >
                  View all listings →
                </button>
              )}
            </div>
            {catalogue.loading ? (
              <LoadingSkeleton rows={2} />
            ) : products.length === 0 ? (
              <EmptyState
                title="No public products listed by this company"
                description="Only approved public product listings appear on company storefronts."
              />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {products.slice(0, 3).map((p) => (
                  <ProductCard key={p.id} product={p} />
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {tab === "products" && (
        <section className="mt-6">
          <h2 className="mb-4 text-lg font-semibold text-ink">
            Published Agricultural Listings ({productCount})
          </h2>
          {catalogue.loading ? (
            <LoadingSkeleton rows={2} />
          ) : catalogue.error ? (
            <ErrorBanner error={catalogue.error} onRetry={catalogue.retry} />
          ) : products.length === 0 ? (
            <EmptyState
              title="No public products listed by this company"
              description="Only approved public product listings appear on company profiles."
            />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {products.map((p) => (
                <ProductCard key={p.id} product={p} />
              ))}
            </div>
          )}
          {(page > 1 || (catalogue.data?.total ?? 0) > page * 24) && (
            <nav aria-label="Company listings" className="mt-4 flex items-center justify-center gap-3 text-xs">
              <button
                type="button"
                className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 disabled:opacity-40"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <span className="text-muted">Page {page}</span>
              <button
                type="button"
                className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 disabled:opacity-40"
                disabled={(catalogue.data?.total ?? 0) <= page * 24}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </nav>
          )}
        </section>
      )}

      {tab === "compliance" && (
        <section className="panel mt-6 space-y-4 p-6">
          <h2 className="text-base font-semibold text-ink">Trade &amp; Compliance Summary</h2>
          <TrustBoundaryNotice title="Company verification scope">
            Verification covers the company record and submitted evidence for its stated scope and date. It does not
            confirm every product listing, current stock, price, buyer demand, or shipping capability.
          </TrustBoundaryNotice>

          <dl className="grid gap-4 rounded-lg border border-line bg-canvas p-4 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-muted">Verification Status</dt>
              <dd className="mt-1">
                <VerificationBadge status={company.verification_status} scope="Company" />
              </dd>
            </div>
            <div>
              <dt className="text-muted">Verified Registry Credentials</dt>
              <dd className="mt-1 flex flex-wrap gap-1.5">
                {verifiedBadges.length > 0 ? (
                  verifiedBadges.map((badge) => (
                    <span
                      key={badge}
                      className="inline-flex items-center gap-1 rounded border border-[#00d084]/40 bg-[#00d084]/12 px-2 py-0.5 font-semibold text-brand"
                    >
                      <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                      {badge}
                    </span>
                  ))
                ) : (
                  <span className="text-muted">No public registry badges verified yet</span>
                )}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Export / Import Markets</dt>
              <dd className="mt-1 font-medium text-ink">
                {exportMarkets.length > 0
                  ? exportMarkets.map((m) => getCountryName(m)).join(", ")
                  : "Global"}
              </dd>
            </div>
          </dl>
          <div className="space-y-2">
            <h3 className="font-semibold text-ink">Evidence reviewed</h3>
            {(company.verification_claims || []).length === 0 && <p className="text-sm text-muted">No reviewed evidence is available for public display.</p>}
            {company.verification_claims?.map((claim, index) => (
              <div key={`${claim.type}-${index}`} className="rounded-lg border border-line bg-canvas p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <strong>{claim.scope}</strong><VerificationBadge status={claim.status} />
                </div>
                <p className="mt-1 text-xs text-muted">Reviewed {new Date(claim.checked_at).toLocaleDateString()}
                  {claim.expires_at ? ` · Document expiry ${claim.expires_at}` : ""}</p>
                {safeExternalUrl(claim.source_url) && <a className="text-xs text-brand underline" href={safeExternalUrl(claim.source_url) || undefined}
                  target="_blank" rel="noopener noreferrer">View public source</a>}
              </div>
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-2 border-t border-line pt-3">
            <label className="text-xs text-muted">Report a concern
              <select className="input mt-1 block" value={reportReason} onChange={e => setReportReason(e.target.value)}>
                <option value="outdated_information">Outdated information</option>
                <option value="incorrect_information">Incorrect information</option>
                <option value="possible_duplicate">Possible duplicate</option>
                <option value="other">Other</option>
              </select>
            </label>
            <button className="btn-secondary px-3 py-2 text-xs" onClick={() => void reportProfile()}>Submit for review</button>
          </div>
        </section>
      )}

      {/* Contact & Inquiry (visible directly in Contact tab or via #inquiry anchor) */}
      <section className="mt-6 grid gap-6 lg:grid-cols-[1fr_1.4fr]" id="inquiry">
        <div className="panel space-y-3 p-5 text-xs">
          <h2 className="text-base font-semibold text-ink">Approved Public Contact</h2>
          <p className="text-muted">
            Companies control whether direct contact fields appear publicly. On-platform inquiries remain available anytime.
          </p>
          <div className="space-y-2 border-t border-line pt-3">
            <p className="flex items-center gap-2 text-ink">
              <Mail className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
              <span>
                {company.public_contact_email
                  ? company.public_contact_email
                  : "Protected — use on-platform Inquiry"}
              </span>
            </p>
            <p className="flex items-center gap-2 text-ink">
              <Phone className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
              <span>
                {company.public_contact_phone
                  ? company.public_contact_phone
                  : "Protected — use on-platform Inquiry"}
              </span>
            </p>
            <p className="flex items-center gap-2 text-ink">
              <Globe className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
              {safeWebsite ? (
                <a
                  href={safeWebsite}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-brand hover:underline"
                >
                  {company.website}
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              ) : (
                <span className="text-muted">Website not provided</span>
              )}
            </p>
          </div>
        </div>

        <InquiryForm
          targetId={company.id}
          organizationId={company.organization_id}
          companyType={company.company_type}
          initialSubject={`Inquiry for ${company.display_name}`}
        />
      </section>
    </div>
  );
}
