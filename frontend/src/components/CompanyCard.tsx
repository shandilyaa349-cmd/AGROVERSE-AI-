"use client";

import React from "react";
import Link from "next/link";
import { Building2, Globe, MapPin, Bookmark } from "lucide-react";
import type { CompanyPublicOut } from "@/lib/types";
import { DemoBadge, StatusPill, VerificationBadge } from "./StatusBadges";

export function CompanyCard({
  company,
  onSaveLead,
}: {
  company: CompanyPublicOut;
  onSaveLead?: (company: CompanyPublicOut) => void;
}) {
  return (
    <article className="panel flex flex-col justify-between p-5 transition-colors hover:border-[#d6a84f]/50">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill
              label={company.company_type}
              tone={company.company_type === "supplier" ? "emerald" : "amber"}
            />
            <DemoBadge isDemo={company.is_demo} />
          </div>
          <VerificationBadge status={company.verification_status} scope="Company" />
        </div>

        <div className="mt-4 flex items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md bg-[#00d084]/10 text-[#00d084]">
            <Building2 className="h-5 w-5" aria-hidden="true" />
          </span>
          <h3 className="text-base font-semibold text-white">
            <Link href={`/companies/${company.id}`} className="inline-flex min-h-11 items-center hover:text-[#00d084]">
              {company.display_name}
            </Link>
          </h3>
        </div>

        <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
          <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
          {[company.city, company.state_province, company.country]
            .filter(Boolean)
            .join(", ")}
        </p>

        {company.description && (
          <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-slate-300">
            {company.description}
          </p>
        )}

        {company.primary_categories?.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {company.primary_categories.slice(0, 4).map((cat) => (
              <span
                key={cat}
                className="rounded bg-[#0a0f1e] px-2 py-0.5 text-[11px] text-slate-300"
              >
                {cat.replaceAll("_", " ")}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between gap-2 border-t border-[#25334d] pt-3">
        {company.website ? (
          <span className="inline-flex items-center gap-1 truncate text-xs text-slate-400">
            <Globe className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span className="truncate">{company.website.replace(/^https?:\/\//, "")}</span>
          </span>
        ) : (
          <span className="text-xs text-slate-500">Public company profile</span>
        )}
        <div className="flex shrink-0 items-center gap-2">
          {onSaveLead && (
            <button
              type="button"
              onClick={() => onSaveLead(company)}
              className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-xs"
            >
              <Bookmark className="h-3 w-3" aria-hidden="true" />
              Save
            </button>
          )}
          <Link
            href={`/companies/${company.id}`}
            className="btn-primary px-3 py-1 text-xs"
          >
            View Profile
          </Link>
        </div>
      </div>
    </article>
  );
}
