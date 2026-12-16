# AGROVERSE AI — Security Audit Report (Pass 4)

The subsequent [local hardening review](SECURITY_HARDENING_REVIEW.md) covers session revocation, privacy, webhook replay and additional API protections.

**Date:** 2026-12-14
**Scope:** Repository secret hygiene, authentication/JWT, RBAC, PostgreSQL RLS, SSRF/prompt-injection/vault guards, Svix webhook verification, Cloudflare Turnstile, `ck_order_no_live_payment`, CAPTCHA/source compliance, Dockerfiles, and GitHub Actions CI.

---

## 1. Security Verification Summary

| Control Area | Verification Evidence | Pass 4 Result |
|---|---|---|
| **Static Secret Scan** | `qa_13_secret_scan.py` + `app.security.secret_scanner` | **`SCANNED_FILES=227`, `REAL_SECRET_HITS=0`** across tracked source, tests, frontend, scripts, and CI configs. `.env` / `.env.local` ignored by `.gitignore`. |
| **Authentication & JWT** | `app/core/security.py`, `test_security_integration` (`7` passed), live RBAC checks | PyJWT validates `iss`, `aud`, `exp`, `iat`, `sub`, `jti`, `type`; Argon2 password hashing; role derived from DB `Membership` (not client claims). Unauthenticated private routes return `401`. |
| **RBAC & Multi-Tenant RLS** | `5cc4a50a2e44`..`b2c3d4e5f6a8`, `test_pass4_system`, live probes | **`PG_TABLES=68`, `RLS_TABLES=56`, `PG_POLICIES=61`**. Runtime role `agroverse` is `NOSUPERUSER NOBYPASSRLS`. Supplier -> `/admin/moderation/queue` returned `403`; cross-tenant evidence returned `404`; cross-tenant `agent-memory` delete returned `403`/`404`. |
| **SSRF & DNS Pinning** | `app/security/ask_guards.py`, `app/trade_ai/ask/ssrf_transport.py`, `test_ask_security` (`32` passed) | Private/loopback/CGNAT/link-local/metadata IPs blocked; `PinnedHTTPTransport` pins validated DNS IPs. Live SSRF probe to `http://169.254.169.254/latest/meta-data/` on `/api/ask/browser/sessions` rejected (`400`/`403`/`422`). |
| **Svix Webhook & Upload Caps** | `app/core/resend_webhook.py`, `app/api/v1/email.py`, `test_email_delivery` (`9` passed), `test_streaming_limits` (`2` passed) | Verifies Svix `v1` HMAC-SHA256 over exact raw bytes with `whsec_` base64 secret and `300s` timestamp tolerance; streaming body cap enforces `MAX_UPLOAD_BYTES` (`10 MB`) before JSON parsing or DB writes. |
| **Cloudflare Turnstile** | `app/security/turnstile.py`, `app/security/config.py`, `app/api/v1/auth.py`, `test_turnstile_production` (`2` passed) | Fail-closed replay protection (`600s` TTL); `APP_ENV in {"staging", "production"}` enforces live mode & requires `TURNSTILE_SITE_KEY` + `TURNSTILE_SECRET_KEY`. Pass 4 aligned `auth.py` so `staging` also enforces Turnstile. |
| **Payment & Order Safety** | `app/models/trade.py`, `app/api/v1/orders.py` | Database constraint `ck_order_no_live_payment` (`is_live_payment_enabled = false`) verified on PostgreSQL. |
| **CAPTCHA / Source Compliance** | `app/services/registry_connectors.py`, `app/trade_ai/ask/providers.py`, `app/trade_ai/adapters.py` | Zero CAPTCHA bypass or scraping; unconfigured DGFT/GSTIN/APEDA connectors return `unavailable` / `restricted_manual` with official portal links. |
| **Container & CI Security** | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` | Both Dockerfiles pinned (`python:3.12-slim-bookworm`, `node:22-alpine3.21`), run as non-root (`appuser` UID `10001` / `node`), and define `HEALTHCHECK`. CI enforces `ruff check app tests`, `npm run test:auth`, expanded secret scans, and `.next/static` secret leak scans. |

---

## 2. Pass 4 Hardening Fixes Applied

1. **`backend/app/api/v1/auth.py`:** Fixed Turnstile check gap where `staging` could skip enforcement if `TURNSTILE_ENFORCE` was unset; aligned with `staging` & `production`.
2. **`backend/app/security/ask_guards.py`:** Added `VAULT_MASTER_KEY` fallback alongside `ASK_VAULT_MASTER_KEY` in `VaultCrypto.__init__`.
3. **`backend/app/trade_ai/adapters.py`:** Added `validate_public_url` SSRF checks before `httpx.get(...)` in `APEDAAdapter` and `DGFTAdapter`.
4. **Containers & CI:** Added non-root `appuser`, pinned base tags, `HEALTHCHECK` instructions, `.env.example` / `docker-compose.yml` env parity, and fail-closed CI linting/secret checks.

---

## 3. Residual Security Risks & Operational Notes

1. **Access JWT Revocation Window:** `POST /api/v1/auth/logout` revokes refresh tokens in `refresh_tokens`, while existing access tokens remain valid until `ACCESS_TOKEN_EXPIRE_MINUTES` (`30m` default).
2. **Local Plaintext Defaults in `config.py` & `scripts/backup_restore.ps1`:** Local dev defaults (`change-me-local-dev-only-...`, `agroverse_dev_pass`, `agroverse_admin_pass`) remain intentionally for offline local/CI test convenience and are blocked at startup when `APP_ENV` is `staging` or `production` (`validate_production_configuration`).
3. **`searxng/searxng:latest` Tag in Optional Profile:** In `docker-compose.yml`, the optional `ask-search` profile (`searxng`) still references `:latest`; pin to an explicit digest/release tag before enabling in staging or production.
4. **Unverified External Production Controls:** Live Cloudflare WAF/TLS/HSTS, production secret manager values, Neon staging/prod role grants, and private R2 bucket policies remain external/unprovisioned.

### 2026-12-15 QA checkpoint

The buyer-request form no longer selects supplier visibility by default. Local tests cover owner-only private listing, denial of access from another buyer or supplier, and denial when signed out. This fix does not rewrite historical records, change API defaults for other clients, or approve production.

---

### 2026-12-14 verification

The PDF regression denies another organization and excludes its evidence, including a fixture referencing the same job. The browser fixture confirms ASK does not write an outreach draft for a published address and that no approval/send occurs during the consent flow. Neither test is proof of independent opt-in or hosted settings.

---

### 2026-12-13: outreach consent and database checks

- Old ASK behavior was reproduced in Chromium: one click set `opt_in_verified=true` for a public address and supplied an unsupported default HS code. The corrected local flow does not submit a draft on review and requires manual consent details before the form submits. This is an operator attestation, not independent verification of consent.
- Local PostgreSQL 16.16 synthetic verification confirmed the stronger staging check rejects a missing operation grant, identical admin/runtime roles and missing private fixtures. This is not evidence of a real hosted leak or a verified Neon configuration.

---

## Verified locally

- JWT issuer, audience, expiry, subject, JTI, and token type checks.
- Membership-derived authorization and tenant-scoped queries.
- RLS configuration and cross-tenant API tests.
- SSRF private/metadata-address rejection, redirect validation, DNS pinning transport, and streaming byte limits.
- Secret scanner patterns for Gemini and Groq formats; tracked-source scan found no findings.
- Turnstile fail-closed production validation.
- Outreach human approval, suppression, verified contact, and explicit opt-in gates.
- Source company references now require the authenticated organization in both outreach implementations.

## Remaining risks

1. Access tokens can remain valid until expiry after logout; refresh tokens are revoked. A denylist/shorter access lifetime is a separate design decision.
2. Production rate limiting uses shared database state and Cloudflare `CF-Connecting-IP`; local development intentionally uses in-memory state.
3. CRM role separation for approval is not enforced as a separate reviewer workflow.
4. Production secrets, Neon privileges, Cloudflare bindings, and external providers were not accessed.

No production data or credentials were exposed or changed.
