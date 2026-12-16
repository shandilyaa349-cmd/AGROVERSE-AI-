import type { Metadata } from "next";

// Indexing is an explicit build-time production opt-in. Preview builds stay private to search.
export function siteOrigin(): string | undefined {
  const value = process.env.NEXT_PUBLIC_SITE_URL;
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash ||
      !url.hostname.includes(".") || /(^|\.)(localhost|test|invalid|example)$/.test(url.hostname) ||
      /(^|\.)example\.(com|org|net)$/.test(url.hostname) ||
      /^(\d+\.){3}\d+$/.test(url.hostname)) return undefined;
    return url.origin;
  } catch { return undefined; }
}

export function indexingEnabled(): boolean {
  return process.env.NEXT_PUBLIC_DEPLOYMENT_ENV === "production" &&
    process.env.NEXT_PUBLIC_SEARCH_INDEXING === "enabled" && Boolean(siteOrigin());
}

export const privateRobots = { index: false, follow: false } as const;

export function publicMetadata(path: string, title: string, description: string): Metadata {
  const origin = siteOrigin();
  const url = origin ? new URL(path, origin).toString() : undefined;
  return {
    title, description,
    robots: indexingEnabled() ? { index: true, follow: true } : privateRobots,
    ...(url ? { alternates: { canonical: url } } : {}),
    openGraph: { title, description, type: "website", siteName: "AGROVERSE AI", ...(url ? { url } : {}),
      ...(origin ? { images: [{ url: `${origin}/brand/social-preview.jpg`, width: 1200, height: 630,
        alt: "AGROVERSE AI agricultural trade intelligence and sourcing brand card" }] } : {}) },
  };
}

export const publicPaths = ["/", "/about", "/features", "/solutions/buyers", "/solutions/suppliers", "/solutions/trade-intelligence", "/faq", "/help", "/contact", "/privacy-policy", "/account-deletion", "/categories", "/products", "/suppliers", "/buyers"];

export async function listingMetadata(kind: "products" | "companies", id: string): Promise<Metadata> {
  const fallback: Metadata = { title: "Listing | AGROVERSE AI", robots: privateRobots, alternates: { canonical: null } };
  if (!indexingEnabled() || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) return fallback;
  const api = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "");
  if (!api || !api.startsWith("https://")) return fallback;
  try {
    const response = await fetch(`${api}/${kind}/${id}`, { signal: AbortSignal.timeout(3000), cache: "no-store" });
    if (!response.ok) return fallback;
    const record: { is_demo?: boolean; title?: string; display_name?: string; description?: string; moderation_status?: string } = await response.json();
    const name = kind === "products" ? record.title : record.display_name;
    if (record.is_demo !== false || !name || record.moderation_status !== "approved") return fallback;
    const description = (record.description || `Explore ${name} on the AGROVERSE AI agricultural marketplace.`).slice(0, 155);
    return publicMetadata(`/${kind}/${id}`, `${name} | AGROVERSE AI`, description);
  } catch { return fallback; }
}
