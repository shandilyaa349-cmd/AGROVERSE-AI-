import React, { type ReactNode } from "react";
import { AlertTriangle, Info } from "lucide-react";

export function MarketplaceListingBadge() {
  return (
    <span
      title="A marketplace listing is not a government record or proof of current stock, price, or shipping capacity."
      className="inline-flex items-center gap-1 rounded border border-line bg-elevated px-2 py-0.5 text-[11px] font-medium text-muted"
    >
      <Info className="h-3 w-3 text-brand" aria-hidden="true" />
      Marketplace listing
    </span>
  );
}

export function TrustBoundaryNotice({
  title = "Know what this record means",
  tone = "warning",
  children,
}: {
  title?: string;
  tone?: "warning" | "info";
  children: ReactNode;
}) {
  if (tone === "info") {
    return (
      <div className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas p-3 text-sm text-muted">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand" aria-hidden="true" />
        <div>
          <p className="font-semibold text-ink">{title}</p>
          <div className="mt-1 leading-relaxed">{children}</div>
        </div>
      </div>
    );
  }
  return (
    <div className="flex items-start gap-2.5 rounded-xl border border-warning-line bg-warning-surface p-3 text-xs text-warning">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
      <div>
        <p className="font-semibold text-warning">{title}</p>
        <div className="mt-0.5 leading-relaxed text-warning/90">{children}</div>
      </div>
    </div>
  );
}
