# Local preview audit

## Homepage errors

The production-mode Next.js preview was built with a proxy configured only for development. Requests to `/api/v1/products`, `/api/v1/companies` and `/api/v1/rfqs/public` returned 404 from Next.js while FastAPI returned 200 directly.

The preview script now explicitly enables a loopback-only proxy at build time. Regular deployment builds leave it disabled. The script also checks API health through the frontend before reporting the preview ready.

## Local verification

- Rebuilt the Next.js production preview and verified health, product, supplier and public RFQ JSON responses through port 3001.
- Chromium visited 60 routes, including sampled public detail pages and language and solution pages. No HTTP errors or uncaught page exceptions were observed. The signed-out admin quality page displayed its expected access warning.
- Checked horizontal overflow at 375, 390, 768 and 1440 pixels. Toggled the homepage demo-data filter at 390 and 1440 pixels.
- Frontend lint, TypeScript, authentication tests and production build passed.
- The isolated PostgreSQL backend suite passed 416 tests, with 3 skipped and 11 warnings.

Run `node live-local-audit.cjs` from `tests/e2e` with the preview running. The JSON report is written to `tmp/preview/live-audit.json`.

## Scope

The browser audit is read-only and signed out. It samples dynamic pages and does not verify authenticated workflows, real provider calls, external integrations or production infrastructure. An access warning on an admin page is expected for a signed-out visitor.
