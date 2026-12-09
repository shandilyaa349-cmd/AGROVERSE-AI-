import React, { type ReactNode } from "react";
import { AlertTriangle, Info } from "lucide-react";

export function MarketplaceListingBadge() {
  return (
    <span
      title="A marketplace listing is not a government record or proof of current stock, price, or shipping capacity."
      className="inline-flex items-center gap-1 border border-slate-500/50 bg-slate-500/10 px-2 py-0.5 text-[11px] font-medium text-slate-200"
    >
      <Info className="h-3 w-3" aria-hidden="true" />
      Marketplace listing
    </span>
  );
}

export function TrustBoundaryNotice({
  title = "Know what this record means",
  children,
}: {
  title?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/35 bg-amber-500/[0.08] p-3 text-xs text-amber-100">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#f59e0b]" aria-hidden="true" />
      <div>
        <p className="font-semibold text-amber-100">{title}</p>
        <div className="mt-0.5 leading-relaxed text-amber-100/80">{children}</div>
      </div>
    </div>
  );
}
