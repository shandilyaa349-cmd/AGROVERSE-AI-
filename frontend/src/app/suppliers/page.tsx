"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { AG_CATEGORIES, COMMON_COUNTRIES } from "@/lib/constants";
import { useAuth } from "@/lib/auth";
import type { CompanyPublicOut, PaginatedResponse } from "@/lib/types";
import { CompanyCard } from "@/components/CompanyCard";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

function SuppliersContent() {
  const searchParams = useSearchParams();
  const { isAuthenticated } = useAuth();
  const [q, setQ] = useState(searchParams.get("q") || "");
  const [countryCode, setCountryCode] = useState("");
  const [category, setCategory] = useState("");
  const [verificationStatus, setVerificationStatus] = useState("");
  const [includeDemo, setIncludeDemo] = useState(true);
  const [items, setItems] = useState<CompanyPublicOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSuppliers = useCallback(async () => {
    try {
      const qs = buildQueryString({
        company_type: "supplier",
        q: q.trim() || undefined,
        country_code: countryCode || undefined,
        category: category || undefined,
        verification_status: verificationStatus || undefined,
        include_demo: includeDemo,
        page: 1,
        page_size: 24,
      });
      const res = await apiFetch<PaginatedResponse<CompanyPublicOut>>(`/companies${qs}`, {
        auth: false,
      });
      setItems(res.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [q, countryCode, category, verificationStatus, includeDemo]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadSuppliers();
    });
    return () => {
      active = false;
    };
  }, [loadSuppliers]);

  const handleSaveLead = async (company: CompanyPublicOut) => {
    if (!isAuthenticated) {
      setNotice("Sign in to save suppliers to Saved Leads.");
      return;
    }
    try {
      await apiFetch("/leads", {
        method: "POST",
        body: JSON.stringify({
          target_type: "company",
          target_id: company.id,
          notes: `Supplier finder: ${company.display_name}`,
          tags: company.primary_categories,
        }),
      });
      setNotice(`Saved ${company.display_name} to Saved Leads.`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Unable to save lead.");
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div>
        <h1 className="text-2xl font-bold text-white sm:text-3xl">Supplier Finder</h1>
        <p className="mt-1 text-xs text-slate-400">
          Discover approved India-first and international agricultural exporters. Public projections omit private documents and unapproved contacts.
        </p>
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}

      <div className="panel mt-6 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
          <input
            type="search"
            aria-label="Search suppliers"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Supplier name, city, spice..."
            className="input-dark pl-8"
          />
        </div>
        <select
          aria-label="Country filter"
          value={countryCode}
          onChange={(e) => setCountryCode(e.target.value)}
          className="input-dark"
        >
          <option value="">All Countries</option>
          {COMMON_COUNTRIES.map((c) => (
            <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
          ))}
        </select>
        <select
          aria-label="Category filter"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="input-dark"
        >
          <option value="">All Categories</option>
          {AG_CATEGORIES.map((c) => (
            <option key={c.slug} value={c.slug}>{c.name}</option>
          ))}
        </select>
        <select
          aria-label="Verification status filter"
          value={verificationStatus}
          onChange={(e) => setVerificationStatus(e.target.value)}
          className="input-dark"
        >
          <option value="">Any Verification</option>
          <option value="verified">Verified</option>
          <option value="pending">Pending</option>
          <option value="unverified">Unverified</option>
        </select>
        <label className="flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={includeDemo}
            onChange={(e) => setIncludeDemo(e.target.checked)}
            className="h-4 w-4 accent-[#00d084]"
          />
          Include DEMO profiles
        </label>
      </div>

      <div className="mt-6">
        {loading ? (
          <LoadingSkeleton rows={4} />
        ) : error ? (
          <ErrorBanner
            error={error}
            onRetry={() => {
              setLoading(true);
              void loadSuppliers();
            }}
          />
        ) : items.length === 0 ? (
          <EmptyState
            title="No suppliers matched your filters"
            description="Adjust country, category, or verification filters to view approved suppliers."
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((company) => (
              <CompanyCard
                key={company.id}
                company={company}
                onSaveLead={(c) => void handleSaveLead(c)}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function SuppliersPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-7xl px-4 py-8"><LoadingSkeleton rows={3} /></div>}>
      <SuppliersContent />
    </Suspense>
  );
}
