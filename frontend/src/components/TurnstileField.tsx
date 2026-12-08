"use client";

import React from "react";
import { Shield } from "lucide-react";

const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "";

export function TurnstileField({
  value,
  onChange,
}: {
  value: string;
  onChange: (token: string) => void;
}) {
  return (
    <div className="rounded-lg border border-[#2a3a57] bg-[#0a0f1e]/70 p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-medium text-slate-200">
          <Shield className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
          Bot Protection Challenge
        </span>
        <span className="text-[11px] text-slate-400">
          {TURNSTILE_SITE_KEY ? "Turnstile Configured" : "Local Dev Mode"}
        </span>
      </div>
      <p className="mt-1 text-slate-400">
        {TURNSTILE_SITE_KEY
          ? "Complete verification token before submitting."
          : "Optional Turnstile token for local/staging testing (leave blank if backend Turnstile is disabled)."}
      </p>
      <input
        type="text"
        aria-label="Turnstile challenge token"
        placeholder="Optional challenge token"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input-dark mt-2 text-xs"
      />
    </div>
  );
}
