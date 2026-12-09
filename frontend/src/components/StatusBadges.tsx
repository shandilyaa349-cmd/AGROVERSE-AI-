import React from "react";
import { ShieldCheck, AlertTriangle, Clock, CheckCircle2, XCircle } from "lucide-react";

export function DemoBadge({ isDemo }: { isDemo?: boolean }) {
  if (!isDemo) return null;
  return (
    <span
      title="Isolated demonstration record (not a live verified business)"
      className="inline-flex items-center gap-1 border border-[#d6a84f]/40 bg-[#d6a84f]/10 px-2 py-0.5 text-[11px] font-medium text-[#d6a84f]"
    >
      <AlertTriangle className="h-3 w-3" aria-hidden="true" />
      DEMO
    </span>
  );
}

export function VerificationBadge({ status, scope }: { status?: string; scope?: string }) {
  const prefix = scope ? `${scope} ` : "";
  switch (status) {
    case "verified":
      return (
        <span className="inline-flex items-center gap-1 border border-[#8fbd77]/40 bg-[#8fbd77]/10 px-2 py-0.5 text-xs font-medium text-[#a9cf91]">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Verified
        </span>
      );
    case "pending":
      return (
        <span className="inline-flex items-center gap-1 border border-[#d6a84f]/40 bg-[#d6a84f]/10 px-2 py-0.5 text-xs font-medium text-[#d6a84f]">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Pending Review
        </span>
      );
    case "rejected":
      return (
        <span className="inline-flex items-center gap-1 border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-xs font-medium text-rose-300">
          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Rejected
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 border border-[#3a4439] bg-[#202620] px-2 py-0.5 text-xs font-medium text-slate-300">
          {prefix}Unverified
        </span>
      );
  }
}

export function ApprovalBadge({ status }: { status?: string }) {
  if (status === "approved") {
    return (
      <span className="inline-flex items-center gap-1 border-l-2 border-[#8fbd77] bg-[#8fbd77]/10 px-2 py-0.5 text-xs text-[#a9cf91]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Approved
      </span>
    );
  }
  if (status === "rejected" || status === "suspended") {
    return (
      <span className="inline-flex items-center gap-1 border-l-2 border-rose-400 bg-rose-500/10 px-2 py-0.5 text-xs text-rose-300">
        {status}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 border-l-2 border-[#d6a84f] bg-[#d6a84f]/10 px-2 py-0.5 text-xs text-[#d6a84f]">
      {status || "pending"}
    </span>
  );
}

export function StatusPill({ label, tone = "neutral" }: { label: string; tone?: "emerald" | "amber" | "rose" | "neutral" }) {
  const styles = {
    emerald: "border-l-2 border-[#8fbd77] bg-[#8fbd77]/10 text-[#a9cf91]",
    amber: "border-l-2 border-[#d6a84f] bg-[#d6a84f]/10 text-[#d6a84f]",
    rose: "border-l-2 border-rose-400 bg-rose-500/10 text-rose-300",
    neutral: "border-l-2 border-[#697268] bg-[#202620] text-slate-200",
  }[tone];
  return (
    <span className={`inline-flex items-center border px-2 py-0.5 text-xs font-medium capitalize ${styles}`}>
      {label.replaceAll("_", " ")}
    </span>
  );
}
