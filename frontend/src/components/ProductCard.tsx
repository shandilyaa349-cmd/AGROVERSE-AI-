"use client";

import React from "react";
import Link from "next/link";
import { CommodityImage } from "./CommodityImage";
import { MapPin, Package, Bookmark } from "lucide-react";
import type { ProductOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "./StatusBadges";
import { MarketplaceListingBadge } from "./TrustBoundaryNotice";

export function ProductCard({
  product,
  selected,
  onToggleSelect,
  onSaveLead,
}: {
  product: ProductOut;
  selected?: boolean;
  onToggleSelect?: (id: string) => void;
  onSaveLead?: (product: ProductOut) => void;
}) {
  return (
    <article className="panel flex flex-col p-5 transition-colors hover:border-[#d6a84f]/50">
      <Link href={`/products/${product.id}`} className="commodity-link" aria-label={`View ${product.title}`}>
        <CommodityImage title={product.title} />
      </Link>
      <p className="mt-2 text-[11px] text-slate-500">Illustrative commodity image — not batch evidence.</p>
      <div className="flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill label={product.category_slug} tone="emerald" />
            <span className="border-l border-[#d6a84f]/60 pl-2 font-mono text-xs text-slate-300">
              HS {product.hs_code}
            </span>
            <DemoBadge isDemo={product.is_demo} />
            <MarketplaceListingBadge />
          </div>
          {onToggleSelect && (
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={Boolean(selected)}
                onChange={() => onToggleSelect(product.id)}
                className="h-4 w-4 accent-[#00d084]"
              />
              Shortlist
            </label>
          )}
        </div>

        <h3 className="mt-3 text-base font-semibold text-white">
          <Link href={`/products/${product.id}`} className="hover:text-[#00d084]">
            {product.title}
          </Link>
        </h3>

        {product.description && (
          <p className="mt-1.5 line-clamp-2 text-xs text-slate-400">
            {product.description}
          </p>
        )}

        <dl className="mt-4 grid grid-cols-2 gap-3 border-y border-[#303830] py-3 text-xs">
          <div>
            <dt className="text-slate-400">MOQ</dt>
            <dd className="font-semibold text-white">
              {product.moq} {product.unit}
            </dd>
          </div>
          <div>
            <dt className="text-slate-400">Indicative Price</dt>
            <dd className="font-semibold text-[#d6a84f]">
              {product.price_min_usd != null
                ? `$${product.price_min_usd}${
                    product.price_max_usd != null ? `–$${product.price_max_usd}` : ""
                  } / ${product.unit}`
                : "Quote on RFQ"}
            </dd>
          </div>
          <div className="flex items-center gap-1 text-slate-300">
            <MapPin className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
            <span>Origin: {product.origin_country}</span>
          </div>
          <div className="flex items-center gap-1 text-slate-300">
            <Package className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            <span className="capitalize">{product.availability_status.replaceAll("_", " ")}</span>
          </div>
        </dl>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#25334d] pt-3">
        <div className="flex items-center gap-2">
          {product.supplier_verification_status ? (
            <VerificationBadge status={product.supplier_verification_status} scope="Supplier" />
          ) : null}
          {product.supplier_name ? (
            <Link
              href={`/companies/${product.company_id}`}
              className="max-w-[140px] truncate text-xs text-slate-300 hover:text-[#00d084]"
            >
              {product.supplier_name}
            </Link>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          {onSaveLead && (
            <button
              type="button"
              onClick={() => onSaveLead(product)}
              title="Save product as lead"
              className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-xs"
            >
              <Bookmark className="h-3 w-3" aria-hidden="true" />
              Save
            </button>
          )}
          <Link
            href={`/products/${product.id}`}
            className="btn-primary px-3 py-1 text-xs"
          >
            View Product
          </Link>
        </div>
      </div>
    </article>
  );
}
