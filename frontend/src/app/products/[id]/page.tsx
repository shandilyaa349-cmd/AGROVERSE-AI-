"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Bookmark, MessageSquare, ShieldCheck, Package } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ProductOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { MarketplaceListingBadge, TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

import { CommodityImage } from "@/components/CommodityImage";

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const [product, setProduct] = useState<ProductOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [inquirySubject, setInquirySubject] = useState("");
  const [inquiryMsg, setInquiryMsg] = useState("");
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const loadProduct = useCallback(async () => {
    try {
      const data = await apiFetch<ProductOut>(`/products/${id}`, {
        auth: isAuthenticated,
      });
      setProduct(data);
      setInquirySubject(`Bulk inquiry: ${data.title} (HS ${data.hs_code})`);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id, isAuthenticated]);

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadProduct();
    });
    return () => {
      active = false;
    };
  }, [id, loadProduct]);

  const handleSaveLead = async () => {
    if (!product) return;
    if (!isAuthenticated) {
      router.push("/auth/login");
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

  const handleCreateInquiry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!product) return;
    if (!isAuthenticated) {
      router.push("/auth/login");
      return;
    }
    try {
      await apiFetch<{ id: string }>("/inquiries", {
        method: "POST",
        body: JSON.stringify({
          supplier_org_id: product.organization_id,
          product_id: product.id,
          subject: inquirySubject,
          initial_message: inquiryMsg,
        }),
      });
      router.push("/inquiries");
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : "Could not open inquiry.");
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
        <Link href="/products" className="mb-4 inline-flex items-center gap-1.5 text-xs text-[#00d084] hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Products
        </Link>
        <ErrorBanner
          error={error || new Error("Product not found")}
          onRetry={() => {
            setLoading(true);
            void loadProduct();
          }}
        />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <Link href="/products" className="inline-flex items-center gap-1.5 text-xs text-[#00d084] hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Product Catalog
      </Link>

      {actionNotice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2.5 text-xs text-[#00d084]">
          {actionNotice}
        </div>
      )}

      <div className="mt-4 grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <section className="panel p-6">
          <CommodityImage title={product.title} detail />
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill label={product.category_slug} tone="emerald" />
            <span className="rounded bg-[#0a0f1e] px-2.5 py-0.5 font-mono text-xs text-slate-200">
              HS {product.hs_code}
            </span>
            <DemoBadge isDemo={product.is_demo} />
            <MarketplaceListingBadge />
            {product.supplier_verification_status && (
              <VerificationBadge status={product.supplier_verification_status} scope="Supplier" />
            )}
          </div>

          <h1 className="mt-4 text-2xl font-bold text-white">{product.title}</h1>
          {product.variety_grade && (
            <p className="mt-1 text-xs font-medium text-[#00d084]">
              Variety / Grade: {product.variety_grade}
            </p>
          )}
          <p className="mt-3 text-sm leading-relaxed text-slate-300">
            {product.description || "Bulk agricultural commodity specification."}
          </p>

          <div className="mt-4">
            <TrustBoundaryNotice title="Listing disclosure">
              This is a marketplace listing. Availability, price, quantity, certifications, and shipping ability are
              supplier-declared until confirmed through evidence, a quote, and an agreed order. Government trade
              statistics describe market activity; they do not verify this product.
            </TrustBoundaryNotice>
          </div>

          <dl className="mt-6 grid grid-cols-2 gap-4 rounded-xl bg-[#0a0f1e]/70 p-4 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-slate-400">MOQ</dt>
              <dd className="font-semibold text-white">
                {product.moq} {product.unit}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Indicative Price</dt>
              <dd className="font-semibold text-[#f59e0b]">
                {product.price_min_usd != null
                  ? `$${product.price_min_usd}${product.price_max_usd ? `–$${product.price_max_usd}` : ""} / ${product.unit}`
                  : "Quote via RFQ"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Origin</dt>
              <dd className="font-semibold text-white">
                {[product.origin_state, product.origin_country].filter(Boolean).join(", ")}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Availability</dt>
              <dd className="capitalize text-slate-200">{product.availability_status.replaceAll("_", " ")}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Harvest / Crop</dt>
              <dd className="text-slate-200">{product.harvest_season || "Year-round / Seasonal"}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Destination Markets</dt>
              <dd className="text-slate-200">
                {product.destination_markets?.join(", ") || "GLOBAL"}
              </dd>
            </div>
          </dl>

          {product.packaging_details && (
            <div className="mt-4 rounded-lg border border-[#25334d] p-4">
              <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <Package className="h-3.5 w-3.5 text-[#00d084]" /> Packaging & Grade Specs
              </h2>
              <p className="mt-1.5 text-sm text-slate-200">{product.packaging_details}</p>
            </div>
          )}

          {product.certifications && product.certifications.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-2">
              {product.certifications.map((cert) => (
                <span
                  key={cert}
                  className="inline-flex items-center gap-1 rounded-full border border-[#00d084]/30 bg-[#00d084]/10 px-3 py-1 text-xs text-[#00d084]"
                >
                  <ShieldCheck className="h-3.5 w-3.5" /> {cert}
                </span>
              ))}
            </div>
          )}
        </section>

        <aside className="space-y-4">
          <div className="panel p-5">
            <h2 className="text-sm font-semibold text-white">Supplier Profile</h2>
            <p className="mt-1 text-sm text-slate-300">
              {product.supplier_name || "Approved Agricultural Supplier"}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Link
                href={`/companies/${product.company_id}`}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                View Company Profile
              </Link>
              <button
                type="button"
                onClick={() => void handleSaveLead()}
                className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-xs"
              >
                <Bookmark className="h-3.5 w-3.5" /> Save Lead
              </button>
            </div>
          </div>

          <form onSubmit={handleCreateInquiry} className="panel space-y-3 p-5">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-white">
              <MessageSquare className="h-4 w-4 text-[#00d084]" /> Send Direct Inquiry
            </h2>
            <div>
              <label htmlFor="inq-subject" className="mb-1 block text-xs text-slate-300">
                Subject
              </label>
              <input
                id="inq-subject"
                type="text"
                required
                value={inquirySubject}
                onChange={(e) => setInquirySubject(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="inq-msg" className="mb-1 block text-xs text-slate-300">
                Quantity, destination port & requirements
              </label>
              <textarea
                id="inq-msg"
                rows={4}
                required
                value={inquiryMsg}
                onChange={(e) => setInquiryMsg(e.target.value)}
                placeholder="Share volume, moisture %, destination port, incoterms (FOB/CIF)..."
                className="input-dark"
              />
            </div>
            <button type="submit" className="btn-primary w-full py-2 text-xs">
              {isAuthenticated ? "Send Inquiry" : "Sign In to Send Inquiry"}
            </button>
            <Link href="/rfqs" className="btn-amber block w-full py-2 text-center text-xs">
              Or Create Formal RFQ
            </Link>
          </form>
        </aside>
      </div>
    </div>
  );
}
