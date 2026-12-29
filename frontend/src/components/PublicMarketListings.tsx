"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import { ArrowUpRight } from "lucide-react";
import { apiFetch } from "@/lib/api";

type Source = { supplier: string; source_url: string; checked_at: string };
type Product = Source & { product: string; price: string; currency: string; unit: string; moq: string; basis: string };
type Notice = { title: string; source_url: string; published_on: string; deadline: string; checked_at: string; source: string };
type Preview = { suppliers: Source[]; products: Product[]; notices: Notice[]; status: "checked" | "refreshing" | "disabled" | "partial" | "unavailable" };

function isPreview(value: unknown): value is Preview {
  if (!value || typeof value !== "object") return false;
  const preview = value as Record<string, unknown>;
  const hasFields = (item: unknown, fields: string[]) => !!item && typeof item === "object" &&
    fields.every(field => typeof (item as Record<string, unknown>)[field] === "string");
  return ["checked", "refreshing", "disabled", "partial", "unavailable"].includes(String(preview.status)) &&
    Array.isArray(preview.suppliers) && preview.suppliers.every(item => hasFields(item, ["supplier", "source_url", "checked_at"])) &&
    Array.isArray(preview.products) && preview.products.every(item => hasFields(item, ["supplier", "source_url", "checked_at", "product", "price", "currency", "unit", "moq", "basis"])) &&
    Array.isArray(preview.notices) && preview.notices.every(item => hasFields(item, ["title", "source_url", "published_on", "deadline", "checked_at", "source"]));
}

export function usePublicMarketPreview(enabled = true) {
  const [data, setData] = useState<Preview | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const result = await apiFetch<unknown>("/marketplace/public-discovery", {
          auth: false, credentials: "omit", signal: controller.signal, timeoutMs: 65000,
        });
        if (controller.signal.aborted) return;
        if (!isPreview(result)) throw new Error("Invalid public market preview");
        setData(result);
        setFailed(false);
        timer = setTimeout(load, result.status === "refreshing" ? 3000 : 900000);
      } catch {
        if (controller.signal.aborted) return;
        setFailed(true);
        timer = setTimeout(load, 60000);
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [enabled]);
  return { data, failed };
}

function safeLink(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && !parsed.username && !parsed.password ? parsed.href : undefined;
  } catch { return undefined; }
}

function checked(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unknown" : date.toLocaleString();
}

export function PublicMarketListings({ kind, data }: { kind: "notices" | "suppliers" | "products"; data: Preview }) {
  const items = data[kind];
  if (!items.length) return null;
  return <div className="mt-4">
    <p className="mb-3 text-xs text-muted">External public sources · independently checked · not AGROVERSE listings</p>
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item, index) => <article className="panel flex flex-col gap-2 p-4" key={`${item.source_url}-${index}`}>
        {kind === "products" && <figure className="space-y-1"><Image src="/thumbs/commodity-rice.webp" alt="" width={384} height={384}
          className="aspect-[4/3] w-full rounded-[var(--radius-control)] bg-elevated object-cover object-center" unoptimized />
          <figcaption className="text-xs text-muted">Illustrative rice image</figcaption></figure>}
        {"title" in item ? <>
          <span className="text-xs font-semibold text-brand">Public procurement · {item.source}</span>
          <h3 className="font-semibold text-ink">{item.title}</h3>
          <p className="text-xs text-muted">Published {item.published_on} · Deadline {item.deadline}</p>
        </> : <>
          <span className="text-xs font-semibold text-brand">{kind === "products" ? "Public price page" : "External supplier"}</span>
          <h3 className="font-semibold text-ink">{"product" in item ? item.product : item.supplier}</h3>
          {"product" in item && <><p className="text-sm text-muted">{item.supplier}</p>
            <p className="text-sm text-ink">{item.price} · {item.currency} · {item.unit}</p>
            <p className="text-xs text-muted">{item.basis} · MOQ {item.moq}. Indicative; confirm with supplier.</p></>}
        </>}
        <p className="text-xs text-muted">Checked {checked(item.checked_at)}</p>
        {safeLink(item.source_url) && <a href={safeLink(item.source_url)} target="_blank" rel="noopener noreferrer"
          className="mt-auto inline-flex items-center gap-1 text-sm font-semibold text-brand underline">Open original source <ArrowUpRight className="h-4 w-4" aria-hidden="true" /></a>}
      </article>)}
    </div>
  </div>;
}
