# FINAL Deployment & Google Play Store Readiness Package

## Verdict
- **Local Release Candidate:** **`GO`** (`1,299 passed, 0 failed, 13 skipped`, `456` OpenAPI paths, `2,269` companies reported in UI, `478` emails, `852` websites, `1,321` phones, `2,619` evidence rows, `48.39 ms` P50 company search, production-mode `next start` E2E passed).
- **Live Cloudflare Resources (Verified Connected as `shandilyaa349@gmail.com`):**
  - **Backend API Worker (LIVE):** `https://agroverse-api.shandilyaa349.workers.dev/health` → **`HTTP 200`** (last deployed `2026-12-28`; `/api/v1/health/ready` → `404` pending redeploy)
  - **Frontend Worker (LIVE, pre-Phase 1–10):** `https://frontend.shandilyaa349.workers.dev/` → **`HTTP 200`** (last deployed `2026-12-11`; `/company-intelligence` → `404` pending redeploy)
  - **Pages Staging (`frontend-staging`):** `https://frontend-staging-5a4.pages.dev/` → **`HTTP 522`**
  - **Hyperdrive (`agroverse-db`):** `d31718ee3ad34bc4998d111de6b6b18c` → Neon (`ep-late-math-amjrq239-pooler.c-5.us-east-1.aws.neon.tech`)
  - **R2 Storage:** Not enabled (`code 10042` — enable in Cloudflare Dashboard before enabling `STORAGE_BACKEND=r2`)
- **Installable Android APK / Signed AAB:** **`NOT BUILT LOCALLY`** — `java`, Android SDK, Gradle, ADB, and `eas` are absent on this Windows host. Use `.github/workflows/android-eas.yml` or Expo EAS cloud build below.

### Safe Redeploy Commands (Cloudflare Workers — Run Only When Ready)
```powershell
# 1. Apply Alembic migrations (up to k5e6f7a8b9c0) against the Neon staging/prod branch before deploying backend
# 2. Deploy backend Worker (keep secrets in Wrangler secrets, never in git)
Set-Location "d:\AGO AI\Aggro-AI\backend"
npx.cmd wrangler deploy --config wrangler.jsonc

# 3. Rebuild & deploy frontend Worker (note: DuckDB is NOT supported in Cloudflare Python Workers; run Overture sync off-worker against Postgres)
Set-Location "d:\AGO AI\Aggro-AI\frontend"
npx.cmd wrangler deploy
```

---

## 1. Exact Existing Infrastructure Inventory
- **Git remotes:**
  - `origin`: `https://github.com/Aman678317/Aggro-AI`
  - `destination`: `https://github.com/shandilyaa349-cmd/AGROVERSE-AI-.git`
- **CI workflows:** `.github/workflows/ci.yml` + new `.github/workflows/android-eas.yml`
- **Container topology:** `docker-compose.yml` (`pgvector/pgvector:pg16`, backend FastAPI, frontend Next.js, optional Redis/Ollama)
- **Mobile config:** `mobile/app.config.js` & `mobile/eas.json` (already Play-Store-ready)

---

## 2. Production Deployment Commands (Run on Target VPS / Cloud Host)
```bash
# 1. Copy environment template and populate real secrets (JWT_SECRET_KEY, DB passwords, optional API keys)
cp .env.production.example .env

# 2. Launch PostgreSQL (pgvector), Redis, FastAPI backend, and Next.js frontend
docker compose -f docker-compose.production.yml up -d --build

# 3. Apply Alembic migrations (up to k5e6f7a8b9c0)
docker compose exec backend alembic upgrade head

# 4. Verify live health & readiness
curl -fsS https://api.<your-domain>/api/v1/health/ready
```
Reverse proxy (Caddy / Nginx / Cloudflare): route `/api/*` → FastAPI (`8001`/`8000`) and `/*` → Next.js (`3000`/`3001`) under HTTPS so auth cookies operate same-origin.

---

## 3. Scheduled PostgreSQL Backup & Isolated Restore Runbook
```bash
# Daily cron backup (02:00 UTC)
0 2 * * * pg_dump -Fc "$DATABASE_ADMIN_URL" > /backups/agroverse_$(date +\%Y\%m\%d).dump

# Safe isolated restore test (NEVER overwrite production DB!)
createdb agroverse_restore_qa
pg_restore --no-owner --dbname=agroverse_restore_qa /backups/agroverse_YYYYMMDD.dump
psql agroverse_restore_qa -c "SELECT count(*) FROM intel_companies; SELECT count(*) FROM intel_demand_signals;"
```
Note: Logical JSON snapshot verified locally at `backend/storage_data/backups/company_intel_backup_20261230_075545.json` (`812,194` bytes).

---

## 4. Android APK & Signed AAB Build (Play Store Ready)
| Field | Value |
|---|---|
| App Name | `AGROVERSE AI` |
| Package ID | `com.agroverse.mobile` |
| Version / Version Code | `0.1.0` / `1` |
| APK Profile | `preview` (`"buildType": "apk"`) |
| Signed AAB Profile | `production` (`"buildType": "app-bundle"`) |
| Privacy Policy Route | `/privacy-policy` |
| Account Deletion Route | `/account-deletion` |
| Icons & Splash | `mobile/assets/ios-icon.png`, `android-icon-foreground.png`, `splash-mark.png` |
| Blocked Sensitive Permissions | `CAMERA`, `RECORD_AUDIO`, `FINE/COARSE_LOCATION`, `READ/WRITE_EXTERNAL_STORAGE`, `SYSTEM_ALERT_WINDOW` (non-dev) |

### Trigger via GitHub Actions (`.github/workflows/android-eas.yml`)
1. Add GitHub repo secrets: `EXPO_TOKEN` and `EXPO_PUBLIC_API_ORIGIN` (`https://api.<your-domain>`).
2. Run **Actions → Android EAS Build (APK / AAB) → Run workflow** (`preview` for APK, `production` for signed AAB).

### Or Trigger Locally With EAS CLI
```powershell
npm.cmd install -g eas-cli
Set-Location "d:\AGO AI\Aggro-AI\mobile"
eas login
$env:EXPO_PUBLIC_API_ORIGIN="https://api.<your-domain>"
eas build --platform android --profile preview      # installable APK
eas build --platform android --profile production   # signed Play Store AAB
```

---

## 5. Free-First Cost Breakdown
| Layer | Free-First Option | Est. Monthly Cost |
|---|---|---:|
| External Data APIs (Overture, GLEIF, SEC EDGAR, UK OCDS, EU TED v3, UN Comtrade Preview, World Bank) | Keyless / Open License | **`$0/mo`** |
| Self-Hosted Staging VPS (4 vCPU / 8 GB RAM: Postgres+pgvector, Redis, FastAPI, Next.js) | Hetzner / Oracle Free / DigitalOcean | **`$0–$25/mo`** |
| Expo EAS Free Tier | Limited monthly Android cloud builds | **`$0/mo`** |
| Google Play Developer Account (one-time) | Required only for Play Store publishing | `$25 one-time` |
