"use client";

import React from "react";
import Link from "next/link";
import { CommodityImage } from "./CommodityImage";
import { MapPin, Package, Bookmark, ArrowRight } from "lucide-react";
import type { ProductOut } from "@/lib/types";
import { getCountryName } from "@/lib/constants";
import { DemoBadge, StatusPill, VerificationBadge } from "./StatusBadges";
import { MarketplaceListingBadge } from "./TrustBoundaryNotice";
import { useI18n } from "./LocaleProvider";
import { categoryName, formatMoney } from "@/lib/i18n";

export function ProductCard({
  product,
  saved = false,
  onSaveLead,
}: {
  product: ProductOut;
  saved?: boolean;
  onSaveLead?: (product: ProductOut) => void;
}) {
  const { locale, t } = useI18n();
  const companyName = product.company_name || product.supplier_name;
  const verificationStatus =
    product.company_verification_status || product.supplier_verification_status;

  return (
    <article className="panel product-card flex flex-col transition-colors">
      <Link prefetch={false} href={`/products/${product.id}`} className="commodity-link" aria-label={`View ${product.title}`}>
        <CommodityImage title={product.title} hsCode={product.hs_code} categorySlug={product.category_slug} />
      </Link>
      <div className="product-card-content flex flex-1 flex-col">
      <div className="flex-1">
        <h3 className="product-card-title break-words">
          <Link prefetch={false} href={`/products/${product.id}`} className="hover:underline">
            {product.title}
          </Link>
        </h3>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill label={categoryName(product.category_slug, locale)} tone="emerald" />
            <span dir="ltr" className="font-mono text-xs text-muted">
              HS {product.hs_code}
            </span>
            <DemoBadge isDemo={product.is_demo} />
            <MarketplaceListingBadge />
          </div>
        </div>

        {product.description && (
          <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-muted">
            {product.description}
          </p>
        )}

        <dl className="mt-4 grid grid-cols-2 gap-3 border-y border-line py-3 text-xs">
          <div>
            <dt className="text-muted">MOQ</dt>
            <dd className="font-semibold text-ink">
              {product.moq} {product.unit}
            </dd>
          </div>
          <div>
            <dt className="text-muted">{t("Indicative price")}</dt>
            <dd className="font-semibold text-warning" dir="auto">
              {product.price_min_usd != null
                ? <><bdi>{formatMoney(Number(product.price_min_usd), "USD", locale)}</bdi>{product.price_max_usd != null &&
                    <> – <bdi>{formatMoney(Number(product.price_max_usd), "USD", locale)}</bdi></>} / <bdi>{product.unit}</bdi></>
                : t("Quote on RFQ")}
            </dd>
          </div>
          <div>
            <dt className="flex items-center gap-1 text-muted"><MapPin className="h-3.5 w-3.5" aria-hidden="true" />{t("Origin")}</dt>
            <dd className="font-semibold text-ink">{getCountryName(product.origin_country)}</dd>
          </div>
          <div>
            <dt className="flex items-center gap-1 text-muted"><Package className="h-3.5 w-3.5" aria-hidden="true" />Availability</dt>
            <dd className="font-semibold capitalize text-ink">{product.availability_status.replaceAll("_", " ")}</dd>
          </div>
        </dl>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
        <div className="flex min-w-0 items-center gap-2">
          {verificationStatus ? (
            <VerificationBadge status={verificationStatus} scope="Supplier" />
          ) : null}
          {companyName ? (
            <Link
              href={`/companies/${product.company_id}`}
              className="break-words text-xs text-muted hover:text-brand hover:underline"
            >
              {companyName}
            </Link>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          {onSaveLead && (
            <button
              type="button"
              onClick={() => onSaveLead(product)}
              aria-pressed={saved}
              aria-label={saved ? `Remove ${product.title} from shortlist` : `Save ${product.title} to shortlist`}
              title={saved ? "Remove from shortlist" : "Save product to shortlist"}
              className={`inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 rounded-lg border px-3 py-1 text-xs font-medium transition-colors ${
                saved
                  ? "border-[#00d084]/45 bg-[#00d084]/15 text-brand"
                  : "border-line bg-elevated text-ink hover:border-[#00d084]/50"
              }`}
            >
              <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
              {saved ? t("Saved") : t("Save")}
            </button>
          )}
          <Link
            href={`/products/${product.id}`}
            className="btn-primary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3 py-1 text-xs"
          >
            {t("View Product")} <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
      </div>
      </div>
    </article>
  );
}
