"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { OrderOut, PaginatedResponse, QuoteOut, RFQOut } from "@/lib/types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

type Activity = { id: string; title: string; status: string; date?: string; href: string; demo?: boolean; kind: string };

async function allPages<T>(path: string): Promise<T[]> {
  const rows: T[] = [];
  for (let page = 1; ; page++) {
    const result = await apiFetch<PaginatedResponse<T>>(path + "&page=" + page + "&page_size=100");
    rows.push(...result.items);
    if (!result.items.length || rows.length >= result.total) return rows;
  }
}

export function TradeActivityPanel() {
  const { canBuy, canSupply } = useAuth();
  const [items, setItems] = useState<Activity[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true); setError(null);
      try {
        const [rfqs, quotes, orders] = await Promise.all([
          canBuy ? allPages<RFQOut>("/rfqs?scope=owned") : Promise.resolve([]),
          allPages<QuoteOut>("/quotes?scope=" + (canBuy && !canSupply ? "received" : "submitted")),
          apiFetch<OrderOut[]>("/orders"),
        ]);
        const received = canBuy && canSupply ? await allPages<QuoteOut>("/quotes?scope=received") : [];
        const unique = [...new Map([...quotes, ...received].map(q => [q.id, q])).values()];
        if (active) setItems([
          ...rfqs.filter(r => ["open", "quoted", "negotiating"].includes(r.status)).map(r => ({
            id: r.id, title: r.title, status: r.status, date: r.created_at, href: "/rfqs/" + r.id, demo: r.is_demo, kind: "RFQs",
          })),
          ...unique.filter(q => ["submitted", "under_review"].includes(q.status)).map(q => ({
            id: q.id, title: q.rfq_title || "Quotation", status: q.status, date: q.created_at,
            href: "/rfqs/" + q.rfq_id, demo: q.is_demo, kind: "Pending quotations",
          })),
          ...orders.filter(o => !["cancelled"].includes(o.status)).map(o => ({
            id: o.id, title: o.order_number + " · " + o.product_title, status: o.status,
            date: o.created_at, href: "/orders/" + o.id, demo: o.is_demo, kind: "Orders",
          })),
        ]);
      } catch (e) { if (active) setError(e); } finally { if (active) setLoading(false); }
    }
    void load();
    return () => { active = false; };
  }, [canBuy, canSupply, attempt]);
  const filtered = items.filter(i => (!status || i.status === status) &&
    (!from || (i.date && i.date.slice(0, 10) >= from)) && (!to || (i.date && i.date.slice(0, 10) <= to)));
  return <section className="panel mt-6 p-4 sm:p-6" aria-label="Trade activity">
    <h2 className="text-xl font-semibold text-brand">Trade activity</h2>
    <p className="mt-1 text-sm text-muted">Active requests, pending quotations and order records for your organization.</p>
    <div className="mt-4 grid gap-3 sm:grid-cols-3">
      {["RFQs", "Pending quotations", "Orders"].map(kind => <div key={kind} className="rounded-lg border border-line bg-canvas p-3">
        <p className="text-sm">{kind}</p><strong className="text-2xl text-brand">{loading || error ? "—" : filtered.filter(i => i.kind === kind).length}</strong>
      </div>)}
    </div>
    <div className="mt-4 grid gap-3 sm:grid-cols-3">
      <label className="text-sm">Status<select className="input-dark" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option>{[...new Set(items.map(i => i.status))].sort().map(s => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
      </select></label>
      <label className="text-sm">Created from<input className="input-dark" type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
      <label className="text-sm">Created through<input className="input-dark" type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
    </div>
    {error ? <ErrorBanner error={error} onRetry={() => setAttempt(n => n + 1)} /> : loading ? <LoadingSkeleton rows={2} /> :
      !filtered.length ? <p className="mt-4 text-sm">No trade activity matches these filters.</p> :
      <ul className="mt-4 max-h-72 space-y-2 overflow-auto">{filtered.map(i => <li key={i.kind + i.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-2 text-sm">
        <Link href={i.href} className="font-medium text-brand hover:underline">{i.title}</Link>
        <span>{i.kind} · {i.status.replaceAll("_", " ")}{i.demo ? " · Demo" : ""}</span>
      </li>)}</ul>}
  </section>;
}
