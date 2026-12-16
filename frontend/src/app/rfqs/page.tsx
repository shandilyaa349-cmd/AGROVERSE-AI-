"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ClipboardList, Plus } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AG_CATEGORIES, COMMON_COUNTRIES, COMMON_UNITS } from "@/lib/constants";
import { trackEvent } from "@/lib/analytics";
import type { PaginatedResponse, RFQOut } from "@/lib/types";
import { DemoBadge, StatusPill } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";

export default function RfqsPage() {
  const { isAuthenticated, role } = useAuth();
  const [rfqs, setRfqs] = useState<RFQOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [categorySlug, setCategorySlug] = useState("");
  const [hsCode, setHsCode] = useState("");
  const [originPreferred, setOriginPreferred] = useState("");
  const [destinationCountry, setDestinationCountry] = useState("");
  const [quantity, setQuantity] = useState("");
  const [unit, setUnit] = useState("");
  const [targetPrice, setTargetPrice] = useState("");
  const [incoterm, setIncoterm] = useState("");
  const [deliveryTimeline, setDeliveryTimeline] = useState("");
  const [description, setDescription] = useState("");
  const [audience, setAudience] = useState<"" | "private" | "suppliers">("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [createError, setCreateError] = useState<unknown>(null);

  const loadRfqs = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const qs = buildQueryString({
        category: categoryFilter || undefined,
        status: statusFilter || undefined,
      });
      const res = await apiFetch<PaginatedResponse<RFQOut> | RFQOut[]>(`/rfqs${qs}`);
      setRfqs(Array.isArray(res) ? res : res.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, categoryFilter, statusFilter]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadRfqs();
    });
    return () => {
      active = false;
    };
  }, [loadRfqs]);

  const handleCreateRfq = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!audience || submitting) return;
    setSubmitting(true);
    setCreateError(null);
    try {
      await apiFetch("/rfqs", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          category_slug: categorySlug,
          hs_code: hsCode.trim() || null,
          origin_country_preference: originPreferred || null,
          destination_country: destinationCountry,
          quantity: Number(quantity),
          unit,
          target_price_usd: targetPrice ? Number(targetPrice) : null,
          incoterm,
          delivery_timeline: deliveryTimeline.trim() || null,
          description: description.trim() || null,
          is_public_to_suppliers: audience === "suppliers",
          turnstile_token: turnstileToken.trim() || undefined,
        }),
      });
      void trackEvent({
        event_name: "rfq_created",
        category_slug: categorySlug,
        country_code: destinationCountry,
        metadata: { unit },
      });
      setTitle("");
      setCategorySlug("");
      setHsCode("");
      setOriginPreferred("");
      setDestinationCountry("");
      setQuantity("");
      setUnit("");
      setTargetPrice("");
      setIncoterm("");
      setDeliveryTimeline("");
      setDescription("");
      setAudience("");
      setShowForm(false);
      setLoading(true);
      void loadRfqs();
    } catch (err) {
      setCreateError(err);
    } finally {
      setSubmitting(false);
      setTurnstileToken("");
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <div className="panel p-8 text-center">
          <ClipboardList className="mx-auto h-10 w-10 text-[#00d084]" />
          <h1 className="mt-3 text-2xl font-bold text-white">RFQ & Quotation Workspace</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in as a buyer to post bulk agricultural RFQs and review supplier quotes, or sign in as a verified supplier to submit competitive quotations.
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <Link href="/auth/login" className="btn-primary px-4 py-2 text-xs">
              Sign In
            </Link>
            <Link href="/auth/register" className="btn-secondary px-4 py-2 text-xs">
              Register Free
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            RFQ & Sourcing Workspace
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Strictly agricultural bulk RFQs. Suppliers see open RFQs to quote; buyers see their own RFQs, AI matches, and incoming quotes.
          </p>
        </div>
        {(role === "buyer" || role === "admin") && (
          <button
            type="button"
            onClick={() => setShowForm((v) => !v)}
            className="btn-primary inline-flex items-center gap-1.5 px-4 py-2 text-xs"
          >
            <Plus className="h-4 w-4" /> New Agricultural RFQ
          </button>
        )}
      </div>

      <div className="mt-4">
        <TrustBoundaryNotice title="An RFQ is buyer demand, not an order">
          An RFQ records a buyer request. A supplier quote is still a proposal; only an accepted quote creates an
          agreed order record. Neither proves that a buyer or supplier can complete the trade.
        </TrustBoundaryNotice>
      </div>

      {showForm && (
        <form onSubmit={handleCreateRfq} className="panel mt-6 space-y-4 p-5">
          <h2 className="text-base font-semibold text-white">Create Bulk Agricultural RFQ</h2>
          {createError ? <ErrorBanner error={createError} /> : null}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div className="sm:col-span-2">
              <label htmlFor="rfq-title" className="mb-1 block text-xs text-slate-300">
                RFQ Title
              </label>
              <input
                id="rfq-title"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Example: Whole turmeric in 25 kg bags"
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="rfq-cat" className="mb-1 block text-xs text-slate-300">
                Category
              </label>
              <select
                id="rfq-cat"
                required
                value={categorySlug}
                onChange={(e) => setCategorySlug(e.target.value)}
                className="input-dark"
              >
                <option value="" disabled>Select a category</option>
                {AG_CATEGORIES.map((c) => (
                  <option key={c.slug} value={c.slug}>{c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="rfq-hs" className="mb-1 block text-xs text-slate-300">
                HS Code (must match category)
              </label>
              <input
                id="rfq-hs"
                required
                value={hsCode}
                onChange={(e) => setHsCode(e.target.value)}
                placeholder="Example: 091030 for turmeric"
                className="input-dark font-mono"
              />
            </div>
            <div>
              <label htmlFor="rfq-qty" className="mb-1 block text-xs text-slate-300">
                Quantity
              </label>
              <input
                id="rfq-qty"
                type="number"
                required
                min="1"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="rfq-unit" className="mb-1 block text-xs text-slate-300">
                Unit
              </label>
              <select
                id="rfq-unit"
                required
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                className="input-dark"
              >
                <option value="" disabled>Select a unit</option>
                {COMMON_UNITS.map((u) => (
                  <option key={u} value={u}>{u}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="rfq-origin" className="mb-1 block text-xs text-slate-300">
                Preferred Origin
              </label>
              <select
                id="rfq-origin"
                value={originPreferred}
                onChange={(e) => setOriginPreferred(e.target.value)}
                className="input-dark"
              >
                <option value="">Any</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="rfq-dest" className="mb-1 block text-xs text-slate-300">
                Destination Country
              </label>
              <select
                id="rfq-dest"
                required
                value={destinationCountry}
                onChange={(e) => setDestinationCountry(e.target.value)}
                className="input-dark"
              >
                <option value="" disabled>Select a destination</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>{c.code} · {c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="rfq-price" className="mb-1 block text-xs text-slate-300">
                Target Price (USD / unit, optional)
              </label>
              <input
                id="rfq-price"
                type="number"
                step="0.01"
                value={targetPrice}
                onChange={(e) => setTargetPrice(e.target.value)}
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="rfq-incoterm" className="mb-1 block text-xs text-slate-300">
                Incoterm
              </label>
              <select
                id="rfq-incoterm"
                required
                value={incoterm}
                onChange={(e) => setIncoterm(e.target.value)}
                className="input-dark"
              >
                <option value="" disabled>Select an Incoterm</option>
                <option value="FOB">FOB</option>
                <option value="CIF">CIF</option>
                <option value="EXW">EXW</option>
                <option value="FCA">FCA</option>
              </select>
            </div>
            <div>
              <label htmlFor="rfq-window" className="mb-1 block text-xs text-slate-300">
                Delivery Timeline (optional)
              </label>
              <input
                id="rfq-window"
                value={deliveryTimeline}
                placeholder="Example: Within 30 days after order confirmation"
                onChange={(e) => setDeliveryTimeline(e.target.value)}
                className="input-dark"
              />
            </div>
          </div>

          <div>
            <label htmlFor="rfq-specs" className="mb-1 block text-xs text-slate-300">
              Crop Year, Moisture %, Broken %, Packaging & Phytosanitary Specs
            </label>
            <textarea
              id="rfq-specs"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Example: 25 kg sealed bags; specify grade and required certificates"
              className="input-dark"
            />
          </div>

          <div>
            <label htmlFor="rfq-audience" className="mb-1 block text-xs text-slate-300">
              Who can see this request?
            </label>
            <select
              id="rfq-audience"
              required
              value={audience}
              onChange={(e) => setAudience(e.target.value === "suppliers" ? "suppliers" : e.target.value === "private" ? "private" : "")}
              aria-describedby="rfq-audience-help"
              className="input-dark"
            >
              <option value="" disabled>Choose who can see it</option>
              <option value="private">Keep private to my buyer organization</option>
              <option value="suppliers">Share with signed-in suppliers</option>
            </select>
            <p id="rfq-audience-help" className="mt-1 text-xs text-slate-400">
              Private requests aren’t listed to suppliers. Shared requests can receive supplier quotes and aren’t visible to signed-out visitors.
            </p>
          </div>

          <TurnstileField value={turnstileToken} onChange={setTurnstileToken} action="rfq" />

          <div className="flex gap-2">
            <button
              type="submit"
              disabled={submitting || (TURNSTILE_ENABLED && !turnstileToken)}
              className="btn-primary px-4 py-2 text-xs"
            >
              {submitting ? "Saving RFQ..." : audience === "suppliers" ? "Share RFQ with suppliers" : "Save RFQ"}
            </button>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="btn-secondary px-4 py-2 text-xs"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="panel mt-6 grid gap-3 p-4 sm:grid-cols-2">
        <select
          aria-label="Filter RFQs by category"
          value={categoryFilter}
          onChange={(e) => { setCategoryFilter(e.target.value); setLoading(true); }}
          className="input-dark"
        >
          <option value="">All Categories</option>
          {AG_CATEGORIES.map((c) => (
            <option key={c.slug} value={c.slug}>{c.name}</option>
          ))}
        </select>
        <select
          aria-label="Filter RFQs by status"
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setLoading(true); }}
          className="input-dark"
        >
          <option value="">All Statuses</option>
          <option value="open">Open</option>
          <option value="quoted">Quoted</option>
          <option value="negotiating">Negotiating</option>
          <option value="awarded">Awarded</option>
          <option value="closed">Closed</option>
        </select>
      </div>

      <div className="mt-6">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : error ? (
          <ErrorBanner
            error={error}
            onRetry={() => {
              setLoading(true);
              void loadRfqs();
            }}
          />
        ) : rfqs.length === 0 ? (
          <EmptyState
            title="No RFQs visible for your organization"
            description={
              role === "buyer"
                ? "Create your first agricultural RFQ above to receive supplier quotations."
                : "No open agricultural RFQs match your filters right now."
            }
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {rfqs.map((rfq) => (
              <article key={rfq.id} className="panel flex flex-col justify-between p-5">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill label={rfq.category_slug} tone="emerald" />
                      {rfq.hs_code && (
                        <span className="rounded bg-[#0a0f1e] px-2 py-0.5 font-mono text-xs text-slate-300">
                          HS {rfq.hs_code}
                        </span>
                      )}
                      <DemoBadge isDemo={rfq.is_demo} />
                      {(role === "buyer" || role === "admin") && (
                        <StatusPill label={rfq.is_public_to_suppliers ? "Shared with suppliers" : "Private RFQ"} />
                      )}
                    </div>
                    <StatusPill
                      label={rfq.status}
                      tone={rfq.status === "awarded" ? "emerald" : "amber"}
                    />
                  </div>
                  <h2 className="mt-3 text-base font-semibold text-white">
                    <Link href={`/rfqs/${rfq.id}`} className="hover:text-[#00d084]">
                      {rfq.title}
                    </Link>
                  </h2>
                  <p className="mt-1 text-xs text-slate-400">
                    Qty: <strong className="text-slate-200">{rfq.quantity} {rfq.unit}</strong> ·{" "}
                    Dest: <strong className="text-slate-200">{rfq.destination_country}</strong>
                    {rfq.incoterm ? ` · ${rfq.incoterm}` : ""}
                    {rfq.target_price_usd != null ? ` · Target $${rfq.target_price_usd}/${rfq.unit}` : ""}
                  </p>
                </div>
                <div className="mt-4 flex justify-end border-t border-[#25334d] pt-3">
                  <Link href={`/rfqs/${rfq.id}`} className="btn-primary px-3.5 py-1.5 text-xs">
                    {role === "supplier" ? "Inspect & Submit Quote" : "View Matches & Quotes"}
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
