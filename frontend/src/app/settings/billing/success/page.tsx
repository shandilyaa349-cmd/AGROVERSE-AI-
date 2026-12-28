"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Clock, ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Subscription } from "@/lib/billing";

/**
 * Informational only: NEVER sends isPaid=true, NEVER calls any upgrade endpoint,
 * and NEVER grants client-side entitlements. It only polls the server for the
 * verified subscription state updated by signed provider webhooks.
 */
export default function BillingSuccessPage() {
  const [sub, setSub] = useState<Subscription | null>(null);
  const [attempts, setAttempts] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const poll = (attempt: number) => {
      apiFetch<Subscription>("/billing/subscription")
        .then((data) => {
          if (!active) return;
          setSub(data);
          setAttempts(attempt);
          setError(null);
          const confirmed =
            data.plan !== "free" &&
            ["active", "trial", "trialing"].includes(data.status) &&
            !data.revoked_reason;
          if (!confirmed && attempt < 6) {
            timer = setTimeout(() => poll(attempt + 1), 2000);
          }
        })
        .catch(() => {
          if (active) setError("Could not verify subscription status right now.");
        });
    };

    poll(1);
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, []);

  const confirmed =
    sub &&
    sub.plan !== "free" &&
    ["active", "trial", "trialing"].includes(sub.status) &&
    !sub.revoked_reason;

  return (
    <section className="mx-auto max-w-xl px-4 py-14 sm:px-8">
      <div className="rounded-2xl border border-line bg-paper p-8 text-center">
        {confirmed ? (
          <>
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-700" aria-hidden="true" />
            <h1 className="mt-3 text-2xl font-semibold text-ink">Subscription verified</h1>
            <p className="mt-2 text-sm text-muted">
              Your organization is confirmed on{" "}
              <strong className="text-ink">{sub.plan.replaceAll("_", " ")}</strong> ({sub.status}).
            </p>
          </>
        ) : (
          <>
            <Clock className="mx-auto h-10 w-10 text-brand" aria-hidden="true" />
            <h1 className="mt-3 text-2xl font-semibold text-ink">
              {attempts >= 6 ? "Waiting for payment confirmation" : "Confirming your subscription…"}
            </h1>
            <p className="mt-2 text-sm text-muted">
              Visiting this page does not activate paid features. Your plan updates automatically once
              our server verifies a signed payment confirmation from Stripe.
            </p>
            {sub && (
              <p className="mt-3 text-xs text-muted">
                Current verified server plan: <strong className="text-ink">{sub.plan}</strong> ({sub.status})
              </p>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="mt-3 text-xs text-amber-800">
            {error}
          </p>
        )}
        <p className="mt-5 inline-flex items-center gap-1.5 text-xs text-muted">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          Entitlements are verified server-side only.
        </p>
        <div className="mt-6">
          <Link href="/settings/billing" className="btn-primary">
            Back to Billing &amp; Usage
          </Link>
        </div>
      </div>
    </section>
  );
}
