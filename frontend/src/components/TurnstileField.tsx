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
  const generateValidTestToken = () => {
    const suffix = Math.random().toString(36).slice(2, 8);
    onChange(`local-test-pass-${Date.now()}-${suffix}`);
  };

  if (TURNSTILE_SITE_KEY) {
    return (
      <div className="rounded-lg border border-[#2a3a57] bg-[#0a0f1e]/70 p-3 text-xs">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-200">
            <Shield className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
            Bot Protection Challenge
          </span>
          <span className="text-[11px] text-[#00d084]">Turnstile Configured</span>
        </div>
        <p className="mt-1 text-slate-400">
          Complete verification token before submitting.
        </p>
        <input
          type="text"
          name="turnstile_token"
          autoComplete="off"
          aria-label="Turnstile challenge token"
          placeholder="Verification token"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="input-dark mt-2 text-xs"
        />
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-[#2a3a57] bg-[#0a0f1e]/70 p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-medium text-slate-200">
          <Shield className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
          Bot Protection: Local Dev Mode — no challenge required
        </span>
      </div>

      <details className="mt-2">
        <summary className="cursor-pointer select-none text-[11px] text-slate-400 hover:text-slate-200">
          Developer / QA Test Override
        </summary>
        <div className="mt-2 space-y-2 border-t border-[#25334d] pt-2">
          <input
            type="text"
            name="turnstile_dev_override"
            autoComplete="off"
            aria-label="Turnstile challenge token"
            placeholder="Optional test challenge token"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            className="input-dark font-mono text-xs"
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={generateValidTestToken}
              className="btn-secondary px-2.5 py-1 text-[11px]"
            >
              Use Valid Test Token
            </button>
            <button
              type="button"
              onClick={() => onChange("")}
              className="btn-secondary px-2.5 py-1 text-[11px]"
            >
              Clear
            </button>
          </div>
        </div>
      </details>
    </div>
  );
}
