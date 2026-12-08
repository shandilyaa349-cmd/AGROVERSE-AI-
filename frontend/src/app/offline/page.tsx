import React from "react";
import Link from "next/link";
import { WifiOff } from "lucide-react";

export default function OfflinePage() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <div className="panel p-8">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-amber-500/15 text-[#f59e0b]">
          <WifiOff className="h-7 w-7" aria-hidden="true" />
        </div>
        <h1 className="text-2xl font-bold text-white">You Are Offline</h1>
        <p className="mt-2 text-sm text-slate-300">
          AGROVERSE AI&apos;s PWA shell is installed locally, but live agricultural product listings, RFQs, quotes, and private messaging require a connection to the FastAPI backend.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Link href="/" className="btn-primary px-4 py-2 text-sm">
            Retry Home
          </Link>
          <Link href="/categories" className="btn-secondary px-4 py-2 text-sm">
            Browse Cached Categories
          </Link>
        </div>
      </div>
    </div>
  );
}
