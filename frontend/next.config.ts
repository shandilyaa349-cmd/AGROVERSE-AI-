import type { NextConfig } from "next";

function localPreviewApi(): string | undefined {
  if (process.env.NODE_ENV !== "development" && process.env.AGROVERSE_LOCAL_PREVIEW_PROXY !== "true") return undefined;
  const target = process.env.LOCAL_API_PROXY_TARGET;
  if (!target) return undefined;
  const url = new URL(target);
  if (url.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) ||
      url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("LOCAL_API_PROXY_TARGET must be a loopback HTTP origin.");
  }
  return url.origin;
}

const nextConfig: NextConfig = {
  distDir: process.env.ASK_QA_BUILD_DIR || ".next",
  typescript: { tsconfigPath: process.env.ASK_QA_TSCONFIG || "tsconfig.json" },
  // Keep the local marketplace preview free of the framework indicator.
  devIndicators: false,
  async headers() {
    const isProductionIndexable =
      process.env.NEXT_PUBLIC_DEPLOYMENT_ENV === "production" &&
      process.env.NEXT_PUBLIC_SEARCH_INDEXING === "enabled";
    const securityHeaders = [
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'" },
    ];
    if (!isProductionIndexable) {
      // Independent of NODE_ENV (hosting providers set NODE_ENV=production on preview builds).
      securityHeaders.push({ key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" });
    }
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  async rewrites() {
    // Production-mode local previews explicitly opt in. Deployment builds do not.
    const localApi = localPreviewApi();
    return localApi ? [{ source: "/api/:path*", destination: `${localApi}/api/:path*` }] : [];
  },
  // Playwright and local browser verification use the loopback IP. Allow the
  // dev client/HMR resources to hydrate correctly from that origin.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
