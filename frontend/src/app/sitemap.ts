import type { MetadataRoute } from "next";
import { indexingEnabled, publicPaths, siteOrigin } from "@/lib/seo";
import { locales } from "@/lib/i18n";

export default function sitemap(): MetadataRoute.Sitemap {
  const origin = siteOrigin();
  return indexingEnabled() && origin ? [...publicPaths, ...locales.map(l => `/language/${l}`)]
    .map(path => ({ url: new URL(path, origin).toString() })) : [];
}
