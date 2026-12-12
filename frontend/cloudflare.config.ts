import { bindings, defineConfig, defineWorker } from "cf/config";

export default defineConfig({
  accountId: "65cbd7fcb3d33d3fbc48277227725c44",
  worker: defineWorker({
    // This config is staging-only. Production has no deploy target here.
    name: "frontend-staging",
    entrypoint: "vinext/server/fetch-handler",
    compatibilityDate: "2026-12-09",
    assets: {
      htmlHandling: "none",
      notFoundHandling: "none",
      runWorkerFirst: ["/*", "!/_next/static/*", "!/*/_next/static/*"],
    },
    env: {
      ASSETS: bindings.assets(),
    },
  }),
});
