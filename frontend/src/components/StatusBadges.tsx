import React from "react";
import { ShieldCheck, AlertTriangle, Clock, CheckCircle2, XCircle } from "lucide-react";

export function DemoBadge({ isDemo }: { isDemo?: boolean }) {
  if (!isDemo) return null;
  return (
    <span
      title="Isolated demonstration record (not a live verified business)"
      className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#f59e0b]"
    >
      <AlertTriangle className="h-3 w-3" aria-hidden="true" />
      DEMO
    </span>
  );
}

export function VerificationBadge({ status }: { status?: string }) {
  switch (status) {
    case "verified":
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-[#00d084]/40 bg-[#00d084]/15 px-2.5 py-0.5 text-xs font-medium text-[#00d084]">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          Verified
        </span>
      );
    case "pending":
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-[#f59e0b]">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
          Pending Review
        </span>
      );
    case "rejected":
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-500/15 px-2.5 py-0.5 text-xs font-medium text-rose-300">
          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
          Rejected
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-slate-600/60 bg-slate-800/70 px-2.5 py-0.5 text-xs font-medium text-slate-300">
          Unverified
        </span>
      );
  }
}

export function ApprovalBadge({ status }: { status?: string }) {
  if (status === "approved") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[#00d084]/10 px-2 py-0.5 text-xs text-[#00d084]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Approved
      </span>
    );
  }
  if (status === "rejected" || status === "suspended") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-xs text-rose-300">
        {status}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-xs text-[#f59e0b]">
      {status || "pending"}
    </span>
  );
}

export function StatusPill({ label, tone = "neutral" }: { label: string; tone?: "emerald" | "amber" | "rose" | "neutral" }) {
  const styles = {
    emerald: "border-[#00d084]/40 bg-[#00d084]/15 text-[#00d084]",
    amber: "border-amber-500/40 bg-amber-500/15 text-[#f59e0b]",
    rose: "border-rose-500/40 bg-rose-500/15 text-rose-300",
    neutral: "border-slate-600 bg-slate-800 text-slate-200",
  }[tone];
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${styles}`}>
      {label.replaceAll("_", " ")}
    </span>
  );
}
