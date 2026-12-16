import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  distDir: process.env.ASK_QA_BUILD_DIR || ".next",
  typescript: { tsconfigPath: process.env.ASK_QA_TSCONFIG || "tsconfig.json" },
  // Keep the local marketplace preview free of the framework indicator.
  devIndicators: false,
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'" },
      ],
    }];
  },
  async rewrites() {
    // The loopback proxy is a development convenience. Never forward credentials
    // to it in a production or staging build.
    const localApi = process.env.NODE_ENV === "development" ? process.env.LOCAL_API_PROXY_TARGET : undefined;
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
