"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { UserPlus } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { COMMON_COUNTRIES } from "@/lib/constants";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [orgType, setOrgType] = useState<"supplier" | "buyer">("supplier");
  const [countryCode, setCountryCode] = useState("IN");
  const [orgName, setOrgName] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await register({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
        org_name: orgName.trim(),
        org_type: orgType,
        country_code: countryCode,
        turnstile_token: turnstileToken.trim() || undefined,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
      setTurnstileToken("");
    }
  };

  return (
    <div className="mx-auto max-w-lg px-4 py-10">
      <div className="panel p-6 sm:p-8">
        <div className="flex items-center gap-2 text-[#00d084]">
          <UserPlus className="h-5 w-5" aria-hidden="true" />
          <h1 className="text-xl font-bold text-white">Create your account</h1>
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Free core discovery, RFQ submission, and quotations. No compulsory paid membership.
        </p>

        {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <fieldset>
            <legend className="mb-1.5 text-xs font-medium text-slate-300">
              Primary Marketplace Role
            </legend>
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                aria-pressed={orgType === "supplier"}
                onClick={() => {
                  setOrgType("supplier");
                  setCountryCode("IN");
                }}
                className={`rounded-lg border px-3 py-2.5 text-left text-xs transition-colors ${
                  orgType === "supplier"
                    ? "border-[#00d084] bg-[#00d084]/15 text-white"
                    : "border-[#2a3a57] bg-[#0a0f1e] text-slate-300"
                }`}
              >
                <p className="font-semibold">Supplier / Exporter</p>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  List produce, quote RFQs, upload IEC/APEDA
                </p>
              </button>
              <button
                type="button"
                aria-pressed={orgType === "buyer"}
                onClick={() => {
                  setOrgType("buyer");
                  if (countryCode === "IN") setCountryCode("AE");
                }}
                className={`rounded-lg border px-3 py-2.5 text-left text-xs transition-colors ${
                  orgType === "buyer"
                    ? "border-[#f59e0b] bg-[#f59e0b]/15 text-white"
                    : "border-[#2a3a57] bg-[#0a0f1e] text-slate-300"
                }`}
              >
                <p className="font-semibold">Buyer / Importer</p>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  Post RFQs, compare quotes, shortlist suppliers
                </p>
              </button>
            </div>
          </fieldset>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-org" className="mb-1 block text-xs font-medium text-slate-300">
                Organization Name
              </label>
              <input
                id="reg-org"
                type="text"
                required
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="Deccan Agro Exports Pvt Ltd"
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="reg-country" className="mb-1 block text-xs font-medium text-slate-300">
                Country (ISO-2)
              </label>
              <select
                id="reg-country"
                value={countryCode}
                onChange={(e) => setCountryCode(e.target.value)}
                className="input-dark"
              >
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="reg-name" className="mb-1 block text-xs font-medium text-slate-300">
              Your Full Name
            </label>
            <input
              id="reg-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Aarav Deshmukh"
              className="input-dark"
            />
          </div>

          <div>
            <label htmlFor="reg-email" className="mb-1 block text-xs font-medium text-slate-300">
              Work Email
            </label>
            <input
              id="reg-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="export@deccanagro.in"
              className="input-dark"
            />
          </div>

          <div>
            <label htmlFor="reg-pass" className="mb-1 block text-xs font-medium text-slate-300">
              Password (minimum 8 characters)
            </label>
            <input
              id="reg-pass"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input-dark"
            />
          </div>

          <TurnstileField value={turnstileToken} onChange={setTurnstileToken} action="signup" />

          <button
            type="submit"
            disabled={submitting || (TURNSTILE_ENABLED && !turnstileToken)}
            className="btn-primary w-full py-2.5 text-sm"
          >
            {submitting ? "Creating organization..." : "Create Account & Continue"}
          </button>
        </form>

        <p className="mt-4 text-center text-xs text-slate-400">
          Already registered?{" "}
          <Link href="/auth/login" className="font-semibold text-[#00d084] hover:underline">
            Sign In
          </Link>
        </p>
      </div>
    </div>
  );
}
