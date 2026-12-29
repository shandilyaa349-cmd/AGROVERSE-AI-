"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  Bookmark,
  Building2,
  CheckCircle2,
  Edit3,
  ExternalLink,
  MailCheck,
  PackagePlus,
  ShieldCheck,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { resolveLeadHref } from "@/lib/lead-utils";
import {
  AGRI_CERTIFICATIONS,
  AG_CATEGORIES,
  COMMON_COUNTRIES,
  COMMON_UNITS,
  getCountryName,
} from "@/lib/constants";
import type {
  CompanyPrivateOut,
  PaginatedResponse,
  ProductOut,
  SavedLeadOut,
} from "@/lib/types";

const EMPTY_TRADE_DETAILS = {
  available_quantity: "", gst_rate_percent: "", incoterm: "", incoterms_edition: "2020",
  named_place: "", lead_time_days: "", payment_terms: "",
};
const INCOTERMS = ["EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"];
import { ApprovalBadge, DemoBadge, StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { HsSuggestInput } from "@/components/HsSuggestInput";
import { TradeActivityPanel } from "@/components/trade/TradeActivityPanel";

function DashboardContent() {
  const searchParams = useSearchParams();
  const onboardingFlag = searchParams.get("onboarding") === "1";
  const {
    isAuthenticated,
    loading: authLoading,
    user,
    org,
    role,
    membership,
    quota,
    canSupply,
    refreshSession,
    hydrateMe,
  } = useAuth();
  const canEditCompany = role !== "moderator" && (Boolean(membership?.is_primary) || role === "admin");

  const [leads, setLeads] = useState<SavedLeadOut[]>([]);
  const [myProducts, setMyProducts] = useState<ProductOut[]>([]);
  const [myCompany, setMyCompany] = useState<CompanyPrivateOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Email verification UI state
  const [emailVerifySent, setEmailVerifySent] = useState(false);
  const [emailVerifyToken, setEmailVerifyToken] = useState("");
  const [verifyingEmail, setVerifyingEmail] = useState(false);

  // Full Company Profile Editor state
  const [legalName, setLegalName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [companyType, setCompanyType] = useState<"buyer" | "supplier" | "both">("supplier");
  const [compCountry, setCompCountry] = useState("IN");
  const [compState, setCompState] = useState("");
  const [compCity, setCompCity] = useState("");
  const [compWebsite, setCompWebsite] = useState("");
  const [compSummary, setCompSummary] = useState("");
  const [compCategories, setCompCategories] = useState<string[]>(["spices"]);
  const [compMarkets, setCompMarkets] = useState<string[]>([]);
  const [marketPicker, setMarketPicker] = useState("AE");
  const [showContactPublicly, setShowContactPublicly] = useState(false);
  const [showPublicRfqs, setShowPublicRfqs] = useState(false);
  const [publicEmail, setPublicEmail] = useState("");
  const [publicPhone, setPublicPhone] = useState("");
  const [iecNumber, setIecNumber] = useState("");
  const [gstinNumber, setGstinNumber] = useState("");
  const [apedaNumber, setApedaNumber] = useState("");
  const [savingCompany, setSavingCompany] = useState(false);

  // Product Create / Edit state
  const [editingProductId, setEditingProductId] = useState<string | null>(null);
  const [prodTitle, setProdTitle] = useState("");
  const [prodCat, setProdCat] = useState("spices");
  const [prodHs, setProdHs] = useState("");
  const [prodGrade, setProdGrade] = useState("");
  const [prodOrigin, setProdOrigin] = useState("IN");
  const [prodOriginState, setProdOriginState] = useState("");
  const [prodDestMarkets, setProdDestMarkets] = useState("GLOBAL");
  const [prodMoq, setProdMoq] = useState("");
  const [prodUnit, setProdUnit] = useState("mt");
  const [prodPriceMin, setProdPriceMin] = useState("");
  const [prodPriceMax, setProdPriceMax] = useState("");
  const [prodAvailability, setProdAvailability] =
    useState<"in_stock" | "seasonal" | "made_to_order" | "out_of_stock">("in_stock");
  const [prodHarvest, setProdHarvest] = useState("");
  const [prodPackaging, setProdPackaging] = useState("");
  const [prodCerts, setProdCerts] = useState<string[]>([]);
  const [prodDesc, setProdDesc] = useState("");
  const [prodTrade, setProdTrade] = useState(EMPTY_TRADE_DETAILS);
  const [savingProduct, setSavingProduct] = useState(false);

  const loadWorkspace = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [leadsRes, mine] = await Promise.all([
        apiFetch<PaginatedResponse<SavedLeadOut> | SavedLeadOut[]>("/leads"),
        apiFetch<CompanyPrivateOut>("/companies/me"),
      ]);
      setLeads(Array.isArray(leadsRes) ? leadsRes : leadsRes.items || []);
      setMyCompany(mine);

      if (mine) {
        setLegalName(mine.legal_name || mine.display_name || "");
        setDisplayName(mine.display_name || "");
        setCompanyType(mine.company_type || "supplier");
        setCompCountry(mine.country || "IN");
        setCompState(mine.state_province || "");
        setCompCity(mine.city || "");
        setCompWebsite(mine.website || "");
        setCompSummary(mine.description || "");
        setCompCategories(mine.primary_categories?.length ? mine.primary_categories : []);
        setCompMarkets(mine.export_markets || []);
        setShowContactPublicly(Boolean(mine.show_contact_publicly));
        setShowPublicRfqs(Boolean(mine.show_public_rfqs));
        setPublicEmail(mine.public_contact_email || "");
        setPublicPhone(mine.public_contact_phone || "");
        setIecNumber(mine.iec_number || "");
        setGstinNumber(mine.gstin_number || "");
        setApedaNumber(mine.apeda_rcmc_number || "");

        const prodRes = await apiFetch<PaginatedResponse<ProductOut>>(
          `/products?company_id=${encodeURIComponent(mine.id)}&page=1&page_size=50`
        );
        setMyProducts(prodRes.items || []);
      } else {
        setMyProducts([]);
      }
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadWorkspace();
    });
    return () => {
      active = false;
    };
  }, [loadWorkspace]);

  useEffect(() => {
    if (!loading && window.location.hash === "#product-manager") {
      document.getElementById("product-manager")?.scrollIntoView();
    }
  }, [loading]);

  const handleRequestEmailVerify = async () => {
    setError(null);
    setNotice(null);
    setVerifyingEmail(true);
    try {
      const res = await apiFetch<{ message?: string }>("/auth/verify-email/request", {
        method: "POST",
        body: JSON.stringify({ email: user?.email }),
      });
      setEmailVerifySent(true);
      setNotice(res.message || "Verification email dispatched. Paste the token below to confirm.");
    } catch (err) {
      setError(err);
    } finally {
      setVerifyingEmail(false);
    }
  };

  const handleConfirmEmailVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!emailVerifyToken.trim()) return;
    setError(null);
    setNotice(null);
    setVerifyingEmail(true);
    try {
      await apiFetch("/auth/verify-email/confirm", {
        method: "POST",
        body: JSON.stringify({ token: emailVerifyToken.trim() }),
      });
      setEmailVerifyToken("");
      setEmailVerifySent(false);
      setNotice("Work email verified.");
      await hydrateMe();
    } catch (err) {
      setError(err);
    } finally {
      setVerifyingEmail(false);
    }
  };

  const toggleCompanyCategory = (slug: string) => {
    setCompCategories((prev) =>
      prev.includes(slug) ? prev.filter((item) => item !== slug) : [...prev, slug]
    );
  };

  const addExportMarket = () => {
    if (!marketPicker || compMarkets.includes(marketPicker)) return;
    setCompMarkets((prev) => [...prev, marketPicker]);
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!myCompany) {
      setError(new Error("Company record not found for this organization."));
      return;
    }
    setSavingCompany(true);
    setNotice(null);
    setError(null);
    try {
      await apiFetch(`/companies/${myCompany.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          legal_name: legalName.trim() || undefined,
          display_name: displayName.trim() || undefined,
          country: compCountry,
          state_province: compState.trim() || null,
          city: compCity.trim() || null,
          description: compSummary.trim() || null,
          website: compWebsite.trim() || null,
          primary_categories: compCategories,
          export_markets: compMarkets,
          show_contact_publicly: showContactPublicly,
          show_public_rfqs: showPublicRfqs,
          public_contact_email: publicEmail.trim() || null,
          public_contact_phone: publicPhone.trim() || null,
          iec_number: iecNumber.trim() || null,
          gstin_number: gstinNumber.trim() || null,
          apeda_rcmc_number: apedaNumber.trim() || null,
        }),
      });
      setNotice("Company profile saved.");
      await hydrateMe();
      void loadWorkspace();
    } catch (err) {
      setError(err);
    } finally {
      setSavingCompany(false);
    }
  };

  const resetProductForm = () => {
    setEditingProductId(null);
    setProdTitle("");
    setProdCat("spices");
    setProdHs("");
    setProdGrade("");
    setProdOrigin("IN");
    setProdOriginState("");
    setProdDestMarkets("GLOBAL");
    setProdMoq("");
    setProdUnit("mt");
    setProdPriceMin("");
    setProdPriceMax("");
    setProdAvailability("in_stock");
    setProdHarvest("");
    setProdPackaging("");
    setProdCerts([]);
    setProdDesc("");
    setProdTrade(EMPTY_TRADE_DETAILS);
  };

  const startEditProduct = (p: ProductOut) => {
    setEditingProductId(p.id);
    setProdTitle(p.title);
    setProdCat(p.category_slug);
    setProdHs(p.hs_code);
    setProdGrade(p.variety_grade || "");
    setProdOrigin(p.origin_country);
    setProdOriginState(p.origin_state || "");
    setProdDestMarkets((p.destination_markets || ["GLOBAL"]).join(", "));
    setProdMoq(String(p.moq));
    setProdUnit(p.unit);
    setProdPriceMin(p.price_min_usd != null ? String(p.price_min_usd) : "");
    setProdPriceMax(p.price_max_usd != null ? String(p.price_max_usd) : "");
    setProdAvailability(p.availability_status || "in_stock");
    setProdHarvest(p.harvest_season || "");
    setProdPackaging(p.packaging_details || "");
    setProdCerts(p.certifications || []);
    setProdDesc(p.description || "");
    setProdTrade({
      available_quantity: p.available_quantity == null ? "" : String(p.available_quantity),
      gst_rate_percent: p.gst_rate_percent == null ? "" : String(p.gst_rate_percent),
      incoterm: p.incoterm || "", incoterms_edition: p.incoterms_edition || "2020",
      named_place: p.named_place || "", lead_time_days: p.lead_time_days == null ? "" : String(p.lead_time_days),
      payment_terms: p.payment_terms || "",
    });
  };

  const toggleProdCert = (cert: string) => {
    setProdCerts((prev) =>
      prev.includes(cert) ? prev.filter((item) => item !== cert) : [...prev, cert]
    );
  };

  const handleSaveProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProduct(true);
    setNotice(null);
    setError(null);
    const destMarkets = prodDestMarkets
      .split(",")
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);

    const payload = {
      title: prodTitle.trim(),
      category_slug: prodCat,
      hs_code: prodHs.trim(),
      variety_grade: prodGrade.trim() || null,
      origin_country: prodOrigin,
      origin_state: prodOriginState.trim() || null,
      destination_markets: destMarkets.length > 0 ? destMarkets : ["GLOBAL"],
      moq: Number(prodMoq),
      unit: prodUnit,
      price_min_usd: prodPriceMin ? Number(prodPriceMin) : null,
      price_max_usd: prodPriceMax ? Number(prodPriceMax) : null,
      availability_status: prodAvailability,
      harvest_season: prodHarvest.trim() || null,
      packaging_details: prodPackaging.trim() || null,
      certifications: prodCerts,
      description: prodDesc.trim() || null,
      available_quantity: prodTrade.available_quantity === "" ? null : Number(prodTrade.available_quantity),
      gst_rate_percent: prodTrade.gst_rate_percent === "" ? null : Number(prodTrade.gst_rate_percent),
      incoterm: prodTrade.incoterm || null,
      incoterms_edition: prodTrade.incoterm ? prodTrade.incoterms_edition : null,
      named_place: prodTrade.named_place.trim() || null,
      lead_time_days: prodTrade.lead_time_days === "" ? null : Number(prodTrade.lead_time_days),
      payment_terms: prodTrade.payment_terms.trim() || null,
    };

    try {
      if (editingProductId) {
        await apiFetch(`/products/${editingProductId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setNotice("Agricultural listing updated.");
      } else {
        await apiFetch("/products", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setNotice("Agricultural listing created.");
      }
      resetProductForm();
      void loadWorkspace();
    } catch (err) {
      setError(err);
    } finally {
      setSavingProduct(false);
    }
  };

  const handleDeleteProduct = async (productId: string, title: string) => {
    if (!window.confirm(`Delete listing "${title}"?`)) return;
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/products/${productId}`, { method: "DELETE" });
      if (editingProductId === productId) resetProductForm();
      setNotice(`Deleted "${title}".`);
      void loadWorkspace();
    } catch (err) {
      setError(err);
    }
  };

  const handleDeleteLead = async (leadId: string) => {
    try {
      await apiFetch(`/leads/${leadId}`, { method: "DELETE" });
      setLeads((prev) => prev.filter((l) => l.id !== leadId));
    } catch (err) {
      setError(err);
    }
  };

  if (authLoading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-start">
        <div className="panel p-8">
          <h1 className="text-2xl font-bold text-ink">Organization Dashboard</h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to manage your agricultural company profile, listings, saved leads, compliance verification, and quotas.
          </p>
          <div className="mt-5 flex flex-wrap justify-start gap-3">
            <Link href="/auth/login" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
              Sign In
            </Link>
            <Link href="/auth/register" className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
              Join Free
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const checklist = [
    {
      label: "Verify work email address",
      done: Boolean(user?.is_verified_email),
      hint: user?.is_verified_email ? "Verified" : "Pending",
    },
    {
      label: "Complete company profile, categories & export markets",
      done: Boolean(myCompany?.description && (myCompany.primary_categories?.length ?? 0) > 0),
      hint: myCompany?.primary_categories?.length ? "Completed" : "Add details below",
    },
    {
      label: "Submit IEC, GSTIN, or APEDA e-RCMC compliance record",
      done: myCompany?.verification_status === "verified" || myCompany?.verification_status === "pending",
      hint: myCompany?.verification_status || "unverified",
      href: "/verification",
    },
    {
      label: canSupply
        ? "Publish your first bulk agricultural product"
        : "Post your first agricultural RFQ",
      done: canSupply ? myProducts.length > 0 : (quota?.daily_rfqs_used ?? 0) > 0,
      hint: canSupply ? `${myProducts.length} listed` : "Create RFQ",
      href: canSupply ? "#product-manager" : "/rfqs?compose=1",
    },
  ];

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-ink">
              {myCompany?.display_name || org?.name || "Workspace"}
            </h1>
            <StatusPill
              label={org?.org_type === "both" ? "buyer & supplier" : role}
              tone="emerald"
            />
            {myCompany && (
              <VerificationBadge status={myCompany.verification_status} scope="Company" />
            )}
            <DemoBadge isDemo={org?.is_demo} />
          </div>
          <p className="mt-1 text-xs text-muted">
            Signed in as {user?.full_name} ({user?.email}) · Country:{" "}
            {getCountryName(myCompany?.country || org?.country)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {myCompany && (
            <Link
              href={`/companies/${myCompany.id}`}
              className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 px-3 py-1.5 text-xs"
            >
              <ExternalLink className="h-3.5 w-3.5" /> Public Storefront
            </Link>
          )}
          <button
            type="button"
            onClick={() => void refreshSession()}
            className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs"
          >
            Renew Token
          </button>
          <Link
            href="/verification"
            className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-brand" /> Verification
          </Link>
          <Link
            href="/trade-intelligence"
            className="btn-primary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <TrendingUp className="h-3.5 w-3.5" /> Trade Intelligence
          </Link>
        </div>
      </div>

      <TradeActivityPanel />
      {/* Moderation & Email Verification Banners */}
      {myCompany && myCompany.moderation_status !== "approved" && (
        <div
          role="status"
          className="mt-4 flex items-start gap-2.5 rounded-xl border border-warning-line bg-warning-surface p-4 text-xs text-warning"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
          <div>
            <p className="font-semibold text-warning">
              Organization moderation status: {myCompany.moderation_status.toUpperCase()}
            </p>
            <p className="mt-0.5 leading-relaxed text-warning/90">
              {myCompany.moderation_status === "pending"
                ? "New organizations start in pending moderation. Your public storefront and newly published listings remain private until an administrator approves your profile."
                : "Your profile is currently restricted from public directories. Contact platform governance or update your compliance details."}
            </p>
          </div>
        </div>
      )}

      {!user?.is_verified_email && (
        <div className="panel mt-4 p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <MailCheck className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
              <div>
                <p className="font-semibold text-ink">Verify your work email ({user?.email})</p>
                <p className="mt-0.5 text-muted">
                  Request a verification token and confirm it below to mark your account email verified.
                </p>
              </div>
            </div>
            <button
              type="button"
              disabled={verifyingEmail}
              onClick={() => void handleRequestEmailVerify()}
              className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs"
            >
              {verifyingEmail ? "Sending…" : "Send Verification Email"}
            </button>
          </div>
          {emailVerifySent && (
            <form onSubmit={handleConfirmEmailVerify} className="mt-3 flex flex-wrap gap-2">
              <input
                type="text"
                required
                value={emailVerifyToken}
                onChange={(e) => setEmailVerifyToken(e.target.value)}
                placeholder="Paste verification token..."
                className="input-dark flex-1 font-mono text-xs"
              />
              <button
                type="submit"
                disabled={verifyingEmail}
                className="btn-primary min-h-[44px] sm:min-h-[34px] px-4 py-1.5 text-xs"
              >
                Confirm Email
              </button>
            </form>
          )}
        </div>
      )}

      {notice && (
        <div className="mt-4 rounded-lg border border-leaf-line bg-leaf px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} />
        </div>
      ) : null}

      {/* Guided Onboarding Checklist */}
      {(onboardingFlag || checklist.some((item) => !item.done)) && (
        <section className="panel mt-5 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                Onboarding Checklist
              </h2>
              <p className="text-xs text-muted">
                Complete these steps to maximize buyer/supplier trust and visibility.
              </p>
            </div>
            <span className="rounded border border-leaf-line bg-leaf px-2.5 py-1 font-mono text-xs font-semibold text-brand">
              {checklist.filter((c) => c.done).length}/{checklist.length} completed
            </span>
          </div>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {checklist.map((item) => (
              <div
                key={item.label}
                className={`rounded-lg border p-3 text-xs ${
                  item.done
                    ? "border-leaf-line bg-leaf"
                    : "border-line bg-canvas"
                }`}
              >
                <div className="flex items-start gap-2">
                  <CheckCircle2
                    className={`mt-0.5 h-4 w-4 shrink-0 ${
                      item.done ? "text-brand" : "text-muted"
                    }`}
                    aria-hidden="true"
                  />
                  <div>
                    <p className="font-medium text-ink">{item.label}</p>
                    <p className="mt-0.5 text-[11px] text-muted">
                      {item.href && !item.done ? (
                        <Link href={item.href} className="font-semibold text-brand hover:underline">
                          {item.hint} →
                        </Link>
                      ) : (
                        item.hint
                      )}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {quota && (
        <section aria-label="Organization usage quotas" className="mt-6 grid divide-y divide-line border-y border-line py-2 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <div className="py-3 text-xs sm:pe-6">
            <p className="text-muted">Daily AI / Research Jobs</p>
            <p className="mt-1 text-lg font-bold text-ink">
              {quota.daily_ai_jobs_used} / {quota.daily_ai_jobs_limit}
            </p>
          </div>
          <div className="py-3 text-xs sm:px-6">
            <p className="text-muted">Evidence Storage Used</p>
            <p className="mt-1 text-lg font-bold text-ink">
              {(quota.storage_bytes_used / (1024 * 1024)).toFixed(2)} MB /{" "}
              {(quota.storage_bytes_limit / (1024 * 1024)).toFixed(0)} MB
            </p>
          </div>
          <div className="py-3 text-xs sm:ps-6">
            <p className="text-muted">Daily RFQ Usage / Cap</p>
            <p className="mt-1 text-lg font-bold text-brand">
              {quota.daily_rfqs_used ?? 0} / {quota.daily_rfqs_limit}
            </p>
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[1.35fr_1fr]">
        {/* Full Company Profile Editor */}
        <form onSubmit={handleSaveCompany} className="panel space-y-4 p-5">
          {!canEditCompany && <p role="status">Only the organization owner or administrator can edit this profile.</p>}
          <fieldset disabled={!canEditCompany} className="space-y-4">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
              <Building2 className="h-4 w-4 text-brand" /> Organization &amp; Storefront Profile
            </h2>
            <p className="mt-0.5 text-xs text-muted">
              Manage your public storefront fields, export markets, opt-in public contact details, and trade registry identifiers.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="comp-legal" className="mb-1 block text-xs text-muted">
                Legal Entity Name
              </label>
              <input
                id="comp-legal"
                type="text"
                required
                value={legalName}
                onChange={(e) => setLegalName(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="comp-display" className="mb-1 block text-xs text-muted">
                Public Display Name
              </label>
              <input
                id="comp-display"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="comp-type" className="mb-1 block text-xs text-muted">
                Company Role
              </label>
              <select
                id="comp-type"
                value={companyType}
                disabled
                className="input-dark"
              >
                <option value="supplier">Supplier / Exporter</option>
                <option value="buyer">Buyer / Importer</option>
                <option value="both">Both Buyer &amp; Supplier</option>
              </select>
            </div>
            <div>
              <label htmlFor="comp-country" className="mb-1 block text-xs text-muted">
                Country
              </label>
              <select
                id="comp-country"
                value={compCountry}
                onChange={(e) => setCompCountry(e.target.value)}
                className="input-dark"
              >
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="comp-city" className="mb-1 block text-xs text-muted">
                City
              </label>
              <input
                id="comp-city"
                type="text"
                placeholder="Unjha / Nashik"
                value={compCity}
                onChange={(e) => setCompCity(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="comp-state" className="mb-1 block text-xs text-muted">
                State / Province
              </label>
              <input
                id="comp-state"
                type="text"
                placeholder="Gujarat"
                value={compState}
                onChange={(e) => setCompState(e.target.value)}
                className="input-dark"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="comp-website" className="mb-1 block text-xs text-muted">
                Website URL
              </label>
              <input
                id="comp-website"
                type="url"
                placeholder="https://example.com"
                value={compWebsite}
                onChange={(e) => setCompWebsite(e.target.value)}
                className="input-dark"
              />
            </div>
          </div>

          <div>
            <p className="mb-1.5 text-xs font-medium text-muted">
              Primary Agricultural Categories (multi-select)
            </p>
            <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-line bg-canvas p-2.5 text-xs">
              {AG_CATEGORIES.map((c) => (
                <label key={c.slug} className="flex cursor-pointer items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={compCategories.includes(c.slug)}
                    onChange={() => toggleCompanyCategory(c.slug)}
                    className="accent-brand"
                  />
                  <span className="truncate">{c.name}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <p className="mb-1.5 text-xs font-medium text-muted">
              Export / Import Markets
            </p>
            <div className="flex gap-2">
              <select
                aria-label="Select export market country"
                value={marketPicker}
                onChange={(e) => setMarketPicker(e.target.value)}
                className="input-dark flex-1"
              >
                <option value="GLOBAL">GLOBAL</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={addExportMarket}
                className="btn-secondary min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs"
              >
                Add Market
              </button>
            </div>
            {compMarkets.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {compMarkets.map((m) => (
                  <span
                    key={m}
                    className="inline-flex items-center gap-1 rounded border border-leaf-line bg-leaf px-2 py-0.5 text-xs text-brand"
                  >
                    {getCountryName(m)}
                    <button
                      type="button"
                      aria-label={`Remove ${m}`}
                      onClick={() => setCompMarkets((prev) => prev.filter((x) => x !== m))}
                      className="ml-0.5 font-bold hover:text-danger"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>

          <div>
            <label htmlFor="comp-desc" className="mb-1 block text-xs text-muted">
              Company Summary &amp; Export Capabilities
            </label>
            <textarea
              id="comp-desc"
              rows={3}
              required
              placeholder="Company export/import focus, certifications, and bulk capacity..."
              value={compSummary}
              onChange={(e) => setCompSummary(e.target.value)}
              className="input-dark"
            />
          </div>

          <div className="space-y-3 rounded-lg border border-line bg-canvas p-3">
            {companyType !== "supplier" && (
              <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink">
                <input type="checkbox" checked={showPublicRfqs} onChange={(e) => setShowPublicRfqs(e.target.checked)} className="accent-brand" />
                Associate public RFQs with this company profile
              </label>
            )}
            <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink">
              <input
                type="checkbox"
                checked={showContactPublicly}
                onChange={(e) => setShowContactPublicly(e.target.checked)}
                className="accent-brand"
              />
              Show public contact email &amp; phone on storefront
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                type="email"
                aria-label="Public contact email"
                placeholder="Public contact email"
                value={publicEmail}
                onChange={(e) => setPublicEmail(e.target.value)}
                className="input-dark"
              />
              <input
                type="text"
                aria-label="Public contact phone"
                placeholder="Public contact phone"
                value={publicPhone}
                onChange={(e) => setPublicPhone(e.target.value)}
                className="input-dark"
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="comp-iec" className="mb-1 block text-xs text-muted">
                IEC Number
              </label>
              <input
                id="comp-iec"
                type="text"
                placeholder="Optional"
                value={iecNumber}
                onChange={(e) => setIecNumber(e.target.value)}
                className="input-dark font-mono text-xs"
              />
            </div>
            <div>
              <label htmlFor="comp-gstin" className="mb-1 block text-xs text-muted">
                GSTIN Number
              </label>
              <input
                id="comp-gstin"
                type="text"
                placeholder="Optional"
                value={gstinNumber}
                onChange={(e) => setGstinNumber(e.target.value)}
                className="input-dark font-mono text-xs"
              />
            </div>
            <div>
              <label htmlFor="comp-apeda" className="mb-1 block text-xs text-muted">
                APEDA e-RCMC
              </label>
              <input
                id="comp-apeda"
                type="text"
                placeholder="Optional"
                value={apedaNumber}
                onChange={(e) => setApedaNumber(e.target.value)}
                className="input-dark font-mono text-xs"
              />
            </div>
          </div>

          <button type="submit" disabled={savingCompany} className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs">
            {savingCompany ? "Saving Profile…" : "Save Company Profile"}
          </button>
          </fieldset>
        </form>

        {/* Saved Leads with clickable target links */}
        <section className="panel h-fit p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
              <Bookmark className="h-4 w-4 text-warning" /> Saved Leads ({leads.length})
            </h2>
            <Link href="/shortlist" className="text-xs font-semibold text-brand hover:underline">
              Manage Shortlist →
            </Link>
          </div>
          <p className="mt-1 text-xs text-muted">
            Private organization-scoped shortlist of buyers, suppliers, products, and RFQs.
          </p>
          <div className="mt-4 space-y-2.5">
            {loading ? (
              <LoadingSkeleton rows={2} />
            ) : leads.length === 0 ? (
              <EmptyState
                title="No saved leads yet"
                description="Use the Save button on any product, supplier, buyer, or RFQ to build your private shortlist."
              />
            ) : (
              leads.map((lead) => {
                const targetHref = resolveLeadHref(lead);
                return (
                  <div
                    key={lead.id}
                    className="flex items-start justify-between gap-2 rounded-lg border border-line bg-canvas p-3 text-xs"
                  >
                    <div className="min-w-0">
                      <Link
                        href={targetHref}
                        className="font-semibold text-brand hover:underline"
                      >
                        {lead.target_title || lead.notes || `View ${lead.target_type}`}
                      </Link>
                      <p className="mt-0.5 text-[11px] text-muted">
                        Type: {lead.target_type}
                        {lead.status ? ` · ${lead.status}` : ""}
                        {lead.tags && lead.tags.length > 0 ? ` · ${lead.tags.join(", ")}` : ""}
                      </p>
                    </div>
                    <button
                      type="button"
                      aria-label="Remove saved lead"
                      onClick={() => void handleDeleteLead(lead.id)}
                      className="min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] rounded p-2 text-muted hover:bg-danger-surface hover:text-danger"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </section>
      </div>

      {/* Product Publishing, Editing & Deletion */}
      {canSupply && (
        <section id="product-manager" className="panel mt-6 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
                <PackagePlus className="h-4 w-4 text-brand" />
                {editingProductId ? "Edit Agricultural Listing" : "Publish Bulk Agricultural Product"}
              </h2>
              <p className="mt-0.5 text-xs text-muted">
                Enter exact agricultural category, HS code, commercial specs, certifications, and indicative pricing.
              </p>
            </div>
            {editingProductId && (
              <button
                type="button"
                onClick={resetProductForm}
                className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs"
              >
                Cancel Edit
              </button>
            )}
          </div>

          <details className="mt-3 rounded-lg border border-line bg-canvas px-4 py-2.5 text-xs text-muted">
            <summary className="cursor-pointer font-medium text-brand">
              What publishing a listing means
            </summary>
            <p className="mt-2 leading-relaxed">
              A listing contains supplier-declared stock, price, quantity, certifications, and shipping ability. Verify
              these claims separately through evidence, a quote, and an agreed order.
            </p>
          </details>

          <form onSubmit={handleSaveProduct} className="mt-4 space-y-3">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="sm:col-span-2">
                <label htmlFor="prod-title" className="mb-1 block text-xs text-muted">
                  Product Title
                </label>
                <input
                  id="prod-title"
                  type="text"
                  required
                  minLength={3}
                  placeholder="Salem Turmeric Fingers"
                  value={prodTitle}
                  onChange={(e) => setProdTitle(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="prod-cat" className="mb-1 block text-xs text-muted">
                  Category
                </label>
                <select
                  id="prod-cat"
                  aria-label="Category"
                  required
                  value={prodCat}
                  onChange={(e) => setProdCat(e.target.value)}
                  className="input-dark"
                >
                  {AG_CATEGORIES.map((c) => (
                    <option key={c.slug} value={c.slug}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="prod-hs" className="mb-1 block text-xs text-muted">
                  HS Code (4–10 digits)
                </label>
                <HsSuggestInput
                  id="prod-hs"
                  required
                  value={prodHs}
                  onChange={setProdHs}
                  onSelectSuggestion={(s) => {
                    if (s.mappedCategory) setProdCat(s.mappedCategory);
                  }}
                  placeholder="091030 or 'turmeric'"
                />
              </div>

              <div>
                <label htmlFor="prod-grade" className="mb-1 block text-xs text-muted">
                  Variety / Grade
                </label>
                <input
                  id="prod-grade"
                  type="text"
                  placeholder="e.g. Curcumin 3.5%+ / 1121 Sella"
                  value={prodGrade}
                  onChange={(e) => setProdGrade(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="prod-origin" className="mb-1 block text-xs text-muted">
                  Origin Country
                </label>
                <select
                  id="prod-origin"
                  aria-label="Origin country"
                  value={prodOrigin}
                  onChange={(e) => setProdOrigin(e.target.value)}
                  className="input-dark"
                >
                  {COMMON_COUNTRIES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.code} · {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="prod-origin-state" className="mb-1 block text-xs text-muted">
                  Origin State / Region
                </label>
                <input
                  id="prod-origin-state"
                  type="text"
                  placeholder="Tamil Nadu"
                  value={prodOriginState}
                  onChange={(e) => setProdOriginState(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="prod-dest" className="mb-1 block text-xs text-muted">
                  Destination Markets (comma ISO)
                </label>
                <input
                  id="prod-dest"
                  type="text"
                  placeholder="GLOBAL, AE, SA, US"
                  value={prodDestMarkets}
                  onChange={(e) => setProdDestMarkets(e.target.value)}
                  className="input-dark"
                />
              </div>

              <div>
                <label htmlFor="prod-moq" className="mb-1 block text-xs text-muted">
                  MOQ
                </label>
                <input
                  id="prod-moq"
                  type="number"
                  required
                  min="1"
                  value={prodMoq}
                  onChange={(e) => setProdMoq(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="prod-unit" className="mb-1 block text-xs text-muted">
                  Unit
                </label>
                <select
                  id="prod-unit"
                  aria-label="Unit"
                  value={prodUnit}
                  onChange={(e) => setProdUnit(e.target.value)}
                  className="input-dark"
                >
                  {COMMON_UNITS.map((u) => (
                    <option key={u} value={u}>
                      {u}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="prod-pmin" className="mb-1 block text-xs text-muted">
                  Min Price (USD / unit)
                </label>
                <input
                  id="prod-pmin"
                  type="number"
                  step="0.01"
                  min="0"
                  value={prodPriceMin}
                  onChange={(e) => setProdPriceMin(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div>
                <label htmlFor="prod-pmax" className="mb-1 block text-xs text-muted">
                  Max Price (USD / unit)
                </label>
                <input
                  id="prod-pmax"
                  type="number"
                  step="0.01"
                  min="0"
                  value={prodPriceMax}
                  onChange={(e) => setProdPriceMax(e.target.value)}
                  className="input-dark"
                />
              </div>

              <div>
                <label htmlFor="prod-avail" className="mb-1 block text-xs text-muted">
                  Availability
                </label>
                <select
                  id="prod-avail"
                  value={prodAvailability}
                  onChange={(e) =>
                    setProdAvailability(
                      e.target.value as "in_stock" | "seasonal" | "made_to_order" | "out_of_stock"
                    )
                  }
                  className="input-dark"
                >
                  <option value="in_stock">In Stock</option>
                  <option value="seasonal">Seasonal</option>
                  <option value="made_to_order">Made to Order</option>
                  <option value="out_of_stock">Out of Stock</option>
                </select>
              </div>
              <div>
                <label htmlFor="prod-harvest" className="mb-1 block text-xs text-muted">
                  Harvest Season
                </label>
                <input
                  id="prod-harvest"
                  type="text"
                  placeholder="Jan–Mar / Year-round"
                  value={prodHarvest}
                  onChange={(e) => setProdHarvest(e.target.value)}
                  className="input-dark"
                />
              </div>
              <div className="sm:col-span-2">
                <label htmlFor="prod-pack" className="mb-1 block text-xs text-muted">
                  Packaging Details
                </label>
                <input
                  id="prod-pack"
                  type="text"
                  placeholder="25kg / 50kg PP or Jute bags, vacuum export packs"
                  value={prodPackaging}
                  onChange={(e) => setProdPackaging(e.target.value)}
                  className="input-dark"
                />
              </div>
            </div>

            <fieldset className="rounded-xl border border-line bg-canvas p-4">
              <legend className="px-1 text-sm font-semibold text-ink">Stock, GST &amp; trade details</legend>
              <p className="mb-3 text-xs text-muted">Optional seller-declared details. Stock uses the listing unit above. Enter the applicable tax rate only if known.</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {([
                  ["available_quantity", "Available quantity", "number", "0.001", "0", undefined],
                  ["gst_rate_percent", "GST rate (%)", "number", "0.01", "0", "100"],
                  ["lead_time_days", "Lead time (days)", "number", "1", "0", "3650"],
                  ["named_place", "Named place / port", "text", undefined, undefined, undefined],
                  ["payment_terms", "Payment terms", "text", undefined, undefined, undefined],
                ] as const).map(([field, label, type, step, min, max]) => (
                  <label key={field} className="block text-xs text-muted">
                    {label}
                    <input className="input-dark mt-1" type={type} step={step} min={min} max={max}
                      maxLength={field === "named_place" ? 160 : field === "payment_terms" ? 255 : undefined}
                      value={prodTrade[field]}
                      onChange={e => setProdTrade(prev => ({ ...prev, [field]: e.target.value }))} />
                  </label>
                ))}
                <label className="block text-xs text-muted">Incoterm
                  <select className="input-dark mt-1" value={prodTrade.incoterm}
                    onChange={e => setProdTrade(prev => ({ ...prev, incoterm: e.target.value }))}>
                    <option value="">Not specified</option>
                    {INCOTERMS.map(term => <option key={term} value={term}>{term}</option>)}
                  </select>
                </label>
                {prodTrade.incoterm && <label className="block text-xs text-muted">Incoterms edition
                  <select className="input-dark mt-1" value={prodTrade.incoterms_edition}
                    onChange={e => setProdTrade(prev => ({ ...prev, incoterms_edition: e.target.value }))}>
                    <option value="2020">2020</option><option value="2010">2010</option>
                  </select>
                </label>}
              </div>
              <p className="mt-3 text-xs text-muted">Company GSTIN belongs in your company profile. GST rate is separate and may depend on the transaction.</p>
            </fieldset>

            <div>
              <p className="mb-1.5 text-xs font-medium text-muted">Certifications</p>
              <div className="flex flex-wrap gap-2">
                {AGRI_CERTIFICATIONS.map((cert) => (
                  <label
                    key={cert}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-line bg-canvas px-2.5 py-1 text-xs text-ink"
                  >
                    <input
                      type="checkbox"
                      checked={prodCerts.includes(cert)}
                      onChange={() => toggleProdCert(cert)}
                      className="accent-brand"
                    />
                    {cert}
                  </label>
                ))}
              </div>
            </div>

            <div>
              <label htmlFor="prod-desc" className="mb-1 block text-xs text-muted">
                Specifications &amp; Description
              </label>
              <textarea
                id="prod-desc"
                rows={2}
                placeholder="Specifications, moisture %, admixture, crop year, export grade..."
                value={prodDesc}
                onChange={(e) => setProdDesc(e.target.value)}
                className="input-dark"
              />
            </div>

            <div className="flex gap-2">
              <button type="submit" disabled={savingProduct} className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs">
                {savingProduct
                  ? "Saving…"
                  : editingProductId
                    ? "Save Product Changes"
                    : "Publish Listing"}
              </button>
              {editingProductId && (
                <button
                  type="button"
                  onClick={resetProductForm}
                  className="btn-secondary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-xs"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          {myProducts.length > 0 && (
            <div className="mt-6 border-t border-line pt-5">
              <h3 className="mb-3 text-sm font-semibold text-ink">
                Your Listings ({myProducts.length})
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {myProducts.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-col justify-between rounded-lg border border-line bg-canvas p-3.5 text-xs"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <Link
                          href={`/products/${p.id}`}
                          className="font-semibold text-ink hover:text-brand hover:underline"
                        >
                          {p.title}
                        </Link>
                        <ApprovalBadge status={p.moderation_status} />
                      </div>
                      <p className="mt-1 font-mono text-muted">
                        HS {p.hs_code} · {p.moq} {p.unit}
                      </p>
                      {p.price_min_usd != null && (
                        <p className="mt-0.5 text-warning">
                          ${p.price_min_usd}
                          {p.price_max_usd ? `–$${p.price_max_usd}` : ""} / {p.unit}
                        </p>
                      )}
                    </div>
                    <div className="mt-3 flex items-center justify-end gap-2 border-t border-line pt-2">
                      <button
                        type="button"
                        onClick={() => startEditProduct(p)}
                        className="btn-secondary inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 px-2.5 py-1 text-[11px]"
                      >
                        <Edit3 className="h-3 w-3" aria-hidden="true" />
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteProduct(p.id, p.title)}
                        className="inline-flex min-h-[44px] sm:min-h-[32px] items-center gap-1 rounded border border-danger-line bg-danger-surface px-2.5 py-1 text-[11px] font-medium text-danger hover:opacity-90"
                      >
                        <Trash2 className="h-3 w-3" aria-hidden="true" />
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Free Core Marketplace & Optional Enterprise Services */}
      <section className="panel mt-6 p-5 text-xs">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <h2 className="text-sm font-semibold text-ink">
              Free Core Agricultural Marketplace &amp; Optional Enterprise Services
            </h2>
            <p className="mt-1 leading-relaxed text-muted">
              Supplier discovery, buyer leads, product search &amp; CSV exports, bulk RFQs, quotes, shortlists, and private
              inquiries are <strong className="text-brand">100% free</strong> with zero compulsory paid membership.
              Optional enterprise services (dedicated IEC/APEDA compliance onboarding, custom ERP/API sync, and private
              deployment support) are strictly optional and never gate core sourcing workflows.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/verification" className="btn-secondary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs">
              Compliance Vault
            </Link>
            <Link href="/ask" className="btn-primary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs">
              Open ASK Copilot
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-7xl px-4 py-8">
          <LoadingSkeleton rows={3} />
        </div>
      }
    >
      <DashboardContent />
    </Suspense>
  );
}
