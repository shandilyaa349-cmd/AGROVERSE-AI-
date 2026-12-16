"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { categoryPhoto } from "@/components/CommodityImage";
import { ArrowRight } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AG_CATEGORIES } from "@/lib/constants";
import type { CategoryOut } from "@/lib/types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

export default function CategoriesPage() {
  const [categories, setCategories] = useState<CategoryOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    apiFetch<CategoryOut[] | { items: CategoryOut[] }>("/categories", { auth: false })
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res) ? res : res.items || [];
        setCategories(list);
      })
      .catch((err) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const merged = AG_CATEGORIES.map((local) => {
    const remote = categories.find((c) => c.slug === local.slug);
    return {
      ...local,
      name: remote?.name || local.name,
      description: remote?.description,
      allowedUnits: remote?.allowed_units || local.allowedUnits,
      hsPrefixes: remote?.hs_prefixes || local.hsPrefixes,
      sampleHsCodes: remote?.sample_hs_codes || local.sampleHsCodes,
    };
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="mb-6">
        <h1 className="text-2xl font-semibold text-ink sm:text-3xl">
          Agricultural categories
        </h1>
        <p className="mt-2 max-w-3xl text-sm text-muted">
          Browse 10 commodity categories or select a sample HS code to find matching listings.
        </p>
      </div>

      {error ? (
        <div className="mb-6">
          <ErrorBanner error={error} />
        </div>
      ) : null}

      {loading ? (
        <LoadingSkeleton rows={3} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {merged.map((cat) => (
            <article key={cat.slug} className="panel flex flex-col justify-between p-5">
              <div>
                {categoryPhoto[cat.slug] && (
                  <div className="category-photo">
                    <Image
                      src={`/commodity-${categoryPhoto[cat.slug]}.webp`}
                      alt={`Illustrative produce for ${cat.name}`}
                      width={418}
                      height={418}
                      sizes="(max-width: 640px) 100vw, 33vw"
                    />
                  </div>
                )}
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-lg font-semibold text-ink">{cat.name}</h2>
                </div>
                <p className="mt-2 text-xs text-muted">
                  <strong className="text-ink">HS headings:</strong>{" "}
                  <span className="font-mono text-warning">{cat.hsPrefixes.join(", ")}</span>
                </p>
                <p className="mt-1.5 text-xs text-muted">
                  {cat.description || cat.examples}
                </p>

                {/* Clickable Sample HS Codes */}
                <div className="mt-3">
                  <p className="mb-1 text-[11px] font-semibold text-ink">
                    Sample HS Codes (click to filter products):
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {cat.sampleHsCodes.map((code) => (
                      <Link
                        key={code}
                        href={`/products?hs_code=${encodeURIComponent(code)}`}
                        className="rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 font-mono text-[11px] font-semibold text-warning hover:bg-[#f59e0b]/22"
                      >
                        HS {code}
                      </Link>
                    ))}
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {cat.allowedUnits.map((u) => (
                    <span
                      key={u}
                      className="rounded border border-line bg-canvas px-2 py-0.5 text-[11px] text-muted"
                    >
                      {u}
                    </span>
                  ))}
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
                <Link
                  href={`/products?category=${cat.slug}`}
                  className="inline-flex min-h-[36px] items-center gap-1.5 text-xs font-semibold text-brand hover:text-brand hover:underline"
                >
                  Browse {cat.name}
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
                <Link
                  href={`/rfqs?category=${cat.slug}`}
                  className="inline-flex min-h-[36px] items-center text-xs font-medium text-warning hover:underline"
                >
                  Buying Leads →
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
