"use client";

import React, { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Bookmark, Building2, Package, ShieldCheck } from "lucide-react";
import { useSessionData } from "@/lib/use-public-data";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { getCountryName } from "@/lib/constants";
import type { ProductOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { MarketplaceListingBadge, TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";
import { InquiryForm } from "@/components/InquiryForm";
import { CommodityImage } from "@/components/CommodityImage";

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const { data: product, loading, error, retry } = useSessionData<ProductOut>(
    `/products/${encodeURIComponent(id)}`
  );
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const handleSaveLead = async () => {
    if (!product) return;
    if (!isAuthenticated) {
      router.push(`/auth/login?next=${encodeURIComponent(`/products/${product.id}`)}`);
      return;
    }
    try {
      await apiFetch("/leads", {
        method: "POST",
        body: JSON.stringify({
          target_type: "product",
          target_id: product.id,
          notes: `Product detail: ${product.title}`,
          tags: [product.category_slug, product.hs_code],
        }),
      });
      setActionNotice("Product saved to your Saved Leads.");
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : "Failed to save lead.");
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (error || !product) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-8">
        <Link href="/products" className="mb-4 inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Products
        </Link>
        <ErrorBanner error={error || new Error("Product not found")} onRetry={retry} />
      </div>
    );
  }

  const supplierName = product.company_name || product.supplier_name || "Supplier profile";
  const supplierVerification =
    product.company_verification_status || product.supplier_verification_status;
  const companyType =
    (product.company_type as "buyer" | "supplier" | "both" | undefined) || "supplier";

  return (
    <div className="product-detail-page mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link href="/products" className="inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Product Catalog
      </Link>

      {actionNotice && (
        <div role="status" className="mt-4 rounded-lg border border-line bg-leaf px-4 py-2.5 text-sm font-medium text-brand">
          {actionNotice}
        </div>
      )}

      <header className="product-detail-heading">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill label={product.category_slug} tone="emerald" />
          <Link href={`/products?hs_code=${encodeURIComponent(product.hs_code)}`} className="detail-hs-link">
            HS {product.hs_code}
          </Link>
          <DemoBadge isDemo={product.is_demo} />
          <MarketplaceListingBadge />
          {supplierVerification && <VerificationBadge status={supplierVerification} scope="Supplier" />}
        </div>
        <h1 className="mt-3 text-ink">{product.title}</h1>
        {product.variety_grade && <p className="mt-1 text-sm text-muted">Variety or grade · {product.variety_grade}</p>}
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <span className="text-sm text-muted lg:hidden">Minimum order {product.moq} {product.unit}</span>
          <a href="#product-inquiry" className="btn-primary min-h-[44px] px-4 py-2 text-sm">Go to inquiry</a>
          {isAuthenticated && <Link className="btn-secondary min-h-[44px] px-4 py-2 text-sm" href={`/research-reports?kind=suppliers&id=${product.id}`}>
            Create supplier evaluation
          </Link>}
        </div>
      </header>

      <div className="product-detail-grid">
        <section className="panel product-detail-body p-4 sm:p-6" aria-label="Product information">
          <CommodityImage
            title={product.title}
            hsCode={product.hs_code}
            categorySlug={product.category_slug}
            detail
          />

          <h2 className="mt-4 text-xl font-semibold text-ink">Product details</h2>
          <p className="mt-3 text-sm leading-relaxed text-muted">
            {product.description || "Bulk agricultural commodity specification."}
          </p>

          <div className="mt-4">
            <TrustBoundaryNotice title="Supplier-provided details" tone="info">
              Price, availability, minimum order, certifications and shipping details are supplied by the seller.
              Confirm them with the supplier before ordering. {" "}
              <a href="#product-inquiry" className="font-semibold text-brand underline">Request confirmation</a>
            </TrustBoundaryNotice>
          </div>

          {/* Commercial & Trade Specifications Table */}
          <div className="mt-6">
            <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
              Commercial &amp; Trade Specifications
            </h2>
            <dl className="grid grid-cols-2 gap-4 rounded-xl border border-line bg-canvas p-4 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-xs text-muted">Minimum Order (MOQ)</dt>
                <dd className="font-semibold text-ink">
                  {product.moq} {product.unit}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Indicative Price</dt>
                <dd className="font-semibold text-warning">
                  {product.price_min_usd != null
                    ? `$${product.price_min_usd}${
                        product.price_max_usd ? `–$${product.price_max_usd}` : ""
                      } / ${product.unit}`
                    : "Quote via RFQ"}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Origin</dt>
                <dd className="font-semibold text-ink">
                  {[product.origin_state, getCountryName(product.origin_country)]
                    .filter(Boolean)
                    .join(", ")}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Availability</dt>
                <dd className="capitalize text-ink">
                  {product.availability_status.replaceAll("_", " ")}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Harvest / Crop Season</dt>
                <dd className="text-ink">{product.harvest_season || "Not provided"}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Destination Markets</dt>
                <dd className="text-ink">
                  {product.destination_markets?.length
                    ? product.destination_markets.map((m) => getCountryName(m)).join(", ")
                    : "Not provided"}
                </dd>
              </div>
            </dl>
          </div>

          {/* Structured Quick Details */}
          <div className="mt-4 overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-left text-xs">
              <tbody className="divide-y divide-[#25334d]">
                <tr className="bg-canvas">
                  <th className="w-40 px-3 py-2 font-semibold text-muted">HS Code</th>
                  <td className="px-3 py-2 font-mono text-ink">{product.hs_code}</td>
                </tr>
                <tr className="bg-paper">
                  <th className="px-3 py-2 font-semibold text-muted">Variety / Grade</th>
                  <td className="px-3 py-2 text-ink">{product.variety_grade || "Not provided"}</td>
                </tr>
                <tr className="bg-canvas">
                  <th className="px-3 py-2 font-semibold text-muted">Origin Region</th>
                  <td className="px-3 py-2 text-ink">
                    {[product.origin_state, getCountryName(product.origin_country)].filter(Boolean).join(", ")}
                  </td>
                </tr>
                <tr className="bg-paper">
                  <th className="px-3 py-2 font-semibold text-muted">Price Basis</th>
                  <td className="px-3 py-2 text-ink">
                    {product.disclosure?.price_basis?.replaceAll("_", " ") || "Supplier indicative / RFQ"}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {product.packaging_details && (
            <div className="mt-4 rounded-lg border border-line bg-canvas p-4">
              <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
                <Package className="h-3.5 w-3.5 text-brand" /> Packaging &amp; Grade Specs
              </h2>
              <p className="mt-1.5 text-sm text-ink">{product.packaging_details}</p>
            </div>
          )}

          {product.certifications && product.certifications.length > 0 && (
            <div className="mt-4">
              <p className="mb-2 text-xs font-semibold text-muted">Supplier-declared certifications</p>
              <div className="flex flex-wrap gap-2">
              {product.certifications.map((cert) => (
                <Link
                  key={cert}
                  href={`/products?certification=${encodeURIComponent(cert)}${product.is_demo ? "&include_demo=true" : ""}`}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-full border border-[#00d084]/40 bg-[#00d084]/12 px-3 py-1 text-xs font-medium text-brand hover:bg-[#00d084]/20"
                >
                  <ShieldCheck className="h-3.5 w-3.5" /> {cert}
                </Link>
              ))}
              </div>
            </div>
          )}
        </section>

        <aside className="space-y-4" aria-label="Trade and supplier information">
          <section className="panel p-5 sm:p-6">
            <h2 className="text-xl font-semibold text-ink">Trade details</h2>
            <dl className="detail-trade-list">
              <div><dt>Minimum order</dt><dd>{product.moq} {product.unit}</dd></div>
              <div>
                <dt>Indicative price</dt>
                <dd>{product.price_min_usd != null
                  ? `$${product.price_min_usd}${product.price_max_usd != null ? `–$${product.price_max_usd}` : ""} / ${product.unit}`
                  : "Quote via RFQ"}</dd>
              </div>
              <div><dt>Origin</dt><dd>{[product.origin_state, getCountryName(product.origin_country)].filter(Boolean).join(", ")}</dd></div>
              <div><dt>Availability</dt><dd className="capitalize">{product.availability_status.replaceAll("_", " ")}</dd></div>
              <div><dt>Available quantity</dt><dd>{product.available_quantity == null ? "Not provided" : `${product.available_quantity} ${product.unit}`}</dd></div>
              <div><dt>GST rate</dt><dd>{product.gst_rate_percent == null ? "Not provided" : `${product.gst_rate_percent}%`}</dd></div>
              <div><dt>Incoterm</dt><dd>{product.incoterm ? [product.incoterm, product.named_place, product.incoterms_edition].filter(Boolean).join(" · ") : "Not provided"}</dd></div>
              <div><dt>Lead time</dt><dd>{product.lead_time_days == null ? "Not provided" : `${product.lead_time_days} days`}</dd></div>
              <div><dt>Payment terms</dt><dd>{product.payment_terms || "Not provided"}</dd></div>
            </dl>
          </section>
          <div className="panel p-5">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <Building2 className="h-4 w-4 text-brand" aria-hidden="true" />
              Supplier Storefront
            </h2>
            <p className="mt-1.5 text-sm font-medium text-ink">{supplierName}</p>
            {(product.company_country || supplierVerification) && (
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted">
                {product.company_country && <span>{getCountryName(product.company_country)}</span>}
                {supplierVerification && <VerificationBadge status={supplierVerification} />}
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <Link
                href={`/companies/${product.company_id}`}
                className="btn-secondary min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs"
              >
                View Storefront
              </Link>
              <button
                type="button"
                onClick={() => void handleSaveLead()}
                className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1 px-3 py-1.5 text-xs"
              >
                <Bookmark className="h-3.5 w-3.5" /> Save Lead
              </button>
            </div>
          </div>

          <div id="product-inquiry" className="scroll-mt-24">
            <InquiryForm
              key={product.id}
              product
              targetId={product.id}
              organizationId={product.organization_id}
              companyType={companyType}
              initialSubject={`Bulk inquiry: ${product.title} (HS ${product.hs_code})`}
              rfqPrefill={{
                title: product.title,
                category: product.category_slug,
                hs_code: product.hs_code,
                quantity: product.moq,
                unit: product.unit,
              }}
            />
          </div>
        </aside>
      </div>
    </div>
  );
}
