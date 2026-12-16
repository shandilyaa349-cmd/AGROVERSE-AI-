import React from "react";
import Link from "next/link";

export function PremiumServicesBanner({ context }: { context?: string }) {
  return (
    <section
      aria-label="Free Core Discovery and Optional Premium Services"
      className="panel mt-6 p-5 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-3xl">
          <h2 className="text-sm font-semibold text-ink">
            Free Core Discovery &amp; Optional Premium Services
          </h2>
          <p className="mt-1 leading-relaxed text-muted">
            {context ||
              "Agricultural product search, supplier/buyer discovery, shortlists, trade statistics, approval-gated outreach drafting, and CSV/Markdown report exports are 100% free with zero paywalls."}{" "}
            Optional Premium Services (dedicated IEC/APEDA compliance onboarding, custom ERP/API sync, and managed
            trade-corridor research support) are strictly optional and never block core sourcing workflows.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/verification" className="btn-secondary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs">
            Compliance Vault
          </Link>
          <Link href="/ask" className="btn-primary min-h-[40px] sm:min-h-[34px] px-3 py-1.5 text-xs">
            ASK Copilot
          </Link>
        </div>
      </div>
    </section>
  );
}
