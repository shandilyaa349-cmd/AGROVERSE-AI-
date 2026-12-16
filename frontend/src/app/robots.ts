import type { MetadataRoute } from "next";
import { indexingEnabled, siteOrigin } from "@/lib/seo";

export default function robots(): MetadataRoute.Robots {
  if (!indexingEnabled()) return { rules: { userAgent: "*", disallow: "/" } };
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/auth/", "/dashboard", "/onboarding", "/ask", "/rfqs", "/orders", "/settings", "/shortlist", "/admin", "/approvals", "/verification", "/inquiries", "/notifications", "/outreach", "/privacy$", "/privacy/", "/trade-intelligence"] },
    sitemap: `${siteOrigin()}/sitemap.xml`,
  };
}
