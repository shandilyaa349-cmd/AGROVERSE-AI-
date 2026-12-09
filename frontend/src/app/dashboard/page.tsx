"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Building2,
  PackagePlus,
  Bookmark,
  ShieldCheck,
  TrendingUp,
  Trash2,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AG_CATEGORIES, COMMON_COUNTRIES, COMMON_UNITS } from "@/lib/constants";
import type {
  CompanyPublicOut,
  PaginatedResponse,
  ProductOut,
  SavedLeadOut,
} from "@/lib/types";
import { ApprovalBadge, DemoBadge, StatusPill } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

export default function DashboardPage() {
  const { isAuthenticated, user, org, role, quota, refreshSession } = useAuth();
  const [leads, setLeads] = useState<SavedLeadOut[]>([]);
  const [myProducts, setMyProducts] = useState<ProductOut[]>([]);
  const [myCompany, setMyCompany] = useState<CompanyPublicOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [compSummary, setCompSummary] = useState("");
  const [compCity, setCompCity] = useState("");
  const [compState, setCompState] = useState("");
  const [compWebsite, setCompWebsite] = useState("");
  const [compCat, setCompCat] = useState("spices");

  const [prodTitle, setProdTitle] = useState("");
  const [prodCat, setProdCat] = useState("spices");
  const [prodHs, setProdHs] = useState("091030");
  const [prodOrigin, setProdOrigin] = useState("IN");
  const [prodMoq, setProdMoq] = useState("5");
  const [prodUnit, setProdUnit] = useState("mt");
  const [prodPriceMin, setProdPriceMin] = useState("1400");
  const [prodDesc, setProdDesc] = useState("");

  const orgId = org?.id;

  const loadWorkspace = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [leadsRes, prodRes, compRes] = await Promise.all([
        apiFetch<PaginatedResponse<SavedLeadOut> | SavedLeadOut[]>("/leads").catch(() => []),
        apiFetch<PaginatedResponse<ProductOut>>("/products?page=1&page_size=50").catch(() => ({
          items: [],
          total: 0,
          page: 1,
          page_size: 50,
        })),
        apiFetch<PaginatedResponse<CompanyPublicOut>>("/companies?page=1&page_size=50").catch(
          () => ({ items: [], total: 0, page: 1, page_size: 50 })
        ),
      ]);
      setLeads(Array.isArray(leadsRes) ? leadsRes : leadsRes.items || []);
      const allProds = prodRes.items || [];
      setMyProducts(orgId ? allProds.filter((p) => p.organization_id === orgId) : allProds);
      const mine = (compRes.items || []).find((c) => c.organization_id === orgId) || null;
      setMyCompany(mine);
      if (mine) {
        setCompCity(mine.city || "");
        setCompState(mine.state_province || "");
        setCompWebsite(mine.website || "");
        setCompSummary(mine.description || "");
        if (mine.primary_categories?.length) {
          setCompCat(mine.primary_categories[0]);
        }
      }
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, orgId]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadWorkspace();
    });
    return () => {
      active = false;
    };
  }, [loadWorkspace]);

  const handleDeleteLead = async (leadId: string) => {
    try {
      await apiFetch(`/leads/${leadId}`, { method: "DELETE" });
      setLeads((prev) => prev.filter((l) => l.id !== leadId));
    } catch (err) {
      setError(err);
    }
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!myCompany) {
      setError(new Error("Company record not found for this organization."));
      return;
    }
    setNotice(null);
    setError(null);
    try {
      await apiFetch(`/companies/${myCompany.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          state_province: compState.trim() || null,
          city: compCity.trim() || null,
          description: compSummary.trim(),
          website: compWebsite.trim() || null,
          primary_categories: [compCat],
        }),
      });
      setNotice("Company public profile updated.");
      void loadWorkspace();
    } catch (err) {
      setError(err);
    }
  };

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    setError(null);
    try {
      await apiFetch("/products", {
        method: "POST",
        body: JSON.stringify({
          title: prodTitle.trim(),
          category_slug: prodCat,
          hs_code: prodHs.trim(),
          origin_country: prodOrigin,
          destination_markets: ["GLOBAL"],
          description: prodDesc.trim() || null,
          moq: Number(prodMoq),
          unit: prodUnit,
          price_min_usd: prodPriceMin ? Number(prodPriceMin) : null,
          availability_status: "in_stock",
        }),
      });
      setProdTitle("");
      setProdDesc("");
      setNotice("Agricultural listing created.");
      void loadWorkspace();
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <h1 className="text-2xl font-bold text-white">Organization Dashboard</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in to manage your agricultural company profile, listings, saved leads, compliance verification, and quotas.
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <Link href="/auth/login" className="btn-primary px-4 py-2 text-xs">Sign In</Link>
            <Link href="/auth/register" className="btn-secondary px-4 py-2 text-xs">Join Free</Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-white">{org?.name || "Workspace"}</h1>
            <StatusPill label={role} tone="emerald" />
            <DemoBadge isDemo={org?.is_demo} />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Signed in as {user?.full_name} ({user?.email}) · Country: {org?.country}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void refreshSession()}
            className="btn-secondary px-3 py-1.5 text-xs"
          >
            Renew Token
          </button>
          <Link href="/verification" className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs">
            <ShieldCheck className="h-3.5 w-3.5 text-[#00d084]" /> Verification
          </Link>
          <Link href="/trade-intelligence" className="btn-primary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs">
            <TrendingUp className="h-3.5 w-3.5" /> Trade Intelligence
          </Link>
        </div>
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}
      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      {quota && (
        <section className="mt-6 grid gap-4 sm:grid-cols-3">
          <div className="panel p-4 text-xs">
            <p className="text-slate-400">Daily AI / Research Jobs</p>
            <p className="mt-1 text-lg font-bold text-white">
              {quota.daily_ai_jobs_used} / {quota.daily_ai_jobs_limit}
            </p>
          </div>
          <div className="panel p-4 text-xs">
            <p className="text-slate-400">Evidence Storage Used</p>
            <p className="mt-1 text-lg font-bold text-white">
              {(quota.storage_bytes_used / (1024 * 1024)).toFixed(2)} MB /{" "}
              {(quota.storage_bytes_limit / (1024 * 1024)).toFixed(0)} MB
            </p>
          </div>
          <div className="panel p-4 text-xs">
            <p className="text-slate-400">Daily RFQ Usage / Cap</p>
            <p className="mt-1 text-lg font-bold text-[#00d084]">
              {quota.daily_rfqs_used ?? 0} / {quota.daily_rfqs_limit}
            </p>
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <form onSubmit={handleSaveCompany} className="panel space-y-3 p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Building2 className="h-4 w-4 text-[#00d084]" /> Organization Public Profile
          </h2>
          <p className="text-xs text-slate-400">
            Update approved public fields (private contact details remain hidden unless explicitly opted in).
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="text"
              placeholder="City (e.g. Unjha / Nashik)"
              value={compCity}
              onChange={(e) => setCompCity(e.target.value)}
              className="input-dark"
            />
            <input
              type="text"
              placeholder="State / Region (e.g. Gujarat)"
              value={compState}
              onChange={(e) => setCompState(e.target.value)}
              className="input-dark"
            />
            <input
              type="url"
              placeholder="Website URL (https://...)"
              value={compWebsite}
              onChange={(e) => setCompWebsite(e.target.value)}
              className="input-dark"
            />
            <select
              aria-label="Primary agricultural category"
              value={compCat}
              onChange={(e) => setCompCat(e.target.value)}
              className="input-dark"
            >
              {AG_CATEGORIES.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name}</option>
              ))}
            </select>
          </div>
          <textarea
            rows={2}
            required
            placeholder="Company export/import focus, certifications, and bulk capacity..."
            value={compSummary}
            onChange={(e) => setCompSummary(e.target.value)}
            className="input-dark"
          />
          <button type="submit" className="btn-primary px-4 py-2 text-xs">
            Save Public Profile
          </button>
        </form>

        <section className="panel p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Bookmark className="h-4 w-4 text-[#f59e0b]" /> Saved Leads ({leads.length})
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Private organization-scoped shortlist of buyers and suppliers.
          </p>
          <div className="mt-4 space-y-2.5">
            {loading ? (
              <LoadingSkeleton rows={2} />
            ) : leads.length === 0 ? (
              <EmptyState
                title="No saved leads yet"
                description="Use the Save button on any product, supplier, or buyer card to build your private shortlist."
              />
            ) : (
              leads.map((lead) => (
                <div
                  key={lead.id}
                  className="flex items-start justify-between gap-2 rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs"
                >
                  <div>
                    <p className="font-medium text-white">
                      {lead.notes || `Saved ${lead.target_type}`}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-400">
                      Type: {lead.target_type}
                      {lead.tags && lead.tags.length > 0 ? ` · ${lead.tags.join(", ")}` : ""}
                    </p>
                  </div>
                  <button
                    type="button"
                    aria-label="Remove saved lead"
                    onClick={() => void handleDeleteLead(lead.id)}
                    className="rounded p-1 text-slate-400 hover:text-rose-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {(role === "supplier" || role === "admin") && (
        <section className="panel mt-6 p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <PackagePlus className="h-4 w-4 text-[#00d084]" /> Publish Bulk Agricultural Product
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Server validates agricultural category & matching HS code prefix (`422` if non-agricultural).
          </p>
          <div className="mt-3">
            <TrustBoundaryNotice title="Publishing creates a marketplace listing">
              Stock, price, quantity, certifications, and shipping ability remain supplier-declared until separately
              supported by evidence, a quote, and an agreed order. Government statistics do not verify this listing.
            </TrustBoundaryNotice>
          </div>
          <form onSubmit={handleCreateProduct} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <input
              type="text"
              required
              placeholder="Product title (e.g. Salem Turmeric Fingers)"
              value={prodTitle}
              onChange={(e) => setProdTitle(e.target.value)}
              className="input-dark sm:col-span-2"
            />
            <select
              aria-label="Category"
              value={prodCat}
              onChange={(e) => setProdCat(e.target.value)}
              className="input-dark"
            >
              {AG_CATEGORIES.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name}</option>
              ))}
            </select>
            <input
              type="text"
              required
              placeholder="HS Code (e.g. 091030)"
              value={prodHs}
              onChange={(e) => setProdHs(e.target.value)}
              className="input-dark font-mono"
            />
            <select
              aria-label="Origin country"
              value={prodOrigin}
              onChange={(e) => setProdOrigin(e.target.value)}
              className="input-dark"
            >
              {COMMON_COUNTRIES.map((c) => (
                <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
              ))}
            </select>
            <input
              type="number"
              required
              min="1"
              placeholder="MOQ"
              value={prodMoq}
              onChange={(e) => setProdMoq(e.target.value)}
              className="input-dark"
            />
            <select
              aria-label="Unit"
              value={prodUnit}
              onChange={(e) => setProdUnit(e.target.value)}
              className="input-dark"
            >
              {COMMON_UNITS.map((u) => (
                <option key={u} value={u}>{u}</option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              placeholder="Min USD / unit"
              value={prodPriceMin}
              onChange={(e) => setProdPriceMin(e.target.value)}
              className="input-dark"
            />
            <input
              type="text"
              placeholder="Specifications, moisture %, harvest year, grade..."
              value={prodDesc}
              onChange={(e) => setProdDesc(e.target.value)}
              className="input-dark sm:col-span-3"
            />
            <button type="submit" className="btn-primary px-4 py-2 text-xs">
              Publish Listing
            </button>
          </form>

          {myProducts.length > 0 && (
            <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {myProducts.map((p) => (
                <div key={p.id} className="rounded-lg border border-[#25334d] bg-[#0a0f1e] p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white">{p.title}</span>
                    <ApprovalBadge status={p.moderation_status} />
                  </div>
                  <p className="mt-1 font-mono text-slate-400">
                    HS {p.hs_code} · {p.moq} {p.unit}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
