"use client";

import { useEffect } from "react";
import { Wrench } from "lucide-react";

export default function RouteError({ reset }: { error: Error; reset: () => void }) {
  useEffect(() => {
    // A retry can recover a transient rendering or route-loading failure.
    const retryWhenOnline = () => reset();
    window.addEventListener("online", retryWhenOnline);
    return () => window.removeEventListener("online", retryWhenOnline);
  }, [reset]);

  return (
    <main className="mx-auto max-w-lg px-5 py-16">
      <section role="alert" className="panel p-6">
        <span aria-hidden="true" className="inline-flex h-12 w-12 items-center justify-center rounded-full border border-line bg-elevated text-muted">
          <Wrench className="h-6 w-6" />
        </span>
        <h1 className="mt-3 text-xl font-semibold text-ink">This page needs a moment</h1>
        <p className="mt-2 text-sm text-muted">Try loading the page again. Your saved records remain protected.</p>
        <button type="button" className="btn-primary mt-5" onClick={reset}>Try again</button>
      </section>
    </main>
  );
}
