import React from "react";
import { ShieldCheck, AlertTriangle, Clock, CheckCircle2, XCircle } from "lucide-react";

export function DemoBadge({ isDemo }: { isDemo?: boolean }) {
  if (!isDemo) return null;
  return (
    <span
      title="Sample fixture record (not a live verified business)"
      className="inline-flex items-center gap-1 rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 text-[11px] font-medium text-warning"
    >
      <AlertTriangle className="h-3 w-3" aria-hidden="true" />
      Demo
    </span>
  );
}

export function VerificationBadge({ status, scope }: { status?: string; scope?: string }) {
  const prefix = scope ? `${scope} ` : "";
  switch (status) {
    case "verified":
      return (
        <span className="inline-flex items-center gap-1 rounded border border-[#00d084]/35 bg-[#00d084]/12 px-2 py-0.5 text-xs font-medium text-brand">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Verified
        </span>
      );
    case "pending":
    case "needs_clarification":
      return (
        <span className="inline-flex items-center gap-1 rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 text-xs font-medium text-warning">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}{status === "needs_clarification" ? "Clarification requested" : "Pending Review"}
        </span>
      );
    case "rejected":
      return (
        <span className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/12 px-2 py-0.5 text-xs font-medium text-danger">
          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Rejected
        </span>
      );
    case "expired":
      return (
        <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/12 px-2 py-0.5 text-xs font-medium text-warning">
          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
          {prefix}Expired
        </span>
      );
    case "unavailable":
    case "not_configured":
    case "restricted_manual":
      return (
        <span className="inline-flex items-center gap-1 rounded border border-slate-500/40 bg-elevated px-2 py-0.5 text-xs font-medium text-muted">
          <Clock className="h-3.5 w-3.5 text-warning" aria-hidden="true" />
          {prefix}Unavailable / Source Not Configured
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 rounded border border-line bg-elevated px-2 py-0.5 text-xs font-medium text-muted">
          {prefix}Unverified
        </span>
      );
  }
}

export function ApprovalBadge({ status }: { status?: string }) {
  if (status === "approved") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-[#00d084]/35 bg-[#00d084]/12 px-2 py-0.5 text-xs font-medium text-brand">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Approved
      </span>
    );
  }
  if (status === "rejected" || status === "suspended") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/12 px-2 py-0.5 text-xs font-medium capitalize text-danger">
        {status}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 text-xs font-medium capitalize text-warning">
      {status || "pending"}
    </span>
  );
}

export function StatusPill({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: "emerald" | "amber" | "rose" | "neutral";
}) {
  const styles = {
    emerald: "border-[#00d084]/35 bg-[#00d084]/12 text-brand",
    amber: "border-[#f59e0b]/40 bg-[#f59e0b]/12 text-warning",
    rose: "border-rose-500/40 bg-rose-500/12 text-danger",
    neutral: "border-line bg-elevated text-ink",
  }[tone];
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium capitalize ${styles}`}>
      {label.replaceAll("_", " ")}
    </span>
  );
}
