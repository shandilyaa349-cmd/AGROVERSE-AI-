"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { safeAuthReturn } from "@/lib/auth-return";
import { Loader2, UserPlus } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { COMMON_COUNTRIES } from "@/lib/constants";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";
import { PasswordField } from "@/components/AccountFields";
import { trackEvent } from "@/lib/analytics";

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [orgType, setOrgType] = useState<"supplier" | "buyer" | "both">("supplier");
  const [countryCode, setCountryCode] = useState("");
  const [stateRegion, setStateRegion] = useState("");
  const [city, setCity] = useState("");
  const [orgName, setOrgName] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || (TURNSTILE_ENABLED && !turnstileToken)) return;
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
        state_region: stateRegion.trim() || undefined,
        city: city.trim() || undefined,
        turnstile_token: turnstileToken.trim() || undefined,
      });
      void trackEvent({ event_name: "registration_completed" }).catch(() => undefined);
      router.push(safeAuthReturn(new URLSearchParams(window.location.search).get("next")) ?? "/onboarding");
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
      setTurnstileToken("");
    }
  };

  return (
    <div className="mx-auto max-w-xl px-4 py-10">
      <div className="panel p-6 sm:p-8">
        <div className="flex items-center gap-2 text-brand">
          <UserPlus className="h-5 w-5" aria-hidden="true" />
          <h1 className="text-xl font-bold text-ink">Create your account</h1>
        </div>
        <p className="mt-1 text-xs text-muted">
          Free discovery, RFQs, and quotes. No paid membership required.
        </p>

        {error ? (
          <div className="mt-4">
            <ErrorBanner error={error} />
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <fieldset>
            <legend className="mb-1.5 text-xs font-medium text-ink">
              Primary Marketplace Role
            </legend>
            <div className="grid gap-2 sm:grid-cols-3">
              <button
                type="button"
                aria-pressed={orgType === "supplier"}
                onClick={() => {
                  setOrgType("supplier");
                }}
                className={`min-h-[56px] rounded-lg border px-3 py-2.5 text-start text-xs transition-colors ${
                  orgType === "supplier"
                    ? "border-leaf-line bg-leaf text-brand"
                    : "border-line bg-canvas text-ink hover:border-leaf-line"
                }`}
              >
                <p className="font-semibold">Supplier / Exporter</p>
                <p className="mt-0.5 text-[11px] text-muted">
                  List produce, quote RFQs, upload IEC/APEDA
                </p>
              </button>
              <button
                type="button"
                aria-pressed={orgType === "buyer"}
                onClick={() => {
                  setOrgType("buyer");
                }}
                className={`min-h-[56px] rounded-lg border px-3 py-2.5 text-start text-xs transition-colors ${
                  orgType === "buyer"
                    ? "border-warning-line bg-warning-surface text-warning"
                    : "border-line bg-canvas text-ink hover:border-warning-line"
                }`}
              >
                <p className="font-semibold">Buyer / Importer</p>
                <p className="mt-0.5 text-[11px] text-muted">
                  Post RFQs, compare quotes, shortlist suppliers
                </p>
              </button>
              <button
                type="button"
                aria-pressed={orgType === "both"}
                onClick={() => setOrgType("both")}
                className={`min-h-[56px] rounded-lg border px-3 py-2.5 text-start text-xs transition-colors ${
                  orgType === "both"
                    ? "border-leaf-line bg-leaf text-brand"
                    : "border-line bg-canvas text-ink hover:border-leaf-line"
                }`}
              >
                <p className="font-semibold">Both Buyer &amp; Supplier</p>
                <p className="mt-0.5 text-[11px] text-muted">
                  Source commodities and export produce
                </p>
              </button>
            </div>
          </fieldset>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-org" className="mb-1 block text-xs font-medium text-muted">
                Organization Name
              </label>
              <input
                id="reg-org"
                type="text"
                required
                minLength={2}
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="Deccan Agro Exports"
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="reg-country" className="mb-1 block text-xs font-medium text-muted">
                Country (ISO-2)
              </label>
              <select
                id="reg-country"
                required
                value={countryCode}
                onChange={(e) => setCountryCode(e.target.value)}
                className="input-dark"
              >
                <option value="">Select a country</option>
                {COMMON_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="reg-state" className="mb-1 block text-xs font-medium text-muted">
                State / Region (optional)
              </label>
              <input
                id="reg-state"
                type="text"
                value={stateRegion}
                onChange={(e) => setStateRegion(e.target.value)}
                placeholder="Maharashtra"
                className="input-dark"
              />
            </div>
            <div>
              <label htmlFor="reg-city" className="mb-1 block text-xs font-medium text-muted">
                City (optional)
              </label>
              <input
                id="reg-city"
                type="text"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="Nashik"
                className="input-dark"
              />
            </div>
          </div>

          <div>
            <label htmlFor="reg-name" className="mb-1 block text-xs font-medium text-muted">
              Your Full Name
            </label>
            <input
              id="reg-name"
              type="text"
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Aarav Deshmukh"
              className="input-dark"
            />
          </div>

          <div>
            <label htmlFor="reg-email" className="mb-1 block text-xs font-medium text-muted">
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
            <label htmlFor="reg-pass" className="mb-1 block text-xs font-medium text-muted">
              Password (minimum 8 characters)
            </label>
            <PasswordField id="reg-pass" value={password} onChange={setPassword} autoComplete="new-password" minLength={8} />
          </div>

          <TurnstileField value={turnstileToken} onChange={setTurnstileToken} action="signup" />

          <button
            type="submit"
            aria-busy={submitting}
            disabled={submitting || (TURNSTILE_ENABLED && !turnstileToken)}
            className="btn-primary inline-flex min-h-[44px] w-full items-center justify-center gap-2 py-2.5 text-sm"
          >
            {submitting ? <><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Creating account...</> : "Create account"}
          </button>
        </form>

        <p className="mt-4 border-t border-line pt-4 text-start text-xs text-muted">
          Already registered?{" "}
          <Link href="/auth/login" onClick={(event) => {
            const next = safeAuthReturn(new URLSearchParams(window.location.search).get("next"));
            if (next) {
              event.preventDefault(); router.push(`/auth/login?next=${encodeURIComponent(next)}`);
            }
          }} className="font-semibold text-brand hover:underline">
            Sign In
          </Link>
        </p>
      </div>
    </div>
  );
}
