"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Sprout, ArrowRight } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AG_CATEGORIES } from "@/lib/constants";
import type { CategoryOut } from "@/lib/types";
import { ErrorBanner } from "@/components/StateFeedback";

export default function CategoriesPage() {
  const [categories, setCategories] = useState<CategoryOut[]>([]);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    apiFetch<CategoryOut[] | { items: CategoryOut[] }>("/categories", { auth: false })
      .then((res) => {
        const list = Array.isArray(res) ? res : res.items || [];
        setCategories(list);
      })
      .catch((err) => setError(err));
  }, []);

  const merged = AG_CATEGORIES.map((local) => {
    const remote = categories.find((c) => c.slug === local.slug);
    return {
      ...local,
      name: remote?.name || local.name,
      allowedUnits: remote?.allowed_units || local.allowedUnits,
      hsPrefixes: remote?.hs_prefixes || local.hsPrefixes,
    };
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="mb-6">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#00d084]">
          <Sprout className="h-4 w-4" aria-hidden="true" />
          Strict Agriculture-Only Taxonomy
        </span>
        <h1 className="mt-1 text-2xl font-bold text-white sm:text-3xl">
          Canonical Agricultural Categories & HS Mapping
        </h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-300">
          Every listing, RFQ, and trade observation on AGROVERSE AI must belong to one of these 10 lawful agricultural categories and matching HS chapters. Unrelated industrial or prohibited goods are rejected server-side.
        </p>
      </div>

      {error ? <div className="mb-6"><ErrorBanner error={error} /></div> : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {merged.map((cat) => (
          <article key={cat.slug} className="panel flex flex-col justify-between p-5">
            <div>
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-lg font-semibold text-white">{cat.name}</h2>
                <span className="rounded bg-[#0a0f1e] px-2 py-0.5 font-mono text-xs text-[#00d084]">
                  {cat.slug}
                </span>
              </div>
              <p className="mt-2 text-xs text-slate-300">
                <strong className="text-slate-200">Allowed HS Prefixes:</strong>{" "}
                <span className="font-mono text-[#f59e0b]">{cat.hsPrefixes.join(", ")}</span>
              </p>
              <p className="mt-1.5 text-xs text-slate-400">{cat.examples}</p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {cat.allowedUnits.map((u) => (
                  <span
                    key={u}
                    className="rounded border border-[#25334d] bg-[#0a0f1e] px-2 py-0.5 text-[11px] text-slate-300"
                  >
                    {u}
                  </span>
                ))}
              </div>
            </div>
            <div className="mt-4 border-t border-[#25334d] pt-3">
              <Link
                href={`/products?category=${cat.slug}`}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#00d084] hover:underline"
              >
                Browse {cat.name}
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
