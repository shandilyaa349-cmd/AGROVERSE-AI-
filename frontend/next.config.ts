import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Playwright and local browser verification use the loopback IP. Allow the
  // dev client/HMR resources to hydrate correctly from that origin.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  images: {
    unoptimized: true,
  },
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
