"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { reportClientError } from "@/lib/observability";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    reportClientError(error, { boundary: "global", digest: error.digest ?? "" });
  }, [error]);

  return (
    <html lang="en">
      <body className="flex min-h-screen items-center justify-center bg-[#f7f6f1] px-4 text-[#142018]">
        <main className="w-full max-w-md rounded-2xl border border-[#d6ddd7] bg-white p-8 text-center shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-widest text-[#254b35]">
            AGROVERSE AI
          </p>
          <h1 className="mt-2 text-2xl font-semibold">Something went wrong</h1>
          <p className="mt-2 text-sm text-[#4f5d54]">
            An unexpected error interrupted this page. Your saved account and drafts remain safe.
          </p>
          {error.digest && (
            <p className="mt-3 font-mono text-xs text-[#6a776f]">Ref: {error.digest}</p>
          )}
          <div className="mt-6 flex justify-center gap-3">
            <button
              type="button"
              onClick={reset}
              className="rounded-lg bg-[#254b35] px-4 py-2 text-sm font-medium text-white hover:opacity-90"
            >
              Try again
            </button>
            <Link
              href="/"
              className="rounded-lg border border-[#d6ddd7] px-4 py-2 text-sm font-medium text-[#142018] hover:bg-[#f2f4f2]"
            >
              Go home
            </Link>
          </div>
        </main>
      </body>
    </html>
  );
}
