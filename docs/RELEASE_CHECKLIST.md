# AGROVERSE AI — Final Release Checklist

- [x] 456 OpenAPI paths & Postman collection exported
- [x] Standalone Python & TypeScript SDKs generated & checked
- [x] Alembic migrations applied through `k5e6f7a8b9c0 (head)`
- [x] SQL query optimization + TTL caching benchmarked (P50/P95/P99)
- [x] Next.js production build (`69/69` routes) & `next start` E2E verified
- [x] Mobile TypeScript `tsc --noEmit` passing (`exit 0`)
- [x] SSRF, RLS, formula-safe CSV/XLSX, and opt-in CRM safeguards verified
- [ ] Configure optional operator registry API keys (Companies House, MCA, APEDA, OpenCorporates)
- [ ] Deploy remote HTTPS staging (`docker-compose.yml` + Redis + scheduled `pg_dump`)
- [ ] Build signed Android APK/AAB via Expo EAS or CI with JDK 17 + Android SDK
