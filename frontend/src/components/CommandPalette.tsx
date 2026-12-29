"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Search } from "lucide-react";

interface PaletteItem {
  label: string;
  description: string;
  href: string;
  keywords: string;
}

const ITEMS: PaletteItem[] = [
  { label: "Products", description: "Search agricultural commodities & HS codes", href: "/products", keywords: "catalog listings rice wheat spices" },
  { label: "Suppliers", description: "Browse verified and self-declared exporters", href: "/suppliers", keywords: "exporters sellers companies" },
  { label: "Buyers", description: "Browse importing organizations", href: "/buyers", keywords: "importers buyers companies" },
  { label: "RFQs & Quotes", description: "Post bulk requests and compare quotes", href: "/rfqs", keywords: "request quotation bulk" },
  { label: "Orders", description: "Track agreed orders & shipment milestones", href: "/orders", keywords: "shipments delivery" },
  { label: "ASK AI", description: "Trade intelligence & evidence research", href: "/ask", keywords: "ai research assistant copilot" },
  { label: "Trade Intelligence", description: "Corridors, data sources & market signals", href: "/trade-intelligence", keywords: "comtrade faostat apeda" },
  { label: "Verification", description: "IEC, GSTIN & APEDA e-RCMC status", href: "/verification", keywords: "kyc badge documents" },
  { label: "Dashboard", description: "Manage listings, inquiries & team", href: "/dashboard", keywords: "home workspace manage" },
  { label: "Settings", description: "AI providers, billing & preferences", href: "/settings", keywords: "account api keys" },
  { label: "System Status", description: "Live API, database & cache health", href: "/status", keywords: "uptime health monitor" },
];

export function CommandPalette() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ITEMS;
    return ITEMS.filter((item) =>
      `${item.label} ${item.description} ${item.keywords}`.toLowerCase().includes(q)
    );
  }, [query]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((prev) => {
          if (!prev) {
            previousFocusRef.current = document.activeElement as HTMLElement | null;
            setQuery("");
            setActiveIndex(0);
          }
          return !prev;
        });
      } else if (event.key === "Escape" && open) {
        event.preventDefault();
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  useEffect(() => {
    if (open) {
      requestAnimationFrame(() => inputRef.current?.focus());
    } else if (previousFocusRef.current) {
      previousFocusRef.current.focus();
      previousFocusRef.current = null;
    }
  }, [open]);

  if (!open) return null;

  const navigate = (href: string) => {
    setOpen(false);
    router.push(href);
  };

  const hasCustomSearch = query.trim().length > 1;
  const totalItems = filtered.length + (hasCustomSearch ? 1 : 0);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/45 px-4 pt-[12vh]"
      role="dialog"
      aria-modal="true"
      aria-label="Quick navigation"
      onClick={() => setOpen(false)}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-paper shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-line px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={(e) => {
              if (totalItems === 0) return;
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIndex((prev) => (prev + 1) % totalItems);
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIndex((prev) => (prev - 1 + totalItems) % totalItems);
              } else if (e.key === "Enter") {
                e.preventDefault();
                if (activeIndex < filtered.length) {
                  navigate(filtered[activeIndex].href);
                } else if (hasCustomSearch) {
                  navigate(`/products?q=${encodeURIComponent(query.trim())}`);
                }
              }
            }}
            placeholder="Jump to a page or search products…"
            className="w-full bg-transparent text-sm text-ink outline-none placeholder:text-muted"
          />
          <kbd className="rounded border border-line px-1.5 py-0.5 text-[11px] text-muted">Esc</kbd>
        </div>

        <ul className="max-h-80 overflow-y-auto p-2" role="listbox">
          {filtered.map((item, idx) => (
            <li key={item.href} role="option" aria-selected={activeIndex === idx}>
              <button
                type="button"
                onClick={() => navigate(item.href)}
                onMouseEnter={() => setActiveIndex(idx)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-start text-sm ${
                  activeIndex === idx ? "bg-brand/10 text-ink" : "text-ink hover:bg-canvas"
                }`}
              >
                <span>
                  <span className="font-medium">{item.label}</span>
                  <span className="ms-2 text-xs text-muted">{item.description}</span>
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
              </button>
            </li>
          ))}
          {hasCustomSearch && (
            <li role="option" aria-selected={activeIndex === filtered.length}>
              <button
                type="button"
                onClick={() => navigate(`/products?q=${encodeURIComponent(query.trim())}`)}
                onMouseEnter={() => setActiveIndex(filtered.length)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-start text-sm ${
                  activeIndex === filtered.length ? "bg-brand/10 text-ink" : "text-ink hover:bg-canvas"
                }`}
              >
                <span>
                  Search products for <strong className="font-semibold">&ldquo;{query.trim()}&rdquo;</strong>
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
              </button>
            </li>
          )}
          {totalItems === 0 && (
            <li className="px-3 py-6 text-center text-sm text-muted">No matching pages found.</li>
          )}
        </ul>
      </div>
    </div>
  );
}
