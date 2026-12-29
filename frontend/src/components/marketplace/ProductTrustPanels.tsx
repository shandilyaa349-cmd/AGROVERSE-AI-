"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { FileText, Loader2, Package, ShieldCheck, Star } from "lucide-react";
import { apiFetch } from "@/lib/api";

export interface ProductMediaItem {
  id: string;
  product_id: string;
  media_type: string;
  caption?: string | null;
  sort_order: number;
  is_primary: boolean;
  download_url?: string | null;
}

export interface PriceTierItem {
  id: string;
  min_quantity: number | string;
  max_quantity?: number | string | null;
  unit_price: number | string;
  currency: string;
  incoterm?: string | null;
  valid_until?: string | null;
}

export interface CompanyReviewItem {
  id: string;
  rating_overall: number;
  rating_quality: number;
  rating_packaging: number;
  rating_communication: number;
  comment?: string | null;
  created_at: string;
}

export interface CompanyReviewsSummary {
  company_id: string;
  total_reviews: number;
  avg_overall?: number | null;
  avg_quality?: number | null;
  avg_packaging?: number | null;
  avg_communication?: number | null;
  items: CompanyReviewItem[];
}

export function ProductMediaGallery({ items }: { items: ProductMediaItem[] }) {
  const [selectedId, setSelectedId] = useState<string | null>(items[0]?.id ?? null);
  if (items.length === 0) return null;
  const active = items.find((i) => i.id === selectedId) ?? items[0];

  return (
    <section className="rounded-2xl border border-line bg-paper p-4" aria-label="Product media gallery">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-ink">Photos &amp; Lab Reports ({items.length})</h2>
      </div>
      {active.media_type === "image" && active.download_url ? (
        <div className="aspect-[4/3] max-h-96 w-full overflow-hidden rounded-[var(--radius-card)] border border-line bg-canvas">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={active.download_url}
            alt={active.caption || "Product photo"}
            loading="lazy"
            className="h-full w-full object-contain object-center"
          />
        </div>
      ) : active.download_url ? (
        <a
          href={active.download_url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-3 rounded-xl border border-line bg-canvas p-4 text-sm font-medium text-brand hover:underline"
        >
          <FileText className="h-5 w-5" aria-hidden="true" />
          Open {active.media_type.replace("_", " ")} {active.caption ? `— ${active.caption}` : ""}
        </a>
      ) : null}
      {active.caption && <p className="mt-2 text-xs text-muted">{active.caption}</p>}
      {items.length > 1 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setSelectedId(item.id)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                item.id === active.id ? "border-brand bg-brand/10 text-ink" : "border-line text-muted hover:text-ink"
              }`}
            >
              {item.media_type === "image" ? "Photo" : item.media_type.replace("_", " ")}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

export function VolumePricingTable({
  tiers,
  unit,
  productTitle,
}: {
  tiers: PriceTierItem[];
  unit: string;
  productTitle: string;
}) {
  const firstMin = tiers.length > 0 ? Number(tiers[0].min_quantity) : 1;
  const [qty, setQty] = useState<string>(String(firstMin));

  const matched = useMemo(() => {
    const n = Number(qty);
    if (!Number.isFinite(n) || n <= 0) return null;
    return (
      tiers.find((t) => {
        const min = Number(t.min_quantity);
        const max = t.max_quantity !== null && t.max_quantity !== undefined ? Number(t.max_quantity) : Infinity;
        return n >= min && n <= max;
      }) ?? tiers[tiers.length - 1]
    );
  }, [qty, tiers]);

  if (tiers.length === 0) return null;
  const estimate = matched && Number(qty) > 0 ? Number(qty) * Number(matched.unit_price) : null;

  return (
    <section className="rounded-2xl border border-line bg-paper p-5" aria-label="Volume pricing tiers">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-ink">Volume Pricing Tiers</h2>
          <p className="text-xs text-muted">Supplier-declared indicative pricing; confirm final terms via RFQ.</p>
        </div>
        <label className="flex items-center gap-2 text-xs text-muted">
          Quantity ({unit})
          <input
            type="number"
            min={0.1}
            step="any"
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            className="w-24 rounded-lg border border-line bg-canvas px-2 py-1 text-sm text-ink"
          />
        </label>
      </div>

      <div className="mt-4 grid gap-2 sm:grid-cols-3">
        {tiers.map((tier) => {
          const isActive = matched?.id === tier.id;
          return (
            <div
              key={tier.id}
              className={`rounded-xl border p-3 ${
                isActive ? "border-brand bg-brand/5" : "border-line bg-canvas"
              }`}
            >
              <p className="text-xs text-muted">
                {tier.min_quantity}
                {tier.max_quantity ? `–${tier.max_quantity}` : "+"} {unit}
              </p>
              <p className="mt-1 text-lg font-semibold text-ink">
                {tier.currency} {Number(tier.unit_price).toLocaleString()}
                <span className="text-xs font-normal text-muted"> / {unit}</span>
              </p>
              {tier.incoterm && <p className="mt-0.5 text-[11px] text-muted">{tier.incoterm}</p>}
            </div>
          );
        })}
      </div>

      {estimate !== null && matched && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-canvas px-4 py-3 text-sm">
          <span>
            Estimated goods value:{" "}
            <strong className="font-semibold text-ink">
              {matched.currency} {estimate.toLocaleString(undefined, { maximumFractionDigits: 2 })}
            </strong>
          </span>
          <Link
            href={`/rfqs?compose=1&title=${encodeURIComponent(productTitle)}&quantity=${encodeURIComponent(qty)}`}
            className="text-sm font-semibold text-brand hover:underline"
          >
            Draft RFQ for this quantity →
          </Link>
        </div>
      )}
    </section>
  );
}

export function SampleRequestButton({
  productId,
  productTitle,
}: {
  productId: string;
  productTitle: string;
}) {
  const [open, setOpen] = useState(false);
  const [quantity, setQuantity] = useState("1");
  const [unit, setUnit] = useState<"kg" | "g" | "packet">("kg");
  const [shippingNote, setShippingNote] = useState("");
  const [status, setStatus] = useState<"idle" | "submitting" | "done" | "error">("idle");
  const [message, setMessage] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setStatus("submitting");
    setMessage("");
    try {
      const res = await apiFetch<{ sample_number: string }>("/samples", {
        method: "POST",
        body: JSON.stringify({
          product_id: productId,
          quantity: Number(quantity),
          unit,
          shipping_address_note: shippingNote || undefined,
        }),
      });
      setStatus("done");
      setMessage(`Sample request ${res.sample_number} sent. No online payment was charged.`);
    } catch (err) {
      setStatus("error");
      setMessage(err instanceof Error ? err.message : "Could not submit sample request.");
    }
  }

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="btn-secondary inline-flex items-center gap-2">
        <Package className="h-4 w-4" aria-hidden="true" /> Request sample
      </button>
      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto overscroll-contain bg-black/45 px-4 py-4"
          role="dialog"
          aria-modal="true"
          aria-label="Request product sample"
          onClick={() => setOpen(false)}
        >
          <form
            onSubmit={submit}
            onClick={(e) => e.stopPropagation()}
            className="my-auto max-h-[calc(100dvh-2rem)] w-full max-w-md overflow-y-auto rounded-2xl border border-line bg-paper p-6 shadow-xl"
          >
            <h2 className="text-lg font-semibold text-ink">Request Sample</h2>
            <p className="mt-1 text-xs text-muted">{productTitle} · Offline coordination only (no live payment).</p>
            <div className="mt-4 grid grid-cols-2 gap-3">
              <label className="text-xs font-medium text-ink">
                Quantity
                <input
                  type="number"
                  min={0.1}
                  step="any"
                  required
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-medium text-ink">
                Unit
                <select
                  value={unit}
                  onChange={(e) => setUnit(e.target.value as "kg" | "g" | "packet")}
                  className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm"
                >
                  <option value="kg">kg</option>
                  <option value="g">g</option>
                  <option value="packet">packet</option>
                </select>
              </label>
            </div>
            <label className="mt-3 block text-xs font-medium text-ink">
              Delivery city / courier note (private to supplier)
              <textarea
                rows={2}
                value={shippingNote}
                onChange={(e) => setShippingNote(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm"
                placeholder="City, country, or preferred courier account"
              />
            </label>
            {message && (
              <p
                role={status === "error" ? "alert" : "status"}
                aria-live={status === "error" ? "assertive" : "polite"}
                className={`mt-3 text-xs font-medium ${status === "error" ? "text-danger" : "text-success"}`}
              >
                {message}
              </p>
            )}
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => setOpen(false)} disabled={status === "submitting"} className="btn-secondary">
                Close
              </button>
              <button
                type="submit"
                aria-busy={status === "submitting"}
                disabled={status === "submitting" || status === "done"}
                className="btn-primary inline-flex items-center gap-2"
              >
                {status === "submitting" ? <><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Sending…</> : status === "done" ? "Request sent" : "Send request"}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}

export function SupplierReviewsSummary({ summary }: { summary: CompanyReviewsSummary }) {
  return (
    <section className="rounded-2xl border border-line bg-paper p-5" aria-label="Verified buyer reviews">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="inline-flex items-center gap-2 text-base font-semibold text-ink">
          <ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" />
          Verified Order Reviews ({summary.total_reviews})
        </h2>
        {summary.avg_overall != null && (
          <span className="inline-flex items-center gap-1 rounded-full border border-warning-line bg-warning-surface px-2.5 py-0.5 text-sm font-semibold text-warning">
            <Star className="h-3.5 w-3.5 fill-current text-warning" aria-hidden="true" />
            {summary.avg_overall.toFixed(1)} / 5
          </span>
        )}
      </div>
      {summary.total_reviews === 0 ? (
        <p className="mt-2 text-sm text-muted">
          No verified post-delivery reviews yet. Reviews unlock only after an agreed order is marked delivered.
        </p>
      ) : (
        <>
          <div className="mt-3 grid grid-cols-3 gap-2 text-xs text-muted">
            <div>Quality: <strong className="text-ink">{summary.avg_quality?.toFixed(1)}</strong></div>
            <div>Packaging: <strong className="text-ink">{summary.avg_packaging?.toFixed(1)}</strong></div>
            <div>Communication: <strong className="text-ink">{summary.avg_communication?.toFixed(1)}</strong></div>
          </div>
          <ul className="mt-4 divide-y divide-line">
            {summary.items.map((rev) => (
              <li key={rev.id} className="py-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-ink">Verified buyer · {rev.rating_overall}/5</span>
                  <span className="text-muted">{new Date(rev.created_at).toLocaleDateString()}</span>
                </div>
                {rev.comment && <p className="mt-1 text-sm text-ink">{rev.comment}</p>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
