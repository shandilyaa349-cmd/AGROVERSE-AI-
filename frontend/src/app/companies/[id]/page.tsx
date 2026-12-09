"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Building2, Globe, MapPin, Mail } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { CompanyPublicOut, PaginatedResponse, ProductOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { ProductCard } from "@/components/ProductCard";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

export default function CompanyProfilePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { isAuthenticated } = useAuth();
  const [company, setCompany] = useState<CompanyPublicOut | null>(null);
  const [products, setProducts] = useState<ProductOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadCompany = useCallback(async () => {
    try {
      const comp = await apiFetch<CompanyPublicOut>(`/companies/${id}`, {
        auth: isAuthenticated,
      });
      setCompany(comp);
      const prodRes = await apiFetch<PaginatedResponse<ProductOut>>(
        `/products?page=1&page_size=50`,
        { auth: false }
      ).catch(() => ({ items: [], total: 0, page: 1, page_size: 50 }));
      setProducts((prodRes.items || []).filter((p) => p.company_id === id));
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
      if (active) return loadCompany();
    });
    return () => {
      active = false;
    };
  }, [id, loadCompany]);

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
        <Link href="/suppliers" className="mb-4 inline-flex items-center gap-1.5 text-xs text-[#00d084]">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Directory
        </Link>
        <ErrorBanner
          error={error || new Error("Company not found")}
          onRetry={() => {
            setLoading(true);
            void loadCompany();
          }}
        />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link href="/suppliers" className="inline-flex items-center gap-1.5 text-xs text-[#00d084] hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Directory
      </Link>

      <section className="panel mt-4 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill label={company.company_type} tone="emerald" />
              <VerificationBadge status={company.verification_status} scope="Company" />
              <DemoBadge isDemo={company.is_demo} />
            </div>
            <h1 className="mt-3 flex items-center gap-2.5 text-2xl font-bold text-white">
              <Building2 className="h-6 w-6 text-[#00d084]" aria-hidden="true" />
              {company.display_name}
            </h1>
            <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
              <MapPin className="h-3.5 w-3.5" />
              {[company.city, company.state_province, company.country].filter(Boolean).join(", ")}
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                if (!isAuthenticated) {
                  router.push("/auth/login");
                } else {
                  router.push("/inquiries");
                }
              }}
              className="btn-primary px-4 py-2 text-xs"
            >
              Message / Inquire
            </button>
          </div>
        </div>

        {company.description && (
          <p className="mt-4 max-w-3xl text-sm leading-relaxed text-slate-300">
            {company.description}
          </p>
        )}

        <div className="mt-4">
          <TrustBoundaryNotice title="Company verification scope">
            Verification covers the company record and submitted evidence for its stated scope and date. It does not
            confirm every product listing, current stock, price, buyer demand, or shipping capability.
          </TrustBoundaryNotice>
        </div>

        <div className="mt-5 grid gap-3 border-t border-[#25334d] pt-4 text-xs sm:grid-cols-3">
          <div>
            <span className="text-slate-400">Primary Agricultural Categories</span>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {(company.primary_categories || []).map((c) => (
                <span key={c} className="rounded bg-[#0a0f1e] px-2 py-0.5 text-slate-200">
                  {c.replaceAll("_", " ")}
                </span>
              ))}
            </div>
          </div>
          <div>
            <span className="text-slate-400">Website</span>
            <p className="mt-1 flex items-center gap-1 text-slate-200">
              <Globe className="h-3.5 w-3.5 text-[#00d084]" />
              {company.website ? company.website : "Not provided"}
            </p>
          </div>
          <div>
            <span className="text-slate-400">Approved Public Contact</span>
            <p className="mt-1 flex items-center gap-1 text-slate-200">
              <Mail className="h-3.5 w-3.5 text-[#00d084]" />
              {company.public_contact_email
                ? company.public_contact_email
                : "Protected — use on-platform Inquiry"}
            </p>
          </div>
        </div>
      </section>

      <section className="mt-8">
        <h2 className="mb-4 text-lg font-semibold text-white">Published Agricultural Listings</h2>
        {products.length === 0 ? (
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
      </section>
    </div>
  );
}
