"use client";

import React from "react";
import Link from "next/link";
import { Bookmark, Globe, MapPin, MessageSquare, Package, ShieldCheck } from "lucide-react";
import type { CompanyPublicOut } from "@/lib/types";
import { getCountryName } from "@/lib/constants";
import { DemoBadge, StatusPill, VerificationBadge } from "./StatusBadges";

export function safeExternalUrl(raw?: string | null): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const withProto = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(withProto);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function CompanyCard({
  company,
  onSaveLead,
}: {
  company: CompanyPublicOut;
  onSaveLead?: (company: CompanyPublicOut) => void;
}) {
  const safeWebsite = safeExternalUrl(company.website);
  const typeTone =
    company.company_type === "supplier"
      ? "emerald"
      : company.company_type === "both"
        ? "neutral"
        : "amber";

  return (
    <article className="panel company-card flex flex-col justify-between p-5 transition-colors">
      <div>
        <h3 className="company-card-title">
          <Link prefetch={false} href={`/companies/${company.id}`} className="hover:underline">
            {company.display_name}
          </Link>
        </h3>
        <p className="company-card-location">
          <MapPin className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{[company.city, company.state_province, getCountryName(company.country)].filter(Boolean).join(", ")}</span>
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusPill
              label={company.company_type === "both" ? "buyer & supplier" : company.company_type}
              tone={typeTone}
            />
            <DemoBadge isDemo={company.is_demo} />
          </div>
          <VerificationBadge status={company.verification_status} scope="Company" />
        </div>

        {company.description && (
          <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-muted">
            {company.description}
          </p>
        )}

        {company.primary_categories?.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {company.primary_categories.slice(0, 4).map((cat) => (
              <span
                key={cat}
                className="rounded border border-line bg-canvas px-2 py-0.5 text-[11px] capitalize text-muted"
              >
                {cat.replaceAll("_", " ")}
              </span>
            ))}
          </div>
        )}

        <div className="mt-3 space-y-1.5 text-xs text-muted">
          {company.export_markets && company.export_markets.length > 0 && (
            <p>
              <strong className="text-ink">Export Markets:</strong>{" "}
              {company.export_markets
                .slice(0, 4)
                .map((m) => getCountryName(m))
                .join(", ")}
              {company.export_markets.length > 4 ? ` +${company.export_markets.length - 4}` : ""}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {typeof company.product_count === "number" && (
              <span className="inline-flex items-center gap-1 rounded border border-line bg-canvas px-2 py-0.5 font-medium text-ink">
                <Package className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
                {company.product_count} {company.product_count === 1 ? "listing" : "listings"}
              </span>
            )}
            {company.verified_badges &&
              company.verified_badges.map((badge) => (
                <span
                  key={badge}
                  className="inline-flex items-center gap-1 rounded border border-leaf-line bg-leaf px-2 py-0.5 font-semibold text-leaf-ink"
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  {badge}
                </span>
              ))}
          </div>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
        {safeWebsite ? (
          <a
            href={safeWebsite}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex max-w-[150px] items-center gap-1 truncate text-xs text-brand hover:underline"
          >
            <Globe className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">{company.website?.replace(/^https?:\/\//, "")}</span>
          </a>
        ) : (
          <span className="text-xs text-muted">Website not listed</span>
        )}
        <div className="flex flex-wrap shrink-0 items-center gap-1.5">
          {onSaveLead && (
            <button
              type="button"
              onClick={() => onSaveLead(company)}
              className="btn-secondary min-h-[44px] sm:min-h-[34px] inline-flex items-center gap-1 px-2.5 py-1 text-xs"
            >
              <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
              Save
            </button>
          )}
          <Link
            href={`/companies/${company.id}#inquiry`}
            className="btn-secondary min-h-[44px] sm:min-h-[34px] inline-flex items-center gap-1 px-2.5 py-1 text-xs"
          >
            <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
            Inquire
          </Link>
          <Link
            href={`/companies/${company.id}`}
            className="btn-primary min-h-[44px] sm:min-h-[34px] px-3 py-1 text-xs"
          >
            View profile
          </Link>
        </div>
      </div>
    </article>
  );
}
