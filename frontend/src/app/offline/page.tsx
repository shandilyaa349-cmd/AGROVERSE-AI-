import React from "react";
import Link from "next/link";
import { WifiOff } from "lucide-react";

export default function OfflinePage() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <div className="panel p-8">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full border border-warning-line bg-warning-surface text-warning">
          <WifiOff className="h-7 w-7" aria-hidden="true" />
        </div>
        <h1 className="text-2xl font-bold text-ink">You Are Offline</h1>
        <p className="mt-2 text-sm text-muted">
          Live listings, research, RFQs, quotations and private messages require a connection. Private workspace pages are not stored for offline access.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Link href="/" className="btn-primary min-h-[44px] sm:min-h-[38px] px-4 py-2 text-sm">
            Retry Home
          </Link>
        </div>
      </div>
    </div>
  );
}
