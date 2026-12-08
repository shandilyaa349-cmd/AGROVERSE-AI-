import React from "react";
import Link from "next/link";
import { TRADE_DISCLAIMER } from "@/lib/constants";

export function Footer() {
  return (
    <footer className="mt-auto border-t border-[#303830] bg-[#101311] text-sm text-slate-400">
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <div className="mb-7 border-l-2 border-amber-500 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
          <strong className="font-semibold text-[#f59e0b]">Platform scope</strong>{" "}
          {TRADE_DISCLAIMER}
        </div>
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <p className="font-semibold text-white">AGROVERSE AI</p>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Agricultural sourcing for India-first exporters and global bulk buyers.
            </p>
          </div>
          <div>
            <p className="font-semibold text-white">Marketplace</p>
            <ul className="mt-2 space-y-1 text-xs">
              <li><Link href="/categories" className="hover:text-[#00d084]">Agricultural Categories</Link></li>
              <li><Link href="/products" className="hover:text-[#00d084]">Product Search & CSV</Link></li>
              <li><Link href="/suppliers" className="hover:text-[#00d084]">Supplier Finder</Link></li>
              <li><Link href="/buyers" className="hover:text-[#00d084]">Buyer Finder</Link></li>
            </ul>
          </div>
          <div>
            <p className="font-semibold text-white">Trade & Compliance</p>
            <ul className="mt-2 space-y-1 text-xs">
              <li><Link href="/rfqs" className="hover:text-[#00d084]">RFQ & Quotations</Link></li>
              <li><Link href="/orders" className="hover:text-[#00d084]">Orders & Shipments</Link></li>
              <li><Link href="/verification" className="hover:text-[#00d084]">IEC / GSTIN / APEDA</Link></li>
              <li><Link href="/trade-intelligence" className="hover:text-[#00d084]">Trade Intelligence</Link></li>
            </ul>
          </div>
          <div>
            <p className="font-semibold text-white">Governance & Privacy</p>
            <ul className="mt-2 space-y-1 text-xs">
              <li><Link href="/privacy" className="hover:text-[#00d084]">Privacy & Data Export/Deletion</Link></li>
              <li><Link href="/auth/recovery" className="hover:text-[#00d084]">Account Recovery</Link></li>
              <li><Link href="/offline" className="hover:text-[#00d084]">Offline PWA Shell</Link></li>
            </ul>
          </div>
        </div>
        <div className="mt-6 border-t border-[#25334d] pt-4 text-xs text-slate-500">
          AGROVERSE AI — Agriculture-Only B2B Bulk Trade Platform. Demo records are explicitly marked with a DEMO badge.
        </div>
      </div>
    </footer>
  );
}
