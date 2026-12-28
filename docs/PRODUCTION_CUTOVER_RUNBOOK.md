# Production Cutover, Cloudflare R2 ACL & External Callbacks Runbook

> **Verification boundary:** These live infrastructure actions require your Cloudflare, Neon, Redis, Stripe, Resend, and Docker-host credentials. They are **NOT VERIFIED** from repository files alone.

## 1. Replace the Legacy `APP_ENV=development` Worker

The legacy endpoint `https://agroverse-api.shandilyaa349.workers.dev` currently reports `"environment": "development"` (and `backend/wrangler.jsonc` retains a placeholder `HYPERDRIVE_ADMIN` ID `00000000000000000000000000000000`).

1. Provision production secrets from `.env.production.example` in your Docker host secret manager (distinct `JWT_SECRET_KEY` and `VAULT_MASTER_KEY`, pooled `DATABASE_URL` with `NOBYPASSRLS` runtime role, separate `DATABASE_ADMIN_URL`, Upstash/Redis `rediss://`, Resend, live Turnstile, Groq, and bucket-scoped R2/S3 credentials).
2. Confirm in **Neon / PostgreSQL** that the runtime role has `rolsuper=false`, `rolbypassrls=false`, zero `pg_auth_members` grants, and owns no `public` table.
3. Deploy `docker-compose.production.yml` (`migrate` runs `ensure_runtime_role` + `alembic upgrade head` to revision **`g1a2b3c4d5e6`** before `backend` and `ask-worker` start).
4. Run the read-only verifier against the new HTTPS API origin:
   ```powershell
   backend\.venv\Scripts\python.exe scripts/verify_cutover.py --api-url https://<your-new-api-domain> --frontend-url https://<your-frontend-domain>
   ```
   Every line must print `[PASS]` (`health_production_env`, `ready_check`, `docs_hidden:/docs`, `docs_hidden:/openapi.json`, `public_status_endpoint`, `current_build_route_present`).
5. Point frontend `NEXT_PUBLIC_API_URL` to the new HTTPS API origin, rebuild/redeploy frontend, and verify login/cookies/CORS.
6. **Unpublish / delete the legacy `agroverse-api` Worker** (`npx wrangler delete --name agroverse-api`) only after the new origin passes all smoke checks.
7. **Rotate every secret** that was ever bound to the legacy `APP_ENV=development` Worker (`JWT_SECRET_KEY`, `VAULT_MASTER_KEY` during maintenance, DB passwords, Stripe keys, Resend keys, Turnstile keys, LLM/search API keys, R2/S3 keys).

## 2. Cloudflare R2 Presigned URL TTLs & Bucket ACLs

Code already enforces:
- `S3_PRESIGNED_URL_TTL_SECONDS` and `DOWNLOAD_TOKEN_EXPIRE_SECONDS` default to `120s` and **fail closed** in `validate_production_configuration()` if set `< 1` or `> 300`.
- `S3PrivateStorage.create_presigned_download_url()` caps `ExpiresIn <= 300` and forces `ResponseContentDisposition=attachment`.
- `CloudflareR2PrivateStorage` (Workers binding) never generates presigned URLs — all reads stream through authenticated API routes.

**Manual checks (`NOT VERIFIED` from repo):**
1. Inspect R2 bucket settings in Cloudflare Dashboard → **R2** → **`agroverse-private`**:
   - **Public Access (`r2.dev` subdomain):** **Disabled**.
   - **Custom Domains:** **None** attached to the private bucket.
   - **CORS Policy:** Restrict only to your exact HTTPS frontend origin(s) if direct presigned GETs are used.
   - **Object-storage API Token:** Bucket-scoped (`Object Read & Write` on `agroverse-private` only; never account-wide Admin token).
   - **Staging/Preview Bucket:** Use a separate bucket (`agroverse-private-staging`) and set `FORBIDDEN_PROD_STORAGE_BUCKETS=agroverse-private`.
2. Optional CLI inspection (once signed in with `npx wrangler login`):
   ```powershell
   npx wrangler r2 bucket list
   npx wrangler r2 bucket info agroverse-private
   ```

## 3. Third-Party External Webhook & OAuth Callback Verification

- **Stripe (`POST /api/v1/billing/webhooks/stripe`):** Configure test-mode endpoint + `STRIPE_WEBHOOK_SECRET`, test with `stripe listen --forward-to ...`, verify invalid signature returns `400`, replay returns `200 duplicate`, and `invoice.payment_failed` / `customer.subscription.deleted` downgrade access.
- **Resend (`POST /api/v1/email/webhooks/resend`):** Body capped at `256 KiB` (`413` over limit), Svix HMAC verified with `300s` tolerance, exact `svix-id` replay returns `duplicate: true`. Send one test bounce event from the Resend Dashboard and replay it once to confirm dedupe.
- **Gmail OAuth (`GET /api/v1/outreach/gmail/oauth/callback`):** Domain-separated HMAC key (`agroverse:gmail_oauth_state:v1`), strict `400` on malformed/expired state, and single-use `nonce` consumption in `webhook_receipts` (`provider='gmail_oauth'`). Complete one OAuth flow in staging and verify refreshing/replaying the exact callback URL returns `400` (`OAuth state has already been used.`).
