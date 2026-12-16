"use client";

import React, { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import type { HsSuggestionOut } from "@/lib/types";

export function mapHsToCategorySlug(hsCode?: string | null): string | undefined {
  const digits = (hsCode || "").replace(/\D/g, "");
  if (digits.length < 2) return undefined;
  if (digits.startsWith("1006")) return "rice";
  if (digits.startsWith("10")) return "grains";
  if (digits.startsWith("0713")) return "pulses";
  if (digits.startsWith("07")) return "vegetables";
  if (digits.startsWith("0801") || digits.startsWith("0802")) return "nuts";
  if (digits.startsWith("08")) return "fruits";
  if (/^090[4-9]|^0910/.test(digits)) return "spices";
  if (digits.startsWith("1209")) return "seeds";
  if (/^120[1-8]/.test(digits)) return "oilseeds";
  if (/^(06|0901|0902|0903|11|1211|13|14|17|18|52)/.test(digits)) {
    return "other_agricultural_produce";
  }
  return undefined;
}

export function HsSuggestInput({
  id,
  value,
  onChange,
  onSelectSuggestion,
  placeholder = "e.g. 100630 or type 'turmeric'",
  required = false,
  className = "input-dark font-mono",
  ariaLabel = "HS Code",
}: {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  onSelectSuggestion?: (suggestion: HsSuggestionOut & { mappedCategory?: string }) => void;
  placeholder?: string;
  required?: boolean;
  className?: string;
  ariaLabel?: string;
}) {
  const [lookup, setLookup] = useState("");
  const [suggestions, setSuggestions] = useState<HsSuggestionOut[]>([]);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const query = lookup.trim();
    if (query.length < 2) {
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      apiFetch<HsSuggestionOut[]>(
        `/trade-ai/taxonomy/suggest-hs${buildQueryString({ q: query, limit: 6 })}`,
        { auth: false, signal: controller.signal }
      )
        .then((res) => {
          if (!controller.signal.aborted && Array.isArray(res)) {
            setSuggestions(res);
            setOpen(res.length > 0);
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setSuggestions([]);
          }
        });
    }, 220);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [lookup]);

  useEffect(() => {
    const onOutsideClick = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutsideClick);
    return () => document.removeEventListener("mousedown", onOutsideClick);
  }, []);

  return (
    <div ref={containerRef} className="relative">
      <div className="relative">
        <input
          id={id}
          type="text"
          required={required}
          aria-label={ariaLabel}
          value={value}
          onChange={(e) => {
            const next = e.target.value;
            onChange(next);
            setLookup(next);
            if (next.trim().length < 2) {
              setSuggestions([]);
              setOpen(false);
            }
          }}
          onFocus={() => {
            if (suggestions.length > 0) setOpen(true);
          }}
          placeholder={placeholder}
          className={className}
          autoComplete="off"
        />
        <Sparkles
          className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-warning"
          aria-hidden="true"
        />
      </div>

      {open && suggestions.length > 0 && (
        <ul
          role="listbox"
          aria-label="HS code suggestions"
          className="absolute left-0 right-0 z-40 mt-1 max-h-56 overflow-y-auto rounded-lg border border-line bg-paper py-1 shadow-2xl"
        >
          {suggestions.map((item) => (
            <li key={`${item.hs_code}-${item.description}`}>
              <button
                type="button"
                onClick={() => {
                  onChange(item.hs_code);
                  onSelectSuggestion?.({
                    ...item,
                    mappedCategory: mapHsToCategorySlug(item.hs_code),
                  });
                  setOpen(false);
                }}
                className="flex w-full items-start justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-elevated"
              >
                <span className="min-w-0 flex-1 text-ink">
                  <span className="font-semibold text-brand">{item.description}</span>
                  {item.keyword ? (
                    <span className="ml-1.5 text-[11px] text-muted">({item.keyword})</span>
                  ) : null}
                </span>
                <span className="shrink-0 rounded border border-[#00d084]/35 bg-[#00d084]/12 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-brand">
                  {item.hs_code}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
