# Preview & Staging Deployment Isolation Guide

This guide documents **both** code-level fail-closed guards and provider-dashboard controls required to isolate preview/staging deployments from production data.

> **Important:** Project files alone cannot prove dashboard-level access controls. Complete the manual checklist below in each hosting dashboard before claiming full production isolation.

## Environment Matrix

| Environment | `APP_ENV` | Database | Storage Bucket | Redis | Stripe Key | Indexing |
|---|---|---|---|---|---|---|
| Local Dev | `development` | `127.0.0.1:5439` | `./storage_data` | Optional loopback | Simulator / `sk_test_` | `noindex` |
| Preview / Staging | `preview` or `staging` | Isolated Neon branch | `agroverse-private-staging` | Isolated staging Redis | `sk_test_` only (`sk_live_` rejected) | `noindex, nofollow, noarchive` |
| Production | `production` | Production Neon pooled + admin role | Production R2/S3 bucket | Production TLS Redis (`rediss://`) | `sk_live_` (prod only) | Opt-in only (`NEXT_PUBLIC_SEARCH_INDEXING=enabled`) |

## Required Anti-Leak Env Vars (Preview & Staging)

Set these on every preview/staging backend deployment so startup **fails closed** if an operator accidentally pastes a production credential:

```text
APP_ENV=preview   # or staging
FORBIDDEN_PROD_DB_HOSTS=<your-prod-neon-pooled-host>,<your-prod-neon-direct-host>
FORBIDDEN_PROD_STORAGE_BUCKETS=<your-prod-r2-bucket>,agroverse-private
FORBIDDEN_PROD_REDIS_HOSTS=<your-prod-upstash-host>
```

## Provider-Specific Dashboard Protection Checklists

### 1. Cloudflare Workers & Cloudflare Access (Current Live Host)
- Put `frontend-staging` and any preview subdomains behind **Cloudflare Zero Trust → Access → Applications** (email OTP or team SSO policy).
- Do **not** attach Access to the public production apex/app domain unless intentionally private.
- Store staging/preview Wrangler secrets strictly on the staging Worker (`agroverse-api-staging`), never copying production `JWT_SECRET_KEY`, `VAULT_MASTER_KEY`, `DATABASE_URL`, or `STRIPE_SECRET_KEY`.
- Retire/unpublish the legacy `APP_ENV=development` Worker (`agroverse-api.shandilyaa349.workers.dev`) immediately after Docker production cutover.

### 2. Docker / Coolify Staging
- Enable reverse-proxy Basic Auth or IP allowlisting on the staging domain in Coolify.
- Use `docker-compose.coolify-staging.yml` with isolated credentials, never sharing `DATABASE_URL` or `S3_BUCKET_NAME` with production.

### 3. AWS Amplify (`frontend/amplify.jsonc`)
- In **Amplify Console → Hosting → Access control**, restrict the `preview` / non-`main` branches with Basic Auth while keeping the production branch public.
- Scope `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` separately for **Preview** vs **Production** branches.

### 4. Vercel (If Adopted Later)
- In **Project Settings → Deployment Protection**, enable **Vercel Authentication** on **Preview Deployments** only (keep **Production** publicly accessible if it is a public marketplace).
- In **Project Settings → Environment Variables**, check **Preview** only for test API URLs and test Turnstile keys; check **Production** only for live secrets. Never check both boxes for database, storage, or payment secrets.

## Why URL Protection Alone Is Not Enough

A password-protected preview URL still leaks data if it connects to production PostgreSQL or production R2/S3. True isolation requires **all four**:
1. Separate database branch/credentials (`NOSUPERUSER NOBYPASSRLS` runtime role + RLS policies).
2. Separate storage bucket + scoped credentials.
3. Separate `JWT_SECRET_KEY`, `VAULT_MASTER_KEY`, `REDIS_URL`, and `sk_test_` Stripe keys.
4. `APP_ENV=preview|staging` + `FORBIDDEN_PROD_*` fail-closed startup guards.

## Official Technical References

- [Vercel: Accessing Deployments through Generated URLs](https://vercel.com/docs/deployments/generated-urls) — generated deployment URLs are publicly accessible by default unless deployment protection is enabled.
- [Vercel: Deployment Protection](https://vercel.com/docs/deployment-protection) — deployment protection methods and scope.
- [Vercel: Environments](https://vercel.com/docs/deployments/environments) — separating local, preview, and production environment variables.
- [Stripe: Manage webhook endpoints](https://docs.stripe.com/events/manage-webhook-endpoints)
- [Stripe: Payments for existing customers](https://docs.stripe.com/payments/existing-customers?platform=web&ui=stripe-hosted)
- [OWASP: LLM Prompt Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- [OWASP GenAI: LLM01 Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)

> **Limitation:** Remediation prompts and reference docs are a starting point, not a substitute for a security review. Adapt to your real hosting stack and manually verify external dashboard settings.
