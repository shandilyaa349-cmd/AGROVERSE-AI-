"use client";

import React, { useSyncExternalStore } from "react";
import Link from "next/link";
import { getAnalyticsConsent, setAnalyticsConsent } from "@/lib/analytics";

function subscribeConsent(cb: () => void) {
  window.addEventListener("agroverse-consent-change", cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener("agroverse-consent-change", cb);
    window.removeEventListener("storage", cb);
  };
}

export function ConsentBanner() {
  const consent = useSyncExternalStore(
    subscribeConsent,
    getAnalyticsConsent,
    () => "granted" as const
  );

  if (consent !== "unset") return null;

  return (
    <aside
      aria-label="Analytics privacy consent"
      className="w-full border-t border-line bg-paper px-4 py-5 pe-24 text-start sm:px-6 sm:pe-24"
    >
      <div className="mx-auto flex max-w-7xl flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm text-muted">
          <p className="font-semibold text-ink">Aggregate Analytics Preference</p>
          <p className="mt-0.5 text-muted">
            Allow privacy-safe aggregate journey metrics (search, shortlist CSV, RFQ creation)? Zero personal emails, names, or IPs are stored.{" "}
            <Link href="/privacy" className="text-brand underline">
              Privacy &amp; Data Rights
            </Link>
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setAnalyticsConsent("denied")}
            className="btn-secondary min-h-[44px] sm:min-h-[38px] px-3 py-1.5 text-xs"
          >
            Decline
          </button>
          <button
            type="button"
            onClick={() => setAnalyticsConsent("granted")}
            className="btn-primary min-h-[44px] sm:min-h-[38px] px-3 py-1.5 text-xs"
          >
            Accept Aggregate Only
          </button>
        </div>
      </div>
    </aside>
  );
}
